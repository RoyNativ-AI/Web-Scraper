import csv
import json
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlsplit

from .models import USER_AGENT, Page, Report

SOURCE = ("depth", "fetched_at", "sha256")
FORMULA = ("=", "+", "-", "@", "\t", "\r")
Record = dict[str, Any]


class Write(Protocol):
    def __call__(self, page: Page) -> None: ...


def split_text(text: str, limit: int | None) -> list[str]:
    """Parts of at most this many characters. It cuts between paragraphs, then between words."""
    if not limit or len(text) <= limit:
        return [text]
    parts = [""]
    for piece in re.findall(r".+?(?:\n{2,}|$)", text, re.DOTALL):
        words = [piece] if len(piece) <= limit else re.findall(rf"\S{{1,{limit - 1}}}\s*", piece)
        for word in words:
            if parts[-1] and len(parts[-1] + word.rstrip()) > limit:
                parts.append("")
            parts[-1] += word
    return [part.strip() for part in parts if part.strip()]


def _records(page: Page, limit: int | None) -> Iterator[Record]:
    details = {"url": page.url, "title": page.title}
    source = {
        "depth": page.depth,
        "fetched_at": page.fetched_at.isoformat(timespec="seconds"),
        "sha256": page.sha256,
    }
    if page.fields:
        yield {**details, "fields": page.fields, **source}
        return
    for part, text in enumerate(split_text(page.text, limit), start=1):
        yield {**details, "part": part, "text": text, **source}


def _to_row(record: Record) -> Record:
    """A table has a column for every field, and one line in the cell for every match."""
    fields = record.pop("fields", {})
    columns = {name: "\n".join(values) for name, values in fields.items()}
    return {key: _safe_cell(value) for key, value in {**record, **columns}.items()}


def _to_markdown(page: Page) -> str:
    if not page.fields:
        return page.text
    return "\n\n".join(
        f"## {name}\n\n" + "\n\n".join(values) for name, values in page.fields.items() if values
    )


def _safe_cell(value: Any) -> Any:
    """A spreadsheet would run a cell that starts like a formula."""
    return f"'{value}" if isinstance(value, str) and value.startswith(FORMULA) else value


def file_name(page: Page) -> str:
    parts = urlsplit(page.url)
    name = re.sub(r"[^\w-]+", "-", unquote(f"{parts.path}-{parts.query}".removesuffix("-"))).strip("-")
    return f"{name[:80] or 'index'}-{page.sha256[:8]}.md"


@contextmanager
def open_output(
    folder: Path, kind: str, limit: int | None = None, fields: Sequence[str] = ()
) -> Iterator[Write]:
    """Pages are written one by one, so a long run keeps what it already has if it is stopped."""
    if kind == "markdown":
        pages = folder / "pages"
        pages.mkdir()

        def write_markdown(page: Page) -> None:
            details = {
                "url": page.url,
                "title": page.title,
                "fetched_at": page.fetched_at.isoformat(timespec="seconds"),
            }
            top = "\n".join(
                f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in details.items()
            )
            (pages / file_name(page)).write_text(
                f"---\n{top}\n---\n\n{_to_markdown(page)}\n", encoding="utf-8"
            )

        yield write_markdown
    elif kind == "csv":
        with (folder / "pages.csv").open("x", encoding="utf-8-sig", newline="") as file:
            table = csv.DictWriter(file, ["url", "title", *(fields or ("part", "text")), *SOURCE])
            table.writeheader()

            def write_csv(page: Page) -> None:
                for record in _records(page, limit):
                    table.writerow(_to_row(record))

            yield write_csv
    else:
        with (folder / "pages.jsonl").open("x", encoding="utf-8") as file:

            def write_jsonl(page: Page) -> None:
                for record in _records(page, limit):
                    file.write(json.dumps(record, ensure_ascii=False) + "\n")

            yield write_jsonl


def write_report(folder: Path, report: Report) -> None:
    data = {**asdict(report), "user_agent": USER_AGENT}
    text = json.dumps(
        data, ensure_ascii=False, indent=2, default=lambda value: value.isoformat(timespec="seconds")
    )
    (folder / "report.json").write_text(text + "\n", encoding="utf-8")
