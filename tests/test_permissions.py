import time

import pytest
from aiohttp import web
from conftest import Site, html, links

from web_scraper import Crawler, Options


def robots(text: str) -> web.Response:
    return web.Response(text=text)


async def test_robots_txt(site: Site) -> None:
    site.pages = {
        "/robots.txt": robots("User-agent: *\nDisallow: /private\nAllow: /private/open"),
        "/": html("home", links("/private/a", "/private/open")),
        "/private/a": html("a"),
        "/private/open": html("open"),
    }
    pages, crawler = await site.read()
    assert set(pages) == {"/", "/private/open"}
    assert crawler.report.skipped == {"robots.txt": [f"{site.url}/private/a"]}
    assert "/private/a" not in site.requests
    assert "/private/a" in (await site.read(ignore_robots=True))[0]


async def test_redirect_into_a_closed_part(site: Site) -> None:
    site.pages = {
        "/robots.txt": robots("User-agent: *\nDisallow: /private"),
        "/": html("home", links("/a")),
        "/a": web.Response(status=302, headers={"Location": "/private"}),
        "/private": html("private"),
    }
    assert set((await site.read())[0]) == {"/"}
    assert "/private" not in site.requests


async def test_broken_robots_txt_means_no(site: Site) -> None:
    site.pages = {"/robots.txt": web.Response(status=500), "/": html("home")}
    pages, _ = await site.read(attempts=1)
    assert not pages
    assert "/" not in site.requests


async def test_crawl_delay(site: Site) -> None:
    site.pages = {
        "/robots.txt": robots("User-agent: *\nCrawl-delay: 0.3"),
        "/": html("home", links("/a", "/b")),
        "/a": html("a"),
        "/b": html("b"),
    }
    started = time.monotonic()
    await site.read(use_sitemap=False)
    assert time.monotonic() - started >= 0.6


async def test_reserved_for_ai(site: Site) -> None:
    rules = web.json_response(
        [{"location": "/shop/*", "tdm-reservation": 1}, {"location": "/*", "tdm-reservation": 0}]
    )
    site.pages = {
        "/.well-known/tdmrep.json": rules,
        "/": html("home", links("/shop/a", "/header", "/meta", "/noai")),
        "/shop/a": html("a"),
        "/header": web.Response(
            text=html("header"), headers={"tdm-reservation": "1"}, content_type="text/html"
        ),
        "/meta": html("meta", head='<meta name="tdm-reservation" content="1">'),
        "/noai": html("noai", head='<meta name="robots" content="index, noai">'),
    }
    pages, crawler = await site.read()
    assert set(pages) == {"/"}
    assert len(crawler.report.skipped["reserved for AI"]) == 4


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
async def test_private_addresses_are_refused(site: Site, host: str) -> None:
    site.pages = {"/": html("home")}
    crawler = Crawler(site.url.replace("127.0.0.1", host), Options(delay=0))
    assert not [page async for page in crawler.pages()]
    assert not site.requests
