"""Language detection and the line every system prompt ends with."""

from __future__ import annotations

import re
from typing import Literal

Lang = Literal["he", "en"]
Detected = Literal["he", "en", "mixed"]

LANGUAGE_NAMES: dict[Lang, str] = {"he": "Hebrew", "en": "English"}

# אותיות לטיניות, וכל תו בטווח העברי כולל ניקוד, נספרים כיחס.
_HEBREW = re.compile(r"[\u0590-\u05FF]")
_LATIN = re.compile(r"[A-Za-z]")


def hebrew_ratio(text: str) -> float:
    """Share of letters that fall in the Hebrew block. No letters means 0."""
    # ניקוד נספר כעברית. ספרות ופיסוק לא נספרים בכלל.
    hebrew = len(_HEBREW.findall(text))
    latin = len(_LATIN.findall(text))
    total = hebrew + latin
    if total == 0:
        return 0.0
    return hebrew / total


def detect_language(text: str) -> Detected:
    """``he`` at 30% or more, ``en`` when there is no Hebrew, otherwise ``mixed``."""
    # משפט עברי עם מונחים באנגלית נשאר עברית כל עוד יש מספיק אותיות עבריות
    ratio = hebrew_ratio(text)
    if ratio >= 0.3:
        return "he"
    return "en" if ratio == 0 else "mixed"


def resolve_language(explicit: str | None, text: str, default: Lang = "he") -> Lang:
    """Explicit ``lang`` or ``Accept-Language`` wins, then detection, then the default.

    ``mixed`` uses ``default``. A Hebrew request that also contains Python stays Hebrew
    when the Hebrew share is at least 30%.
    """
    # שפה שהלקוח שלח גוברת על הזיהוי, גם אם הטקסט בשפה השנייה
    chosen = _explicit_lang(explicit)
    if chosen is not None:
        return chosen
    detected = detect_language(text)
    if detected == "mixed":
        return default
    return detected


def html_dir(lang: Lang) -> str:
    """``rtl`` for Hebrew pages, ``ltr`` for English."""
    # כיוון העמוד. קוד וכתובות נשארים ltr בנפרד.
    return "rtl" if lang == "he" else "ltr"


def language_directive(lang: Lang) -> str:
    """The last line of every system prompt."""
    # שמות השפות באנגלית, כמו במפרט. המונחים הטכניים נשארים באנגלית.
    name = LANGUAGE_NAMES[lang]
    return f"Respond in {name}. Keep technical terms and identifiers in English."


def _explicit_lang(value: str | None) -> Lang | None:
    """Read ``he`` or ``en`` from a bare tag or the first Accept-Language entry."""
    # לוקחים את השפה הראשונה בכותרת, בלי משקלי q
    if value is None:
        return None
    first = value.split(",")[0].split(";")[0].strip().lower()
    if first.startswith("he"):
        return "he"
    if first.startswith("en"):
        return "en"
    return None
