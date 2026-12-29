"""A small real website, served on this computer. Nothing here is mocked."""

from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from web_scraper import Crawler, Options, Page

Answer = str | web.Response | Callable[[web.Request], Awaitable[web.Response]]
STORY = (
    "The workshop opens every morning at nine and the lights stay on until the last bowl leaves the wheel."
)


def html(name: str, body: str = "", head: str = "") -> str:
    text = (
        f"<p>{name}. {STORY}</p><p>This page is about {name} and nothing else, so it reads differently.</p>"
    )
    main = f"<main><h1>{name}</h1>{text}{body}</main>"
    return f"<html><head><title>{name}</title>{head}</head><body>{main}</body></html>"


def links(*urls: str) -> str:
    return "<p>" + " ".join(f'<a href="{url}">{url}</a>' for url in urls) + "</p>"


@dataclass
class Site:
    pages: dict[str, Answer] = field(default_factory=dict)
    requests: Counter[str] = field(default_factory=Counter)
    order: list[str] = field(default_factory=list)
    url: str = ""

    async def answer(self, request: web.Request) -> web.Response:
        path = request.path_qs
        self.requests[path] += 1
        self.order.append(path)
        page = self.pages.get(path)
        if page is None:
            return web.Response(status=404, text="not here")
        if isinstance(page, str):
            return web.Response(text=page, content_type="text/html")
        if isinstance(page, web.Response):
            return web.Response(status=page.status, body=page.body, headers=page.headers)
        return await page(request)

    async def read(self, path: str = "/", **options: object) -> tuple[dict[str, Page], Crawler]:
        settings = {"delay": 0, "allow_private_addresses": True, **options}
        crawler = Crawler(self.url + path, Options(**settings))  # type: ignore[arg-type]
        found = {page.url.removeprefix(self.url): page async for page in crawler.pages()}
        return found, crawler


@pytest.fixture
async def site() -> AsyncIterator[Site]:
    site = Site()
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", site.answer)
    async with TestServer(app, host="127.0.0.1") as server:
        site.url = str(server.make_url("")).rstrip("/")
        yield site
