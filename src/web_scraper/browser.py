"""Runs the page's own code in Chrome, for sites that send an empty page and fill it later.

The page itself and everything it loads still come through the fetcher, so its safety checks hold here too.
Chrome is not disguised: a site that refuses scrapers will refuse this one.
"""

from contextlib import suppress
from dataclasses import replace
from types import TracebackType
from typing import TYPE_CHECKING, Self

from .fetcher import Fetcher, FetchError, Response

if TYPE_CHECKING:
    from playwright.async_api import Browser as Chrome
    from playwright.async_api import Playwright, Route

SKIPPED = {"image", "media", "font"}
QUIET = 5_000  # milliseconds to wait for the page to stop loading
HIDDEN = {"content-encoding", "content-length", "transfer-encoding", "content-security-policy"}


class Browser:
    """Opens Chrome the first time it is needed."""

    def __init__(self, fetcher: Fetcher, timeout: float) -> None:
        self._fetcher = fetcher
        self._timeout = timeout * 1000
        self._playwright: Playwright | None = None
        self._chrome: Chrome | None = None

    async def __aenter__(self) -> Self:
        try:
            from playwright.async_api import async_playwright
        except ImportError as error:
            raise RuntimeError('The browser is an extra, install "web-scraper[browser]"') from error
        self._playwright = await async_playwright().start()
        try:
            self._chrome = await self._playwright.chromium.launch(channel="chrome")
        except Exception as error:
            await self._playwright.stop()
            raise RuntimeError("Chrome could not be opened, is it installed?") from error
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if self._chrome:
            await self._chrome.close()
        if self._playwright:
            await self._playwright.stop()

    async def render(self, response: Response) -> Response:
        """The same response, with the page as it looks after its code ran."""
        from playwright.async_api import Error, TimeoutError

        if not self._chrome:
            raise RuntimeError("Use the browser with async with")

        async def answer(route: "Route") -> None:
            request = route.request
            if request.is_navigation_request():
                is_page = request.url == response.url and request.frame.parent_frame is None
                await (_fulfill(route, response) if is_page else route.abort())
            elif request.resource_type in SKIPPED:
                await route.abort()
            else:
                try:
                    loaded = await self._fetcher.load(
                        request.method, request.url, request.headers, request.post_data_buffer
                    )
                except FetchError:
                    await route.abort()
                else:
                    await _fulfill(route, loaded)

        context = await self._chrome.new_context(service_workers="block", accept_downloads=False)
        try:
            await context.route("**/*", answer)
            await context.route_web_socket("**/*", lambda socket: None)  # never connected
            page = await context.new_page()
            await page.goto(response.url, wait_until="domcontentloaded", timeout=self._timeout)
            with suppress(TimeoutError):  # some pages never stop loading, what is there by now is used
                await page.wait_for_load_state("networkidle", timeout=QUIET)
            content = await page.content()
        except Error as error:
            raise FetchError("the browser could not open it") from error
        finally:
            await context.close()
        return replace(response, body=content.encode(), charset="utf-8")


async def _fulfill(route: "Route", response: Response) -> None:
    headers = {name: value for name, value in response.headers.items() if name not in HIDDEN}
    await route.fulfill(status=response.status, headers=headers, body=response.body)
