"""Decides what to read next. The most useful addresses come first, so a small page limit is spent well."""

import heapq
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import count
from urllib.parse import unquote, urlsplit

from .models import Options
from .urls import is_same_site, is_wanted

MAX_VARIATIONS = 30  # addresses that differ only after the question mark
MAX_REPEATS = 3
MAX_LENGTH = 1000


@dataclass(frozen=True, slots=True, order=True)
class Task:
    rank: float  # lower is sooner
    order: int
    url: str = field(compare=False)
    depth: int = field(compare=False)


def is_trap(url: str) -> bool:
    """A calendar or a broken link can create endless addresses, such as /a/b/a/b/a/b."""
    segments = [segment for segment in urlsplit(url).path.split("/") if segment]
    return len(url) > MAX_LENGTH or max(Counter(segments).values(), default=0) >= MAX_REPEATS


def words_of(text: str) -> set[str]:
    return set(re.findall(r"\w{2,}", unquote(text).lower()))


class Frontier:
    def __init__(self, start_url: str, options: Options) -> None:
        self._options = options
        self._topic = words_of(options.topic)
        self._variations: Counter[str] = Counter()
        self._order = count()
        self._tasks: list[Task] = []
        self._seen: set[str] = set()
        self.move_start(start_url)

    def __len__(self) -> int:
        return len(self._tasks)

    def move_start(self, url: str) -> None:
        self.start_url = url
        self._folder = urlsplit(url).path.rpartition("/")[0] + "/"
        if self._mark(url):
            heapq.heappush(self._tasks, Task(float("-inf"), next(self._order), url, 0))

    def claim(self, url: str) -> bool:
        """True the first time an address is seen. Used when a redirect leads to it."""
        return self._mark(url)

    def add(self, url: str, label: str, depth: int) -> str | None:
        """Adds an address, or says why it is left out. None when it was added or is not of interest."""
        if url in self._seen or depth > self._options.max_depth or not is_same_site(url, self.start_url):
            return None
        if not is_wanted(url, self._options.include, self._options.exclude):
            return None
        self._mark(url)
        parts = urlsplit(url)
        if parts.query:
            self._variations[parts.path] += 1
        if is_trap(url) or self._variations[parts.path] > MAX_VARIATIONS:
            return "looks endless"
        heapq.heappush(self._tasks, Task(self._rank(url, label, depth), next(self._order), url, depth))
        return None

    def next(self) -> Task | None:
        return heapq.heappop(self._tasks) if self._tasks else None

    def _mark(self, url: str) -> bool:
        is_new = url not in self._seen
        self._seen.add(url)
        return is_new

    def _rank(self, url: str, label: str, depth: int) -> float:
        parts = urlsplit(url)
        on_topic = len(self._topic & words_of(f"{url} {label}"))
        is_near = parts.path.startswith(self._folder)
        return depth + bool(parts.query) - is_near - 5 * on_topic
