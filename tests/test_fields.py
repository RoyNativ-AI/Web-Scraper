import csv
import json
from pathlib import Path

import pytest
from conftest import Site, html, links
from lxml import html as lxml_html
from test_output import run

from web_scraper import Options, Selector
from web_scraper.selectors import parse_field

CARD = """<div id="card"><h2>Blue <b>bowl</b></h2><p class="price">$48.50</p><p class="note">Ask
<a href="/ask">dana@example.com</a>
<script>track()</script></p><ul><li>Clay</li><li>Glaze</li></ul></div>"""


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("h2", ["Blue bowl"]),
        ("#card > p.price", ["$48.50"]),
        ("#card > ul > li:nth-child(2)", ["Glaze"]),
        ("ul", ["Clay Glaze"]),
        ("li", ["Clay", "Glaze"]),
        ("a@href", ["/ask"]),
        ('//*[@id="card"]/h2', ["Blue bowl"]),
        ("//a/@href", ["/ask"]),
        (".missing", []),
    ],
)
def test_selectors(source: str, expected: list[str]) -> None:
    assert Selector("x", source).values(lxml_html.fromstring(f"<html><body>{CARD}</body></html>")) == expected


@pytest.mark.parametrize("text", ["price", "price=", "=h1", "a b=h1", "url=h1", "x=div[", "x=//div["])
def test_wrong_field(text: str) -> None:
    with pytest.raises(ValueError, match=r"selector|name"):
        parse_field(text)


def test_two_fields_with_one_name() -> None:
    with pytest.raises(ValueError, match="own name"):
        Options(fields=(Selector("a", "h1"), Selector("a", "h2")))


async def test_only_the_fields_are_saved(site: Site) -> None:
    site.pages = {"/": html("home", links("/a")), "/a": html("a", CARD)}
    fields = (Selector("price", ".price"), Selector("note", ".note"))
    pages, crawler = await site.read(fields=fields)
    assert set(pages) == {"/a"}
    assert pages["/a"].fields == {"price": ["$48.50"], "note": ["Ask [email]"]}
    assert pages["/a"].text == ""
    assert crawler.report.skipped["no such fields"] == [f"{site.url}/"]


@pytest.mark.parametrize("kind", ["jsonl", "csv", "markdown"])
async def test_command(site: Site, tmp_path: Path, kind: str) -> None:
    site.pages = {"/": html("home", CARD)}
    folder = tmp_path / "out"
    fields = ("--field", "price=.price", "--field", "made-of=li")
    result = await run(
        site.url, "-o", str(folder), "-f", kind, *fields, "--delay", "0", "--allow-private-addresses"
    )
    assert result.returncode == 0, result.stderr
    if kind == "jsonl":
        record = json.loads((folder / "pages.jsonl").read_text())
        assert record["fields"] == {"price": ["$48.50"], "made-of": ["Clay", "Glaze"]}
        assert "text" not in record
    elif kind == "csv":
        with (folder / "pages.csv").open(encoding="utf-8-sig", newline="") as file:
            (row,) = csv.DictReader(file)
        assert (row["price"], row["made-of"]) == ("$48.50", "Clay\nGlaze")
    else:
        (path,) = (folder / "pages").iterdir()
        assert "## price\n\n$48.50" in path.read_text()
