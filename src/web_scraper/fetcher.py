import asyncio
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Self
from urllib.parse import urljoin, urlsplit

import aiohttp

from .addresses import PrivateAddressError, PublicResolver, check_literal
from .models import USER_AGENT, Options

RETRIED = {429, 500, 502, 503, 504}
MAX_WAIT = 60.0
MAX_DELAY = 30.0
MAX_REDIRECTS = 5
PASSED_ON = {"accept", "accept-language", "content-type", "origin", "referer", "x-requested-with"}


class FetchError(Exception):
    """The address gave no answer. The message says why, in words for the report."""


@dataclass(frozen=True, slots=True)
class Response:
    url: str
    status: int
    headers: dict[str, str]  # names in lower case
    body: bytes
    charset: str | None


def seconds_to_wait(retry_after: str | None, attempt: int) -> float:
    """What the site asked for, or a little longer every time."""
    if retry_after:
        try:
            wait = float(retry_after)
        except ValueError:
            try:
                wait = (parsedate_to_datetime(retry_after) - datetime.now(UTC)).total_seconds()
            except (TypeError, ValueError):
                wait = 0
        return max(0.0, min(wait, MAX_WAIT))
    return min(2.0**attempt * random.uniform(0.5, 1), MAX_WAIT)  # noqa: S311


class Fetcher:
    """Sends requests one after another in time, and slows down when the site asks for it."""

    def __init__(self, options: Options) -> None:
        self._options = options
        self.delay = options.delay
        self._next_slot = 0.0
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> Self:
        is_direct = not (self._options.allow_private_addresses or self._options.proxy)
        resolver = PublicResolver() if is_direct else None  # a proxy looks up the names itself
        self._session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=self._options.concurrency, resolver=resolver),
            timeout=aiohttp.ClientTimeout(total=self._options.timeout),
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"},
            cookie_jar=aiohttp.DummyCookieJar(),
        )
        return self

    async def __aexit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if self._session:
            await self._session.close()

    async def get(self, url: str) -> Response:
        """One page. A redirect is given back as it is, so the crawler can check where it leads."""
        for attempt in range(1, self._options.attempts + 1):
            is_last = attempt == self._options.attempts
            retry_after = None
            try:
                response = await self._request(url)
                if response.status not in RETRIED or is_last:
                    return response
                retry_after = response.headers.get("retry-after")
                self.delay = min(max(self.delay * 2, 1), MAX_DELAY)
            except PrivateAddressError as error:
                raise FetchError("private address") from error
            except (aiohttp.ClientError, TimeoutError) as error:
                if isinstance(error.__cause__, PrivateAddressError):
                    raise FetchError("private address") from error
                if is_last:
                    raise FetchError("no answer") from error
            await asyncio.sleep(seconds_to_wait(retry_after, attempt))
        raise AssertionError("the last attempt always returns or raises")

    async def _wait_for_slot(self) -> None:
        now = time.monotonic()
        slot = max(now, self._next_slot)
        self._next_slot = slot + self.delay
        await asyncio.sleep(slot - now)

    async def _request(self, url: str) -> Response:
        await self._wait_for_slot()
        return await self._send("GET", url)

    async def load(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> Response:
        """Something that a page needs, such as a script. Every redirect is checked like a new address."""
        kept = {name: value for name, value in headers.items() if name in PASSED_ON}
        try:
            for _ in range(MAX_REDIRECTS + 1):
                response = await self._send(method, url, kept, body)
                location = response.headers.get("location")
                if not (300 <= response.status < 400 and location):
                    return response
                url = urljoin(url, location)
                if response.status == 303:
                    method, body = "GET", None
        except (aiohttp.ClientError, OSError, ValueError) as error:
            raise FetchError("no answer") from error
        raise FetchError("too many redirects")

    async def _send(
        self, method: str, url: str, headers: dict[str, str] | None = None, body_sent: bytes | None = None
    ) -> Response:
        if not self._session:
            raise RuntimeError("Use the fetcher with async with")
        if not self._options.allow_private_addresses:
            check_literal(urlsplit(url).hostname or "")
        async with self._session.request(
            method, url, headers=headers, data=body_sent, proxy=self._options.proxy, allow_redirects=False
        ) as response:
            body = b""
            async for part in response.content.iter_chunked(65_536):
                body += part
                if len(body) > self._options.max_bytes:
                    raise FetchError("too large")
            headers = {name.lower(): value for name, value in response.headers.items()}
            return Response(url, response.status, headers, body, response.charset)
