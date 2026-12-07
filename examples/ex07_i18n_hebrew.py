"""Example 07 - Hebrew + English: language detection, translated messages, RTL, prompt directive, prefix rules.

Run:  python examples/ex07_i18n_hebrew.py      (pure Python, no model)

The prefix stripper is a tiny RULE-BASED fallback (NOT AI, not a real morphological analyzer) - the
design doc's provider chain puts Melingo / DictaBERT / Stanza before it.

Sources (adapted, not copied):
- Design doc v1.1 chapter 11 (Hebrew prefixes ו ה ב ל מ ש כ; HebrewNlpResult; provider chain)
- Unicode Hebrew block U+0590-U+05FF: https://en.wikipedia.org/wiki/Hebrew_(Unicode_block)
- RTL authoring: https://www.w3.org/International/questions/qa-html-dir  (dir="rtl" / dir="auto")
"""

from __future__ import annotations

import re
from typing import Literal

Lang = Literal["he", "en"]

# הודעות ממשק לפי מפתח, בשתי השפות (בפרויקט: app/i18n/messages/he.json ו-en.json)
MESSAGES: dict[Lang, dict[str, str]] = {
    "en": {
        "approval.title": "Approve this action?",
        "approval.approve": "Approve",
        "approval.reject": "Reject",
        "error.approval_pending": "An action is waiting for your approval.",
        "draft.created": "Draft created for {company} (not sent).",
    },
    "he": {
        "approval.title": "לאשר את הפעולה?",
        "approval.approve": "אישור",
        "approval.reject": "דחייה",
        "error.approval_pending": "יש פעולה שממתינה לאישור שלך.",
        "draft.created": "נוצרה טיוטה עבור {company} (לא נשלחה).",
    },
}
# שמות השפות להנחיה בפרומפט
LANGUAGE_NAMES: dict[Lang, str] = {"he": "Hebrew", "en": "English"}
# תחיליות נפוצות בעברית (לפי פרק 11 במסמך התכנון)
PREFIXES = ("ו", "ה", "ב", "ל", "מ", "ש", "כ")
# מילים שמתחילות באות "תחילית" אבל היא חלק מהמילה - לא נוגעים בהן
PROTECTED = {"משרה", "משרות", "מפתח", "ביצועים", "למידה", "שפה", "הנדסה", "כתיבה"}


def hebrew_ratio(text: str) -> float:
    """Share of letters that are Hebrew (0..1)."""
    # כל האותיות בטקסט (עבריות ולטיניות)
    letters = re.findall(r"[A-Za-z\u05D0-\u05EA]", text)
    if not letters:
        return 0.0
    # כמה מהן עבריות
    return sum(1 for ch in letters if "\u05d0" <= ch <= "\u05ea") / len(letters)


def detect_language(text: str) -> Literal["he", "en", "mixed"]:
    """he if >= 30% Hebrew letters, en if none, otherwise mixed."""
    # מחשבים את יחס האותיות העבריות
    ratio = hebrew_ratio(text)
    if ratio >= 0.3:
        return "he"
    return "en" if ratio == 0 else "mixed"


def resolve_language(explicit: str | None, text: str, default: Lang = "he") -> Lang:
    """explicit request language > detected language > DEFAULT_LANGUAGE."""
    # שפה שהמשתמש ביקש במפורש (שדה lang או Accept-Language) גוברת
    if explicit in ("he", "en"):
        return explicit  # type: ignore[return-value]
    # אחרת לפי זיהוי; "mixed" נופל לברירת המחדל
    detected = detect_language(text)
    return detected if detected in ("he", "en") else default  # type: ignore[return-value]


def t(key: str, lang: Lang, **params: str) -> str:
    """Translate a message key; a missing key raises so tests catch it."""
    # שולפים את התבנית ומציבים פרמטרים
    return MESSAGES[lang][key].format(**params)


def missing_keys() -> dict[str, set[str]]:
    """Keys present in one language but not the other (a unit test asserts this is empty)."""
    # הפרש הקבוצות בכל כיוון
    he, en = set(MESSAGES["he"]), set(MESSAGES["en"])
    return {"missing_in_he": en - he, "missing_in_en": he - en}


def html_dir(lang: Lang) -> str:
    """dir attribute for the page: rtl for Hebrew."""
    # עברית נכתבת מימין לשמאל
    return "rtl" if lang == "he" else "ltr"


def language_directive(lang: Lang) -> str:
    """Line appended to every system prompt so the model answers in the user's language."""
    # מונחים טכניים ומזהים נשארים באנגלית גם בתשובה בעברית
    return f"Respond in {LANGUAGE_NAMES[lang]}. Keep technical terms, code and identifiers in English."


def strip_prefix(word: str) -> str:
    """Remove ONE common Hebrew prefix from a word of 4+ letters, unless the word is protected."""
    # מילה מוגנת או קצרה מדי: לא נוגעים
    if word in PROTECTED or len(word) < 4:
        return word
    # מסירים תחילית אחת אם המילה מתחילה בה
    return word[1:] if word.startswith(PREFIXES) else word


def normalize_hebrew(text: str) -> list[str]:
    """Tokenize and strip prefixes; English words (Python, Docker) are kept as-is, lower-cased."""
    # מפרקים למילים; מקף מפריד בין תחילית למילה לועזית ("ב-Python")
    tokens = re.findall(r"[A-Za-z0-9+#.]+|[\u05D0-\u05EA]+", text)
    # מדלגים על אותיות בודדות שנשארו מ"ב-" או "ו-"
    tokens = [tok for tok in tokens if len(tok) > 1]
    # מחילים הסרת תחיליות רק על מילים עבריות
    return [strip_prefix(tok) if re.match(r"[\u05D0-\u05EA]", tok) else tok.lower() for tok in tokens]


def demo() -> dict[str, object]:
    """Show detection, translation, RTL and normalization."""
    samples = ["Find backend jobs at JFrog", "חפש משרות Backend בתל אביב", "Python developer, ניסיון 3 שנים"]
    for s in samples:
        # זיהוי שפה ובחירת שפת תשובה
        print(f"{s!r:40} detect={detect_language(s):5} resolve={resolve_language(None, s)}")
    # תרגום הודעה עם פרמטר
    print(t("draft.created", "he", company="JFrog"), "|", t("draft.created", "en", company="JFrog"))
    print("dir:", html_dir("he"), html_dir("en"), "| missing keys:", missing_keys())
    print("directive:", language_directive("he"))
    # נרמול: "בפיתוח" -> "פיתוח", "והניסיון" -> "הניסיון" (תחילית אחת בכל פעם, בכוונה שמרני)
    norm = normalize_hebrew("ניסיון בפיתוח ב-Python ו-Docker והניסיון במשרה")
    print("normalized:", norm)
    return {"norm": norm}


if __name__ == "__main__":
    demo()
