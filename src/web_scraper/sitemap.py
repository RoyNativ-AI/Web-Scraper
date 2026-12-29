"""Finds pages that no link leads to."""

import gzip
import io

from lxml import etree

from .fetcher import Fetcher, FetchError
from .urls import is_same_site, normalize, origin

MAX_FILES = 10
MAX_BYTES = 50_000_000  # the limit of the sitemap standard


def _unpack(body: bytes) -> bytes:
    if not body.startswith(b"\x1f\x8b"):
        return body
    with gzip.open(io.BytesIO(body)) as file:
        return file.read(MAX_BYTES)


def read_sitemap(body: bytes) -> tuple[bool, list[str]]:
    """Whether it is a list of other sitemaps, and the addresses in it."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
    try:
        root = etree.fromstring(_unpack(body), parser)
    except (etree.XMLSyntaxError, OSError, EOFError, ValueError):
        return False, []
    if root is None:
        return False, []
    addresses = [normalize(address.strip()) for address in root.xpath("/*/*/*[local-name()='loc']/text()")]
    return etree.QName(root).localname == "sitemapindex", [address for address in addresses if address]


async def find_pages(fetcher: Fetcher, start_url: str, known: list[str]) -> list[str]:
    """The addresses in the site's own maps, from robots.txt or the usual place."""
    waiting = [url for url in map(normalize, known) if url] or [f"{origin(start_url)}/sitemap.xml"]
    pages: dict[str, None] = {}
    for _ in range(MAX_FILES):
        if not waiting:
            break
        url = waiting.pop(0)
        if not is_same_site(url, start_url):
            continue
        try:
            response = await fetcher.get(url)
        except FetchError:
            continue
        if response.status == 200:
            is_index, addresses = read_sitemap(response.body)
            if is_index:
                waiting += addresses
            else:
                pages.update(dict.fromkeys(addresses))
    return list(pages)
