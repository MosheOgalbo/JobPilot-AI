"""Message catalogs. A missing key raises so a test catches it before a user does."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

Lang = Literal["he", "en"]

_DIR = Path(__file__).resolve().parent / "messages"


@lru_cache
def messages(lang: Lang) -> dict[str, str]:
    """Load one catalog. The file is small and read once per process."""
    # הקובץ הוא מקור האמת לטקסט שמוצג למשתמש
    path = _DIR / f"{lang}.json"
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise TypeError(f"{path.name} must be a JSON object")
    return {str(key): str(value) for key, value in loaded.items()}


def t(key: str, lang: Lang, **params: object) -> str:
    """Translate ``key``. A missing key raises ``KeyError``."""
    # מפתח חסר עדיף כשגיאה בבדיקה, לא כטקסט ריק במסך
    template = messages(lang)[key]
    return template.format(**params)


def missing_keys() -> dict[str, set[str]]:
    """Keys that exist in only one language. Both sets should be empty."""
    # הפרש ריק בשני הכיוונים אומר שהקטלוגים תואמים
    he, en = set(messages("he")), set(messages("en"))
    return {"missing_in_he": en - he, "missing_in_en": he - en}


def approval_label(tool: str, lang: Lang) -> str:
    """The approval-card label for a write tool."""
    # כל כלי כתיבה מקבל משפט משלו. כלי לא מוכר נופל להודעת שגיאה מתורגמת.
    if tool == "gmail_create_draft":
        return t("approval.gmail_draft", lang)
    if tool == "tracker_upsert":
        return t("approval.tracker_upsert", lang)
    if tool == "outreach_save_draft":
        return t("approval.outreach_draft", lang)
    return t("error.unknown_tool", lang, tool=tool)


def error_text(code: str, lang: Lang, **params: object) -> str:
    """Translated message for a stable English error code."""
    # הקוד נשאר באנגלית אצל הקורא. כאן רק המשפט שמוצג.
    return t(f"error.{code}", lang, **params)
