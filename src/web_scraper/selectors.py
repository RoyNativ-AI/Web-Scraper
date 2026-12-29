"""Takes only the wanted parts of a page. A selector can be copied from the browser's Inspect panel."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from cssselect import HTMLTranslator, SelectorError
from lxml import etree

BLOCKS = {
    *("address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "figcaption", "footer"),
    *("h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section"),
    *("table", "td", "th", "tr", "ul"),
}
TAKEN = {"url", "title", "part", "text", "depth", "fetched_at", "sha256"}  # the other columns of the result
HIDDEN = {"script", "style", "noscript", "template"}
ATTRIBUTE = re.compile(r"@([\w-]+)$")


def _pieces(element: Any) -> Iterator[str]:  # lxml has no types
    if isinstance(element.tag, str) and element.tag not in HIDDEN:
        edge = " " if element.tag in BLOCKS else ""  # words in two blocks do not stick together
        yield edge + (element.text or "")
        for child in element:
            yield from _pieces(child)
            yield child.tail or ""
        yield edge


@dataclass(frozen=True, slots=True)
class Selector:
    """A CSS selector or an XPath that starts with a slash. An ending such as @href takes that attribute."""

    name: str
    source: str
    _find: etree.XPath = field(init=False, repr=False, compare=False)
    _attribute: str | None = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[\w-]+", self.name):
            raise ValueError(f"A field needs a simple name, not {self.name!r}")
        if self.name in TAKEN:
            raise ValueError(f"The name {self.name!r} is already used in the result, choose another")
        is_xpath = self.source.startswith(("/", "("))
        attribute = None if is_xpath else ATTRIBUTE.search(self.source)
        path = self.source[: attribute.start()].strip() if attribute else self.source
        try:
            find = etree.XPath(path if is_xpath else HTMLTranslator().css_to_xpath(path))
        except (SelectorError, etree.XPathError) as error:
            raise ValueError(f"Not a selector: {self.source!r}") from error
        object.__setattr__(self, "_find", find)
        object.__setattr__(self, "_attribute", attribute[1] if attribute else None)

    def values(self, tree: Any) -> list[str]:
        """The text of every match, in the order of the page."""
        found = self._find(tree)
        texts = []
        for match in found if isinstance(found, list) else [found]:
            if not isinstance(match, etree._Element):
                text = str(match)
            elif self._attribute:
                text = match.get(self._attribute) or ""
            else:
                text = "".join(_pieces(match))
            texts.append(" ".join(text.split()))
        return [text for text in texts if text]


def parse_field(text: str) -> Selector:
    """From name=selector."""
    name, equals, source = text.partition("=")
    if not equals or not source.strip():
        raise ValueError(f"Write a field as name=selector, not {text!r}")
    return Selector(name.strip(), source.strip())
