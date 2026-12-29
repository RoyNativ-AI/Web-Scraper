import asyncio
import gzip
from contextlib import aclosing

import pytest
from aiohttp import web
from conftest import Site, html, links

from web_scraper import Crawler, Options


async def test_reads_the_whole_site_once(site: Site) -> None:
    site.pages = {
        "/": html("home", links("/a", "/b#part", "/a?utm_source=x", "/photo.png", "mailto:me@example.com")),
        "/a": html("a", links("/", "/b", "c")),
        "/b": html("b"),
        "/c": html("c"),
    }
    pages, crawler = await site.read()
    assert set(pages) == {"/", "/a", "/b", "/c"}
    assert all(site.requests[path] == 1 for path in pages)
    assert "/photo.png" not in site.requests
    assert "workshop opens" in pages["/"].text
    assert pages["/"].title == "home"
    assert crawler.report.pages == 4
    assert crawler.report.stopped_early is None


async def test_stays_on_the_site(site: Site) -> None:
    other = site.url.replace("127.0.0.1", "localhost")
    site.pages = {
        "/": html("home", links(f"{other}/other", f"{site.url}.example.org/", "/away")),
        "/away": web.Response(status=302, headers={"Location": f"{other}/other"}),
        "/other": html("other"),
    }
    pages, crawler = await site.read()
    assert set(pages) == {"/"}
    assert "/other" not in site.requests
    assert crawler.report.skipped == {"moved to another site": [f"{site.url}/away"]}


async def test_depth_and_page_limits(site: Site) -> None:
    site.pages = {f"/{n}": html(f"page {n}", links(f"/{n + 1}")) for n in range(6)}
    pages, _ = await site.read("/0", max_depth=2)
    assert set(pages) == {"/0", "/1", "/2"}
    pages, crawler = await site.read("/0", max_pages=2)
    assert len(pages) == 2
    assert crawler.report.stopped_early == "reached the page limit, 2"


async def test_patterns(site: Site) -> None:
    site.pages = {
        "/": html("home", links("/docs/a", "/docs/old/b", "/blog")),
        "/docs/a": html("a"),
        "/docs/old/b": html("b"),
        "/blog": html("blog"),
    }
    pages, _ = await site.read(include=("*/docs/*",), exclude=("*/old/*",))
    assert set(pages) == {"/", "/docs/a"}


async def test_topic_is_read_first(site: Site) -> None:
    names = [f"/news-{n}" for n in range(8)]
    site.pages = {
        "/": html("home", links(*names) + '<a href="/p7">Refund policy</a>'),
        "/p7": html("refund policy"),
        **{name: html(name) for name in names},
    }
    pages, _ = await site.read(topic="refund", max_pages=2)
    assert set(pages) == {"/", "/p7"}


async def test_sitemap_finds_pages_without_links(site: Site) -> None:
    index = f"<sitemapindex xmlns='x'><sitemap><loc>{site.url}/more.xml.gz</loc></sitemap></sitemapindex>"
    urls = f"<urlset xmlns='x'><url><loc>{site.url}/hidden</loc></url></urlset>"
    site.pages = {
        "/robots.txt": web.Response(text=f"Sitemap: {site.url}/maps.xml"),
        "/maps.xml": web.Response(text=index),
        "/more.xml.gz": web.Response(body=gzip.compress(urls.encode())),
        "/": html("home"),
        "/hidden": html("hidden"),
    }
    assert set((await site.read())[0]) == {"/", "/hidden"}
    assert set((await site.read(use_sitemap=False))[0]) == {"/"}


async def test_endless_addresses_are_left(site: Site) -> None:
    async def calendar(request: web.Request) -> web.Response:
        month = int(request.query.get("month", 0))
        body = html(f"month {month}", links(f"/calendar?month={month + 1}", f"{request.path}/x/x/x"))
        return web.Response(text=body, content_type="text/html")

    site.pages = {f"/calendar?month={n}": calendar for n in range(200)} | {
        "/": html("home", links("/calendar?month=0"))
    }
    pages, crawler = await site.read(max_depth=200)
    assert 25 <= len(pages) <= 35
    assert "looks endless" in crawler.report.skipped
    assert not any("/x/x/x" in path for path in site.requests)


async def test_same_text_is_saved_once(site: Site) -> None:
    site.pages = {"/": html("home", links("/a", "/a/")), "/a": html("a"), "/a/": html("a")}
    pages, crawler = await site.read()
    assert len(pages) == 2
    assert len(crawler.report.skipped["same as another page"]) == 1


async def test_start_page_may_move(site: Site) -> None:
    site.pages = {
        "/": web.Response(status=301, headers={"Location": "/en/"}),
        "/en/": html("home", links("/en/a", "/")),
        "/en/a": html("a"),
    }
    assert set((await site.read())[0]) == {"/en/", "/en/a"}


async def test_redirect_loop_ends(site: Site) -> None:
    site.pages = {"/": html("home", links("/a")), "/a": web.Response(status=302, headers={"Location": "/a"})}
    pages, _ = await site.read()
    assert set(pages) == {"/"}
    assert site.requests["/a"] == 1


async def test_tries_again_and_slows_down(site: Site) -> None:
    async def busy_once(request: web.Request) -> web.Response:
        if site.requests["/a"] == 1:
            return web.Response(status=503, headers={"Retry-After": "0"})
        return web.Response(text=html("a"), content_type="text/html")

    site.pages = {"/": html("home", links("/a")), "/a": busy_once}
    pages, _ = await site.read()
    assert "/a" in pages
    assert site.requests["/a"] == 2


async def test_stops_when_the_site_refuses(site: Site) -> None:
    names = [f"/{n}" for n in range(20)]
    site.pages = {"/": html("home", links(*names)), **{name: web.Response(status=403) for name in names}}
    _, crawler = await site.read(max_failures=3, concurrency=1)
    assert sum(site.requests[name] for name in names) == 3
    assert "refusing" in (crawler.report.stopped_early or "")
    assert len(crawler.report.skipped["the site refused"]) == 3


async def test_large_and_other_files_are_skipped(site: Site) -> None:
    site.pages = {
        "/": html("home", links("/big", "/data")),
        "/big": html("big", "x" * 50_000),
        "/data": web.Response(text="{}", content_type="application/json"),
    }
    pages, crawler = await site.read(max_bytes=20_000)
    assert set(pages) == {"/"}
    assert set(crawler.report.skipped) == {"too large", "not a web page"}


async def test_stopping_in_the_middle_leaves_nothing_running(site: Site) -> None:
    async def slow(_: web.Request) -> web.Response:
        await asyncio.sleep(5)
        return web.Response()

    site.pages = {"/": html("home", links("/a", "/slow")), "/a": html("a"), "/slow": slow}
    crawler = Crawler(site.url, Options(delay=0, allow_private_addresses=True))
    async with asyncio.timeout(2), aclosing(crawler.pages()) as pages:
        async for _ in pages:
            break
    assert crawler.report.finished_at


@pytest.mark.parametrize("charset", ["windows-1255", "utf-8"])
async def test_hebrew(site: Site, charset: str) -> None:
    text = (
        "<html><body><main><p>" + "שלום וברוכים הבאים לסדנה שלנו לקרמיקה. " * 5 + "</p></main></body></html>"
    )
    site.pages = {
        "/": web.Response(
            body=text.encode(charset), headers={"Content-Type": f"text/html; charset={charset}"}
        )
    }
    pages, _ = await site.read()
    assert "שלום וברוכים הבאים" in pages["/"].text


async def test_code_keeps_its_lines(site: Site) -> None:
    code = "<div><pre><span>for</span> bowl in shelf:\n    <span>print</span>(bowl)\n</pre></div>"
    site.pages = {"/": html("home", f'<h2>Example<a href="#e">¶</a></h2>{code}')}
    pages, _ = await site.read()
    assert "for bowl in shelf:\n    print(bowl)" in pages["/"].text
    assert "¶" not in pages["/"].text
