<h1 align="center">Web Scraper</h1>

<p align="center">Turns a website into clean text for AI, without the noise and without the personal data.</p>

<p align="center"><img src="docs/scraper.gif" alt="Three busy pages are read one after another. Only the name and the price are kept, and the email address is replaced with a mark." width="100%"></p>

```bash
uvx --from git+https://github.com/RoyNativ-AI/Web-Scraper web-scraper https://docs.example.com
```

It reads the site and saves every page as Markdown text in `docs.example.com/pages.jsonl`, together with a report of where the text came from. You need [uv](https://docs.astral.sh/uv/). To keep the command, use `uv tool install git+https://github.com/RoyNativ-AI/Web-Scraper`.

## Take only what you need

Right click something on the page, choose Inspect, then Copy selector. Give it a name:

```bash
web-scraper https://books.toscrape.com --field name=h1 --field price=".product_main .price_color"
```

```json
{"url": "https://books.toscrape.com/...", "fields": {"name": ["Quarter Life Poetry"], "price": ["£50.89"]}}
```

CSS selectors and XPath both work. End a CSS selector with `@href` or `@src` to take an attribute.

## How it finds its way

- **Useful pages first.** It starts from the links and the sitemap, and reads what is close to your address first. With `--topic "refund policy"`, pages about that come before everything else, so a small `--max-pages` is spent well.
- **No endless loops.** Calendars, repeating paths and copies of the same page are recognized and left out.
- **Pages made with JavaScript.** With `--browser auto`, a page that comes almost empty is opened in Chrome.
- **Slows down when asked.** It waits as long as the site says, tries again, and stops when the site keeps refusing.

For the browser, install `"web-scraper[browser] @ git+https://github.com/RoyNativ-AI/Web-Scraper"`. It uses the Chrome you already have.

## Built for AI, with care

- **Personal data is removed.** Emails, phone numbers, card numbers, IBANs and IP addresses become marks such as `[email]`. It cannot recognize names or street addresses, so check the result if the site has them.
- **A site can say no.** It follows robots.txt, and skips pages that are reserved from AI use with the [TDM Reservation Protocol](https://www.w3.org/community/reports/tdmrep/CG-FINAL-tdmrep-20240510/) or `noai`.
- **You can show your sources.** `report.json` lists what was left out and why, and every page has its address, time and fingerprint. This helps with the records that the EU AI Act asks from model providers. It is not legal advice, and it does not make a project compliant by itself.
- **It stays out of private networks.** Every connection is checked, so a link cannot lead it to an internal server. With `--proxy`, the proxy looks up the names, so this check is up to the proxy.

## What it does not do

It says who it is, and does not get around a CAPTCHA, a login or a bot protection. When a site refuses, the report says so. Ask the owner for access or an API. For your own site there is `--ignore-robots`, and `--allow-private-addresses` for one on your network.

## All options

| Option | What it does |
|---|---|
| `-f markdown` or `csv` | One Markdown file for every page, or a table. The default is `jsonl` |
| `-o folder` | Where to save |
| `--field NAME=SELECTOR` | Save only this part of a page. Can be repeated |
| `--split 2000` | Split long pages into parts of this many characters |
| `--topic "words"` | Read pages about this first |
| `--include`, `--exclude` | Only some addresses, such as `"*/docs/*"` |
| `--max-pages`, `--max-depth` | Where to stop. The defaults are 500 pages, 5 links from the start |
| `--delay`, `--concurrency` | How fast. The defaults are 0.5 seconds between requests, 4 pages together |
| `--browser auto` or `always` | Run the page in Chrome |
| `--proxy URL` | Or set `WEB_SCRAPER_PROXY` |
| `--no-sitemap` | Follow links only |
| `--phone-region US` | Also find phone numbers without a country code |
| `--keep-personal-data` | Do not remove anything |

## In Python

```python
import asyncio

from web_scraper import Crawler, Options, Selector


async def main() -> None:
    options = Options(max_pages=50, fields=(Selector("name", "h1"),))
    crawler = Crawler("https://docs.example.com", options)
    async for page in crawler.pages():
        print(page.url, page.fields)
    print(crawler.report)


asyncio.run(main())
```

## Coming from version 1

Version 2 is a new program. `config.py` became options of the command, and `scan.py` is gone. The settings for paid proxy services were replaced by one `--proxy`. The old code is in the [history](https://github.com/RoyNativ-AI/Web-Scraper/tree/d23f5ef).

## Contribute

```bash
uv sync
uv run ruff check && uv run mypy && uv run pytest
```

The tests start a real small website on your computer and read it. One of them needs Chrome. Each part of the program has its own small file in `src/web_scraper`.

MIT License.
