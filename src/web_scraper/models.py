from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, get_args

from .selectors import Selector

USER_AGENT = "Web-Scraper/2.0 (+https://github.com/RoyNativ-AI/Web-Scraper)"

BrowserUse = Literal["auto", "always", "never"]


@dataclass(frozen=True, slots=True)
class Options:
    """What to read, and how gently. Times are in seconds."""

    max_pages: int = 500
    max_depth: int = 5
    include: tuple[str, ...] = ()  # only addresses that match one of these, such as */docs/*
    exclude: tuple[str, ...] = ()
    fields: tuple[Selector, ...] = ()  # keep only these parts of a page, instead of its text
    topic: str = ""  # read pages about this first
    use_sitemap: bool = True
    browser: BrowserUse = "never"  # auto opens Chrome only for pages that come almost empty
    proxy: str | None = None
    ignore_robots: bool = False  # only for a site that is yours, or with its permission
    concurrency: int = 4
    delay: float = 0.5  # between two requests, a longer one in robots.txt wins
    timeout: float = 30
    attempts: int = 3
    max_bytes: int = 10_000_000  # for one page
    max_failures: int = 10  # stop after this many in a row
    keep_personal_data: bool = False
    phone_region: str | None = None  # such as US, to also find numbers without a country code
    allow_private_addresses: bool = False  # for a site on your own network

    def __post_init__(self) -> None:
        for name in ("max_pages", "concurrency", "attempts", "max_bytes", "max_failures", "timeout"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be more than 0")
        for name in ("max_depth", "delay"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} cannot be negative")
        names = [field.name for field in self.fields]
        if len(set(names)) < len(names):
            raise ValueError("every field needs its own name")
        if self.browser not in get_args(BrowserUse):
            raise ValueError("browser must be auto, always or never")


@dataclass(frozen=True, slots=True)
class Page:
    url: str
    title: str
    text: str  # Markdown, empty when fields were asked for
    fields: dict[str, list[str]]
    depth: int
    fetched_at: datetime
    sha256: str  # of the text or the fields


@dataclass(slots=True)
class Report:
    """Where the text came from, what was left out, and why."""

    start_url: str
    started_at: datetime
    finished_at: datetime | None = None
    pages: int = 0
    skipped: dict[str, list[str]] = field(default_factory=dict)  # addresses by reason
    personal_data_removed: Counter[str] = field(default_factory=Counter)
    stopped_early: str | None = None

    def skip(self, reason: str, url: str) -> None:
        self.skipped.setdefault(reason, []).append(url)
