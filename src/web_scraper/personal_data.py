"""Replaces personal details that have a clear shape. It cannot recognize names or street addresses."""

import re
from collections import Counter
from collections.abc import Callable
from ipaddress import ip_address

from phonenumbers import PhoneNumberMatcher

EMAIL = re.compile(r"\b[\w.+-]+@(?:[\w-]+\.)+[^\W\d_]{2,}\b")
CARD = re.compile(r"(?<![\w.])\d(?:[ -]?\d){12,18}(?![\w.]*\d)")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")
IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.]*\d)")


def is_card(text: str) -> bool:
    """The Luhn check, which every card number passes and most other numbers do not."""
    digits = [int(digit) for digit in reversed(re.sub(r"\D", "", text))]
    doubled = (sum(divmod(digit * 2, 10)) for digit in digits[1::2])
    return len(set(digits)) > 1 and (sum(digits[::2]) + sum(doubled)) % 10 == 0


def is_iban(text: str) -> bool:
    code = text.replace(" ", "")
    return (
        15 <= len(code) <= 34
        and int("".join(str(int(letter, 36)) for letter in code[4:] + code[:4])) % 97 == 1
    )


def is_ip(text: str) -> bool:
    try:
        ip_address(text)
    except ValueError:
        return False
    return True


SHAPES: tuple[tuple[str, re.Pattern[str], Callable[[str], bool]], ...] = (
    ("email", EMAIL, lambda _: True),
    ("iban", IBAN, is_iban),
    ("card", CARD, is_card),
    ("ip", IP, is_ip),
)


def remove_personal_data(text: str, phone_region: str | None = None) -> tuple[str, Counter[str]]:
    """The text with marks such as [email], and how many of each kind were replaced."""
    removed: Counter[str] = Counter()
    for name, shape, is_real in SHAPES:

        def replace(match: re.Match[str], name: str = name, is_real: Callable[[str], bool] = is_real) -> str:
            if not is_real(match[0]):
                return match[0]
            removed[name] += 1
            return f"[{name}]"

        text = shape.sub(replace, text)
    phones = list(PhoneNumberMatcher(text, phone_region))
    for phone in reversed(phones):  # from the end, so the earlier positions stay correct
        text = f"{text[: phone.start]}[phone]{text[phone.end :]}"
    if phones:
        removed["phone"] = len(phones)
    return text, removed
