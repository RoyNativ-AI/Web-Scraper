from aiohttp import web
from conftest import STORY, Site, html, links

SCRIPT = f"""
fetch("/data").then((answer) => answer.text()).then((text) => {{
  document.querySelector("main").innerHTML = "<p>" + text + " {STORY} {STORY} {STORY}</p><a href='/a'>a</a>";
}});
"""


async def test_page_that_is_filled_by_code(site: Site) -> None:
    site.pages = {
        "/": "<html><body><main></main><script src='/app.js'></script></body></html>",
        "/app.js": web.Response(text=SCRIPT, content_type="text/javascript"),
        "/data": web.Response(text="Loaded later."),
        "/a": html("a", "<p>" + "Plenty of text without any code. " * 10 + "</p>" + links("/")),
    }
    pages, crawler = await site.read()
    assert not pages
    assert "no text" in crawler.report.skipped
    site.requests.clear()
    pages, _ = await site.read(browser="auto")
    assert set(pages) == {"/", "/a"}
    assert "Loaded later." in pages["/"].text
    assert site.requests["/"] == 1
