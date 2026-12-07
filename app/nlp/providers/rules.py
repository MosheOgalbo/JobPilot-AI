"""Rule-based Hebrew normalization. Not AI, and not a real morphological analyzer.

Prefixes ו ה ב ל מ ש כ, including a second prefix, are stripped except for a
safeguard word list. English tokens such as Python and Docker stay as they are.
"""

from __future__ import annotations

import re

from app.schemas.hebrew_nlp import HebrewNlpResult, NlpEntity

# תחיליות של אות אחת. שתיים מהן ברצף מכסות צירוף כמו "וה".
_PREFIXES = frozenset("והבלמשכ")
# מילים שהאות הראשונה שלהן נראית כמו תחילית והיא חלק מהמילה
_PROTECTED = frozenset(
    {
        "משרה",
        "משרות",
        "מפתח",
        "מפתחת",
        "ביצועים",
        "למידה",
        "שפה",
        "הנדסה",
        "כתיבה",
        "מנהל",
        "שרת",
        "כלים",
        "בסיס",
    }
)
_FINALS = str.maketrans({"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"})
_TOKEN = re.compile(r"[A-Za-z0-9+#.]+|[\u05D0-\u05EA]+")
_NIQQUD = re.compile(r"[\u0591-\u05C7]")


# מילונים קטנים. ערך הוא הלמה שחוזרת בישות.
def _folded(table: dict[str, str]) -> dict[str, str]:
    """Index a glossary by the final-letter-folded form."""
    return {fold_finals(name): lemma for name, lemma in table.items()}


_TECHNOLOGY = {
    "python": "Python",
    "docker": "Docker",
    "fastapi": "FastAPI",
    "kubernetes": "Kubernetes",
    "react": "React",
    "sql": "SQL",
    "aws": "AWS",
    "git": "Git",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "langchain": "LangChain",
}
_SKILLS = {
    "פיתוח": "פיתוח",
    "ניסיון": "ניסיון",
    "בדיקות": "בדיקות",
    "נתונים": "נתונים",
}
_TITLES = {
    "מפתח": "מפתח",
    "מפתחת": "מפתחת",
    "מהנדס": "מהנדס",
    "מהנדסת": "מהנדסת",
    "backend": "backend",
    "frontend": "frontend",
    "fullstack": "fullstack",
}
_SENIORITY = {
    "junior": "junior",
    "senior": "senior",
    "mid": "mid",
    "בכיר": "בכיר",
    "בכירה": "בכירה",
    "ג'וניור": "ג'וניור",
    "סיניור": "סיניור",
}
_LOCATIONS = ("תל אביב", "ירושלים", "חיפה", "הרצליה", "רמת גן", "באר שבע")


class RulesProvider:
    """Always available. The chain uses it so a missing model does not break the run."""

    name = "rules"

    async def analyze(self, text: str) -> HebrewNlpResult:
        """Normalize and match the small glossary. This is rules, not a model."""
        # אותו טקסט תמיד נותן אותן ישויות
        return HebrewNlpResult(
            source="fallback",
            normalized_text=normalize_text(text),
            entities=find_entities(text),
            provider_status="ok",
            provider=self.name,
        )


def strip_prefixes(word: str) -> str:
    """Strip up to two prefix letters. Protected words and short words stay whole."""
    current = word
    for _ in range(2):
        # מילה מוגנת, או קצרה מדי, לא נחתכת
        if current in _PROTECTED or len(current) < 4:
            return current
        if current[0] not in _PREFIXES:
            return current
        current = current[1:]
    return current


def normalize_text(text: str) -> str:
    """Drop niqqud and flatten quotes and whitespace. Final letters stay readable."""
    # ניקוד יורד. אות סופית נשארת בטקסט, ומתקפלת רק במפתח החיפוש.
    cleaned = _NIQQUD.sub("", text)
    cleaned = cleaned.replace("״", '"').replace("׳", "'").replace("“", '"').replace("”", '"')
    cleaned = cleaned.replace("„", '"').replace("’", "'").replace("‘", "'")
    return " ".join(cleaned.split())


def fold_finals(word: str) -> str:
    """Map ך ם ן ף ץ to the regular letter so a lookup does not miss a lemma."""
    # "סוף" ו"סופ" נפגשים באותו מפתח. הטקסט שמוצג לא משתנה.
    return word.translate(_FINALS)


_TECHNOLOGY_INDEX = _folded(_TECHNOLOGY)
_SKILL_INDEX = _folded(_SKILLS)
_TITLE_INDEX = _folded(_TITLES)
_SENIORITY_INDEX = _folded(_SENIORITY)


def find_entities(text: str) -> list[NlpEntity]:
    """Match locations, then tokens, on the normalized text."""
    normalized = normalize_text(text)
    covered: list[tuple[int, int]] = []
    found: list[NlpEntity] = []
    # ביטוי של שתי מילים קודם, כדי ש"תל אביב" לא יתפרק
    for phrase in _LOCATIONS:
        start = normalized.find(phrase)
        if start < 0:
            continue
        end = start + len(phrase)
        found.append(NlpEntity(text=phrase, typ="location", lemma=phrase, start=start, end=end))
        covered.append((start, end))
    for match in _TOKEN.finditer(normalized):
        if _overlaps(match.start(), match.end(), covered):
            continue
        if len(match.group()) <= 1:
            continue
        entity = _entity_for(match.group(), match.start(), match.end())
        if entity is not None:
            found.append(entity)
    found.sort(key=lambda item: item.start)
    return found


def _entity_for(token: str, start: int, end: int) -> NlpEntity | None:
    """Classify one token. English is lower-cased for the lookup and kept in the lemma."""
    if re.match(r"[A-Za-z]", token):
        keys = [token.lower()]
    else:
        # קודם המילה כפי שהיא, ואחר כך בלי תחילית, כדי ש"בכירה" לא תהפוך ל"כירה"
        stripped = strip_prefixes(token)
        keys = [fold_finals(token)]
        if stripped != token:
            keys.append(fold_finals(stripped))
    for key in keys:
        found = _lookup(token, key, start, end)
        if found is not None:
            return found
    return None


def _lookup(token: str, key: str, start: int, end: int) -> NlpEntity | None:
    """Return the entity for one lookup key."""
    # הסדר קובע כפילות: טכנולוגיה לפני תפקיד, כדי ש-Python לא ייחשב תפקיד
    if key in _TECHNOLOGY_INDEX:
        return NlpEntity(text=token, typ="technology", lemma=_TECHNOLOGY_INDEX[key], start=start, end=end)
    if key in _TITLE_INDEX:
        return NlpEntity(text=token, typ="title", lemma=_TITLE_INDEX[key], start=start, end=end)
    if key in _SENIORITY_INDEX:
        return NlpEntity(text=token, typ="seniority", lemma=_SENIORITY_INDEX[key], start=start, end=end)
    if key in _SKILL_INDEX:
        return NlpEntity(text=token, typ="skill", lemma=_SKILL_INDEX[key], start=start, end=end)
    return None


def _overlaps(start: int, end: int, covered: list[tuple[int, int]]) -> bool:
    """True when the token sits inside a phrase that was already taken."""
    return any(start < right and end > left for left, right in covered)
