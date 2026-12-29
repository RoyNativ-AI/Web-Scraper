import argparse
import asyncio
import os
import re
import sys
from pathlib import Path
from typing import get_args
from urllib.parse import urlsplit

from .crawler import Crawler
from .models import BrowserUse, Options, Report
from .output import open_output, write_report
from .selectors import parse_field

DEFAULTS = Options()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="web-scraper", description="Turns a website into clean text for AI, without the personal data."
    )
    add = parser.add_argument
    add("url", help="where to start, such as https://docs.example.com")
    add("-o", "--output", type=Path, help="a new folder for the result, named after the site by default")
    add("-f", "--format", choices=("jsonl", "markdown", "csv"), default="jsonl")
    add(
        "--field",
        action="append",
        default=[],
        metavar="NAME=SELECTOR",
        help='save only this part of a page, such as price=".price". Copy the selector from Inspect',
    )
    add("--split", type=int, metavar="CHARACTERS", help="split long pages, for jsonl and csv")
    add("--max-pages", type=int, default=DEFAULTS.max_pages, help="default %(default)s")
    add(
        "--max-depth",
        type=int,
        default=DEFAULTS.max_depth,
        help="links away from the start, default %(default)s",
    )
    add(
        "--include",
        action="append",
        default=[],
        metavar="PATTERN",
        help='only these addresses, such as "*/docs/*"',
    )
    add("--exclude", action="append", default=[], metavar="PATTERN")
    add("--topic", default="", metavar="WORDS", help="read pages about this first")
    add("--no-sitemap", action="store_true", help="only follow links")
    add(
        "--browser",
        choices=get_args(BrowserUse),
        default=DEFAULTS.browser,
        help="run the page in Chrome: auto does it only for pages that come almost empty",
    )
    add("--proxy", default=os.environ.get("WEB_SCRAPER_PROXY"), help="or set WEB_SCRAPER_PROXY")
    add("--ignore-robots", action="store_true", help="only for a site that is yours, or with its permission")
    add("--delay", type=float, default=DEFAULTS.delay, help="seconds between requests, default %(default)s")
    add(
        "--concurrency",
        type=int,
        default=DEFAULTS.concurrency,
        help="pages at the same time, default %(default)s",
    )
    add("--phone-region", metavar="COUNTRY", help="such as US, to also find local phone numbers")
    add(
        "--keep-personal-data", action="store_true", help="do not remove emails, phones, cards, IBANs and IPs"
    )
    add("--allow-private-addresses", action="store_true", help="for a site on your own network")
    return parser


def print_summary(report: Report, folder: Path) -> None:
    print(f"\nSaved {report.pages} {'page' if report.pages == 1 else 'pages'} in {folder}")
    for reason, urls in sorted(report.skipped.items()):
        print(f"  Skipped {len(urls)}: {reason}")
    if report.personal_data_removed:
        removed = ", ".join(f"{count} {name}" for name, count in report.personal_data_removed.most_common())
        print(f"  Personal data removed: {removed}")
    if report.stopped_early:
        print(f"  Stopped early: {report.stopped_early}")


async def run(crawler: Crawler, folder: Path, kind: str, limit: int | None) -> None:
    try:
        with open_output(folder, kind, limit, [field.name for field in crawler.options.fields]) as write:
            async for page in crawler.pages():
                write(page)
                print(page.url)
    finally:
        write_report(folder, crawler.report)
        print_summary(crawler.report, folder)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.split is not None and args.split < 100:
        parser.error("--split must be at least 100")
    try:
        options = Options(
            max_pages=args.max_pages,
            max_depth=args.max_depth,
            include=tuple(args.include),
            exclude=tuple(args.exclude),
            fields=tuple(parse_field(field) for field in args.field),
            topic=args.topic,
            use_sitemap=not args.no_sitemap,
            browser=args.browser,
            proxy=args.proxy,
            ignore_robots=args.ignore_robots,
            delay=args.delay,
            concurrency=args.concurrency,
            phone_region=args.phone_region.upper() if args.phone_region else None,
            keep_personal_data=args.keep_personal_data,
            allow_private_addresses=args.allow_private_addresses,
        )
        crawler = Crawler(args.url, options)
    except ValueError as error:
        parser.error(str(error))
    folder = args.output or Path(re.sub(r"[^\w.-]", "-", urlsplit(crawler.report.start_url).netloc))
    if folder.exists():
        parser.error(f"{folder} already exists, choose another folder with --output")
    folder.mkdir(parents=True)
    try:
        asyncio.run(run(crawler, folder, args.format, args.split))
    except KeyboardInterrupt:
        sys.exit(130)
    except RuntimeError as error:
        sys.exit(str(error))
    sys.exit(0 if crawler.report.pages else 1)
