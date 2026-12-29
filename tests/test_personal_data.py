import pytest
from conftest import Site, html

from web_scraper.personal_data import remove_personal_data


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Write to dana.levi+shop@example.co.il today", "Write to [email] today"),
        ("Call +972 3-123-4567 or +1 (212) 555-0123.", "Call [phone] or [phone]."),
        ("Card 4111 1111 1111 1111, thanks", "Card [card], thanks"),
        ("Pay to GB82 WEST 1234 5698 7654 32 now", "Pay to [iban] now"),
        ("From 203.0.113.7:", "From [ip]:"),
    ],
)
def test_removes(text: str, expected: str) -> None:
    assert remove_personal_data(text)[0] == expected


@pytest.mark.parametrize(
    "text",
    [
        "Version 1.2.3.4.5 came out on 2026-12-29 at 10:30",
        "Order 1234 5678 9012 3456 costs $1,299.00",
        "ISBN 978-3-16-148410-0",
        "The number 0000000000000000 and 999.999.999.999",
        "Follow @workshop and use a@b",
    ],
)
def test_keeps(text: str) -> None:
    assert remove_personal_data(text)[0] == text


def test_local_phones_need_a_region() -> None:
    text = "Call 212-555-0123"
    assert remove_personal_data(text)[0] == text
    assert remove_personal_data(text, "US")[0] == "Call [phone]"


async def test_in_a_page(site: Site) -> None:
    site.pages = {"/": html("dana@example.com", "<p>Or write to noa@example.com about your next order.</p>")}
    pages, crawler = await site.read()
    assert "@" not in pages["/"].title + pages["/"].text
    assert crawler.report.personal_data_removed["email"] >= 2
    pages, _ = await site.read(keep_personal_data=True)
    assert "noa@example.com" in pages["/"].text
