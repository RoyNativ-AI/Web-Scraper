import warnings
from dataclasses import dataclass
from typing import Any

from lxml import etree, html

from .fetcher import Response
from .selectors import Selector
from .urls import normalize

with warnings.catch_warnings():  # a library inside it warns about a proxy type that is not used here
    warnings.simplefilter("ignore")
    import trafilatura
    from trafilatura.utils import decode_file


@dataclass(frozen=True, slots=True)
class Document:
    title: str
    text: str  # Markdown, without the menus and the footer
    fields: dict[str, list[str]]
    links: dict[str, str]  # address and the words of the link
    meta: dict[str, str]


def _decode(response: Response) -> str:
    if response.charset:
        try:
            return response.body.decode(response.charset, "replace")
        except LookupError:
            pass
    return str(decode_file(response.body))


def _simplify(tree: Any) -> None:  # lxml has no types
    """Keeps the lines of code samples, and drops the small link signs beside headings."""
    for code in tree.xpath("//pre"):
        text, tail = code.text_content(), code.tail
        code.clear()
        code.tail = tail
        etree.SubElement(code, "code").text = text.strip("\n")
    for sign in tree.xpath("//a[normalize-space()='¶' or normalize-space()='#']"):
        sign.drop_tree()


def read_document(response: Response, selectors: tuple[Selector, ...] = ()) -> Document:
    """The text of the page, or only the selected fields when there are any."""
    source = _decode(response)
    try:
        # lxml refuses a string that also names its encoding, so it always gets UTF-8
        tree = html.fromstring(source.encode(), parser=html.HTMLParser(encoding="utf-8"))
    except (etree.ParserError, etree.XMLSyntaxError):
        return Document("", "", {}, {}, {})
    base_tag = tree.find(".//base[@href]")
    base = response.url if base_tag is None else normalize(base_tag.get("href"), response.url) or response.url
    links: dict[str, str] = {}
    for tag in tree.xpath("//a[@href]"):
        if url := normalize(tag.get("href"), base):
            links.setdefault(url, " ".join(tag.text_content().split())[:200])
    meta = {tag.get("name").lower(): tag.get("content") or "" for tag in tree.xpath("//meta[@name]")}
    fields = {selector.name: selector.values(tree) for selector in selectors}
    text = None
    if not selectors:
        _simplify(tree)
        text = trafilatura.extract(
            tree,
            url=response.url,
            output_format="markdown",
            include_tables=True,
            include_comments=False,
            favor_recall=True,
        )
    title = " ".join((tree.findtext(".//title") or "").split())
    return Document(title, (text or "").strip(), fields, links, meta)
