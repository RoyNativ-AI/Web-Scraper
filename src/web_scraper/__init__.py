"""Turns a website into clean text for AI, without the personal data."""

from .crawler import Crawler
from .models import Options, Page, Report
from .selectors import Selector

__all__ = ["Crawler", "Options", "Page", "Report", "Selector"]
