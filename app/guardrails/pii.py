"""Redact emails, phone numbers, and Israeli ID numbers before logs and traces.

A 9-digit string is redacted only when it passes the Israeli ID checksum, so a
random job id is left alone. The replacement never contains the original value.
"""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?:\+972|972|0)[\s\-]?5\d(?:[\s\-]?\d){7}|\+\d{8,15}")
_NINE_DIGITS = re.compile(r"(?<!\d)(\d{9})(?!\d)")


def redact_pii(text: str) -> str:
    """Return ``text`` with emails, phones, and checksum-valid IDs replaced."""
    # הסדר חשוב: מייל וטלפון קודם, כדי שמספר בתוך טלפון לא ייחשב תעודת זהות
    redacted = _EMAIL.sub("[email]", text)
    redacted = _PHONE.sub("[phone]", redacted)
    return _NINE_DIGITS.sub(_id_or_keep, redacted)


def _id_or_keep(match: re.Match[str]) -> str:
    """Replace a 9-digit group only when it is a valid Israeli ID."""
    # סכום ביקורת נכשל: משאירים את המספר, הוא יכול להיות מזהה משרה
    number = match.group(1)
    if _israeli_id_ok(number):
        return "[id]"
    return number


def _israeli_id_ok(number: str) -> bool:
    """Israeli ID checksum: alternating 1 and 2, digit-sum, divisible by 10."""
    total = 0
    for index, char in enumerate(number):
        product = int(char) * (1 if index % 2 == 0 else 2)
        # 12 נרשם כ-1+2
        if product > 9:
            product = (product // 10) + (product % 10)
        total += product
    return total % 10 == 0
