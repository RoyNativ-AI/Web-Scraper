"""What the site allows. See robots.txt (RFC 9309) and the W3C TDM Reservation Protocol."""

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from protego import Protego

from .fetcher import Fetcher, FetchError, Response
from .models import USER_AGENT
from .urls import origin

RESERVED = "reserved for AI"
NOT_ALLOWED = "robots.txt"
NOTHING_ALLOWED = "User-agent: *\nDisallow: /"
ROBOT = USER_AGENT.partition("/")[0]


def _matches(pattern: str, path: str) -> bool:
    is_exact = pattern.endswith("$")
    parts = pattern.removesuffix("$").split("*")
    return bool(re.match(".*".join(map(re.escape, parts)) + ("$" if is_exact else ""), path))


@dataclass(slots=True)
class Permissions:
    """The rules of one host."""

    robots: Any  # Protego has no types
    reserved: list[tuple[str, bool]] = field(default_factory=list)  # path pattern, is it reserved

    @property
    def sitemaps(self) -> list[str]:
        return list(self.robots.sitemaps)

    @property
    def delay(self) -> float:
        return float(self.robots.crawl_delay(ROBOT) or 0)

    def refusal(self, url: str) -> str | None:
        """Why this address may not be read, or None."""
        if not self.robots.can_fetch(url, ROBOT):
            return NOT_ALLOWED
        path = urlsplit(url).path
        is_reserved = next((value for pattern, value in self.reserved if _matches(pattern, path)), False)
        return RESERVED if is_reserved else None


def is_reserved(headers: dict[str, str], meta: dict[str, str]) -> bool:
    """The page itself says that it may not be used for AI."""
    if "1" in (headers.get("tdm-reservation", "").strip(), meta.get("tdm-reservation", "").strip()):
        return True
    robots = f"{headers.get('x-robots-tag', '')},{meta.get('robots', '')}".lower()
    return "noai" in re.split(r"[,:\s]+", robots)


def _read_reservations(response: Response) -> list[tuple[str, bool]]:
    if response.status != 200:
        return []
    try:
        rules = json.loads(response.body)
        return [(str(rule["location"]), int(rule["tdm-reservation"]) == 1) for rule in rules]
    except (ValueError, TypeError, KeyError):
        return []


async def _load_robots(fetcher: Fetcher, url: str) -> str:
    """The rules. When they exist but cannot be read, nothing is allowed, as RFC 9309 says."""
    try:
        answer = await fetcher.get(f"{origin(url)}/robots.txt")
    except FetchError:
        return NOTHING_ALLOWED
    if answer.status >= 500 or answer.status == 429:
        return NOTHING_ALLOWED
    return answer.body.decode("utf-8", "replace") if answer.status == 200 else ""


async def load_permissions(fetcher: Fetcher, url: str, *, ignore_robots: bool) -> Permissions:
    robots = Protego.parse("" if ignore_robots else await _load_robots(fetcher, url))
    try:
        reserved = _read_reservations(await fetcher.get(f"{origin(url)}/.well-known/tdmrep.json"))
    except FetchError:
        reserved = []
    return Permissions(robots, reserved)
