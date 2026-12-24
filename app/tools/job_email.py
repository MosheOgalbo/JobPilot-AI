"""Pick the apply address from a job posting. The address is data, never a send trigger."""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HINT = re.compile(
    r"(apply|application|jobs|careers|hr|recruit|mailto|email|קו\"ח|קו״ח|שלח|מייל|דוא\"ל|דוא״ל)",
    re.IGNORECASE,
)


def clean_email(value: str) -> str:
    """Return ``value`` when it is one email address, otherwise an empty string."""
    text = value.strip()
    # כתובת שלמה בלבד. טקסט מסביב לא נכנס לשדה הנמען
    if _EMAIL.fullmatch(text):
        return text
    return ""


def apply_email_from_text(text: str) -> str:
    """Choose one address from posting text. A hinted apply line wins over a later address."""
    found = list(_EMAIL.finditer(text or ""))
    if not found:
        return ""
    hinted: list[str] = []
    for match in found:
        start = max(0, match.start() - 48)
        window = text[start : match.end()]
        # רמז ליד הכתובת אומר שזה יעד הגשה, לא כתובת אקראית בתיאור
        if _HINT.search(window):
            hinted.append(match.group(0))
    if hinted:
        return hinted[0]
    return found[0].group(0)


def posting_apply_email(explicit: str, text: str) -> str:
    """Prefer the field on the posting. Fall back to an address written in the description."""
    chosen = clean_email(explicit)
    if chosen:
        return chosen
    return apply_email_from_text(text)
