import asyncio
import hashlib
import json
from collections import Counter
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack
from datetime import UTC, datetime

from .browser import Browser
from .extract import Document, read_document
from .fetcher import MAX_REDIRECTS, Fetcher, FetchError, Response
from .frontier import Frontier, Task
from .models import Options, Page, Report
from .permissions import RESERVED, Permissions, is_reserved, load_permissions
from .personal_data import remove_personal_data
from .sitemap import find_pages
from .urls import is_same_site, normalize, origin

HTML = ("text/html", "application/xhtml+xml")
ALMOST_EMPTY = 200  # characters


class Crawler:
    """Reads a site, the most useful pages first. Every page is given back as soon as it is ready.

    crawler = Crawler("https://docs.example.com", Options(max_pages=50))
    async for page in crawler.pages():
        print(page.url, page.text)
    print(crawler.report)
    """

    def __init__(self, start_url: str, options: Options | None = None) -> None:
        url = normalize(start_url if "://" in start_url else f"https://{start_url}")
        if not url:
            raise ValueError(f"Not a web address: {start_url}")
        self.options = options or Options()
        self.report = Report(url, datetime.now(UTC))
        self._frontier = Frontier(url, self.options)
        self._permissions: dict[str, asyncio.Task[Permissions]] = {}
        self._contents: set[str] = set()
        self._requested = 0
        self._failures = 0
        self._browser: Browser | None = None

    async def pages(self) -> AsyncGenerator[Page]:
        running: set[asyncio.Task[Page | None]] = set()
        async with AsyncExitStack() as stack:
            fetcher = await stack.enter_async_context(Fetcher(self.options))
            if self.options.browser != "never":
                self._browser = await stack.enter_async_context(Browser(fetcher, self.options.timeout))
            try:
                while True:
                    # The first page is read alone, because it can move the whole crawl to another address
                    limit = self.options.concurrency if self._requested else 1
                    while len(running) < limit and (task := self._next()):
                        running.add(asyncio.create_task(self._read(fetcher, task)))
                    if not running:
                        break
                    done, running = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
                    for finished in done:
                        if page := finished.result():
                            self.report.pages += 1
                            yield page
            finally:
                self.report.finished_at = datetime.now(UTC)
                for unfinished in running:
                    unfinished.cancel()
                await asyncio.gather(*running, return_exceptions=True)

    def _next(self) -> Task | None:
        if self.report.stopped_early or not self._frontier:
            return None
        if self._requested >= self.options.max_pages:
            self.report.stopped_early = f"reached the page limit, {self.options.max_pages}"
            return None
        self._requested += 1
        return self._frontier.next()

    async def _read(self, fetcher: Fetcher, task: Task) -> Page | None:
        try:
            response = await self._get(fetcher, task)
            if task.depth == 0 and self.options.use_sitemap:
                await self._add_sitemap(fetcher)
            if not response:
                return None
            if refusal := self._refusal(response):
                self.report.skip(refusal, response.url)
                return None
            response, document = await self._open(response)
        except FetchError as error:
            self.report.skip(str(error), task.url)
            self._count_failure(is_failure=str(error) == "no answer")
            return None
        return self._to_page(response, document, task.depth)

    async def _get(self, fetcher: Fetcher, task: Task) -> Response | None:
        """The answer after redirects. Every step has to be on the site and allowed."""
        url = task.url
        for _ in range(MAX_REDIRECTS + 1):
            permissions = await self._permissions_for(fetcher, url)
            if refusal := permissions.refusal(url):
                self.report.skip(refusal, url)
                return None
            response = await fetcher.get(url)
            location = response.headers.get("location")
            if not (300 <= response.status < 400 and location):
                return response
            target = normalize(location, url)
            is_start = task.depth == 0
            if not target or not (is_start or is_same_site(target, self._frontier.start_url)):
                self.report.skip("moved to another site", url)
                return None
            if not self._frontier.claim(target):
                return None  # it is read under its own address
            if is_start:
                self._frontier.move_start(target)  # example.com that moved to example.org is that site now
            url = target
        raise FetchError("too many redirects")

    async def _permissions_for(self, fetcher: Fetcher, url: str) -> Permissions:
        host = origin(url)
        if host not in self._permissions:
            loading = load_permissions(fetcher, url, ignore_robots=self.options.ignore_robots)
            self._permissions[host] = asyncio.create_task(loading)
        permissions = await self._permissions[host]
        fetcher.delay = max(fetcher.delay, permissions.delay)
        return permissions

    async def _add_sitemap(self, fetcher: Fetcher) -> None:
        start_url = self._frontier.start_url
        permissions = await self._permissions_for(fetcher, start_url)
        for url in await find_pages(fetcher, start_url, permissions.sitemaps):
            self._add(url, "", 1)

    def _add(self, url: str, label: str, depth: int) -> None:
        if reason := self._frontier.add(url, label, depth):
            self.report.skip(reason, url)

    def _refusal(self, response: Response) -> str | None:
        self._count_failure(is_failure=response.status in (401, 403, 429) or response.status >= 500)
        if response.status in (401, 403):
            return "the site refused"
        if response.status != 200:
            return f"status {response.status}"
        if not response.headers.get("content-type", HTML[0]).lower().startswith(HTML):
            return "not a web page"
        return None

    async def _open(self, response: Response) -> tuple[Response, Document]:
        selectors = self.options.fields
        document = await asyncio.to_thread(read_document, response, selectors)
        is_empty = not any(document.fields.values()) if selectors else len(document.text) < ALMOST_EMPTY
        if self._browser and (self.options.browser == "always" or is_empty):
            response = await self._browser.render(response)
            document = await asyncio.to_thread(read_document, response, selectors)
        return response, document

    def _to_page(self, response: Response, document: Document, depth: int) -> Page | None:
        for url, label in document.links.items():
            self._add(url, label, depth + 1)
        if is_reserved(response.headers, document.meta):
            self.report.skip(RESERVED, response.url)
            return None
        if not document.text and not any(document.fields.values()):
            self.report.skip("no such fields" if self.options.fields else "no text", response.url)
            return None
        removed: Counter[str] = Counter()
        title, text = self._clean(document.title, removed), self._clean(document.text, removed)
        fields = {
            name: [self._clean(value, removed) for value in values]
            for name, values in document.fields.items()
        }
        content = json.dumps(fields, ensure_ascii=False) if fields else text
        sha256 = hashlib.sha256(content.encode()).hexdigest()
        if sha256 in self._contents:
            self.report.skip("same as another page", response.url)
            return None
        self._contents.add(sha256)
        self.report.personal_data_removed.update(removed)
        return Page(response.url, title, text, fields, depth, datetime.now(UTC), sha256)

    def _clean(self, text: str, removed: Counter[str]) -> str:
        if self.options.keep_personal_data:
            return text
        text, found = remove_personal_data(text, self.options.phone_region)
        removed.update(found)
        return text

    def _count_failure(self, *, is_failure: bool) -> None:
        self._failures = self._failures + 1 if is_failure else 0
        if self._failures >= self.options.max_failures:
            self.report.stopped_early = f"{self._failures} failures in a row, the site is refusing or down"
