"""Greetings that should be answered without a model or a tool."""

from __future__ import annotations

import re

_SPACE = re.compile(r"\s+")
_MARKS = re.compile(r"[!?.,،\"'״׳]+")
_TASK = (
    "משרה",
    "עבודה",
    "קורות",
    "מיומנות",
    "קישור",
    "פנייה",
    "פער",
    "job",
    "role",
    "skill",
    "apply",
    "linkedin",
)
_WORDS = frozenset(
    {
        "היי",
        "הי",
        "שלום",
        "אהלן",
        "בוקר",
        "טוב",
        "ערב",
        "צהריים",
        "תודה",
        "רבה",
        "מה",
        "נשמע",
        "קורה",
        "שלומך",
        "מי",
        "אתה",
        "את",
        "hi",
        "hey",
        "hello",
        "thanks",
        "thank",
        "you",
        "good",
        "morning",
        "evening",
        "how",
        "are",
        "who",
    }
)


def is_smalltalk(text: str) -> bool:
    """True when the whole message is a greeting and names no job task."""
    # מילה של משימה מבטלת את הקיצור, כדי ש«היי, מצא משרה» כן ירוץ
    folded = _MARKS.sub("", text).casefold().strip()
    folded = _SPACE.sub(" ", folded)
    if not folded or any(word in folded for word in _TASK):
        return False
    parts = folded.split(" ")
    return len(folded) <= 40 and all(part in _WORDS for part in parts)


def is_attachment_only(text: str) -> bool:
    """True when the message is only the saved-file note and names no task."""
    # שורה נוספת עם משימה חייבת להגיע לסוכן
    folded = _SPACE.sub(" ", text).strip()
    if "\n" in text:
        return False
    hebrew = folded.startswith("צירפתי את המסמך ") and folded.endswith("הוא בבנק הראיות.")
    english = folded.startswith("I attached ") and folded.endswith("It is in the evidence bank.")
    return hebrew or english


def attachment_name(text: str) -> str:
    """The file name inside a saved-file note. Empty when the note is not one."""
    folded = _SPACE.sub(" ", text).strip()
    if folded.startswith("צירפתי את המסמך ") and folded.endswith(". הוא בבנק הראיות."):
        return folded.removeprefix("צירפתי את המסמך ").removesuffix(". הוא בבנק הראיות.").strip()
    if folded.startswith("I attached ") and folded.endswith(". It is in the evidence bank."):
        return folded.removeprefix("I attached ").removesuffix(". It is in the evidence bank.").strip()
    return ""
