import csv
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import Site, html, links

from web_scraper import Page
from web_scraper.output import open_output, split_text


async def run(*args: str) -> subprocess.CompletedProcess[str]:
    import asyncio

    command = [sys.executable, "-m", "web_scraper", *args]
    return await asyncio.to_thread(subprocess.run, command, capture_output=True, text=True, check=False)


async def test_command(site: Site, tmp_path: Path) -> None:
    site.pages = {"/": html("home", links("/a")), "/a": html("a")}
    folder = tmp_path / "out"
    args = (site.url, "-o", str(folder), "--delay", "0", "--allow-private-addresses")
    result = await run(*args)
    assert result.returncode == 0, result.stderr
    assert "Saved 2 pages" in result.stdout
    records = [json.loads(line) for line in (folder / "pages.jsonl").read_text().splitlines()]
    assert {record["url"] for record in records} == {f"{site.url}/", f"{site.url}/a"}
    report = json.loads((folder / "report.json").read_text())
    assert report["pages"] == 2
    assert report["finished_at"]
    again = await run(*args)
    assert again.returncode == 2
    assert "already exists" in again.stderr


async def test_command_says_when_nothing_was_saved(site: Site, tmp_path: Path) -> None:
    result = await run(
        f"{site.url}/missing", "-o", str(tmp_path / "out"), "--delay", "0", "--allow-private-addresses"
    )
    assert result.returncode == 1
    assert "status 404" in result.stdout


@pytest.mark.parametrize(
    "args", [("ftp://example.com",), ("example.com", "--max-pages", "0"), ("example.com", "--split", "5")]
)
async def test_wrong_input(args: tuple[str, ...]) -> None:
    result = await run(*args)
    assert result.returncode == 2
    assert "Traceback" not in result.stderr


def page(text: str, url: str = "https://example.com/a/b?c=1") -> Page:
    return Page(url, "=SUM(A1)", text, {}, 0, datetime.now(UTC), "a" * 64)


def test_csv_cannot_run_a_formula(tmp_path: Path) -> None:
    with open_output(tmp_path, "csv", 100) as write:
        write(page("- first\n\n" + "word " * 60))
    with (tmp_path / "pages.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) > 1
    assert [row["part"] for row in rows] == [str(n) for n in range(1, len(rows) + 1)]
    assert all(row["title"] == "'=SUM(A1)" for row in rows)
    assert rows[0]["text"].startswith("'- first")


def test_markdown_files_stay_in_the_folder(tmp_path: Path) -> None:
    with open_output(tmp_path, "markdown") as write:
        write(page("text", "https://example.com/%2e%2e/%2e%2e/etc"))
        write(page("text", "https://example.com/"))
    names = sorted(path.name for path in (tmp_path / "pages").iterdir())
    assert names == ["etc-aaaaaaaa.md", "index-aaaaaaaa.md"]


def test_split_keeps_every_word() -> None:
    text = "\n\n".join(["one two three " * 5, "x" * 250, "end"])
    parts = split_text(text, 100)
    assert all(len(part) <= 100 for part in parts)
    assert "".join("".join(parts).split()) == "".join(text.split())
