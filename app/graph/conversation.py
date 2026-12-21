"""Follow-ups in the same chat. No model and no tool calls."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.graph.session_lookup import names_a_task, normalize_question, thread_attached

# סדר הכרטיס. «הראשונה» היא המשרה הראשונה שמוצגת, לא שורה אקראית בלוח
_ORDINALS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (0, ("הראשונה", "הראשון", "the first", "first one")),
    (1, ("השנייה", "השניה", "השני", "the second", "second one")),
    (2, ("השלישית", "השלישי", "the third", "third one")),
)
# תחילת משפט שמוסיפה אילוץ לחיפוש שכבר רץ
_CONSTRAINT_STARTS = ("רק ", "only ", "just ", "תתמקד", "תמקד", "focus on", "focus ")
# אישור טיוטה. אף ביטוי כאן לא פותח כלי שליחה
_APPROVE = (
    "approve",
    "תאשר",
    "אשר את",
    "תשלח את הטיוטה",
    "תשלח את המועמדות",
    "שלח את הטיוטה",
    "create the draft",
)
_FIT = ("תשווה", "השוו", "compare", "התאמה ל")
_KEEP = ("אותה", "אותו", "את זו", "את זה", "this one", "that one", "הזאת")
# תשובה מפורשת לשאלת «להשאיר או לחפש מחדש». ביטוי קצר מדי היה תופס משפט אחר
_KEEP_LIST = (
    "keep the current list",
    "keep the list",
    "keep this list",
    "השאר את הרשימה",
    "להשאיר את הרשימה",
    "תשאיר את הרשימה",
)
_NEW_SEARCH = (
    "start a new search",
    "new search",
    "search again",
    "חיפוש חדש",
    "לחפש מחדש",
    "תחפש מחדש",
    "חפש מחדש",
)
# הפניה למשהו שכבר נאמר או לקובץ. «משרה» לבדה אינה הפניה
_POINTING = (
    "משרה זאת",
    "משרה הזו",
    "משרה הזאת",
    "המשרה הזו",
    "המשרה הזאת",
    "המשרה זאת",
    "את זו",
    "את זה",
    "אותה",
    "אותו",
    "הקובץ",
    "המסמך",
    "מהקובץ",
    "לפי הקובץ",
    "שצירפתי",
    "צירפתי את",
    "this job",
    "that job",
    "this role",
    "that role",
    "this one",
    "that one",
    "the file",
    "the document",
    "i attached",
    "from the file",
    "לפי הקוח",
    "לפי הקובץ",
    "לפי המסמך",
    "לפי הקורות",
    "הקוח",
    "הקו״ח",
    'הקו"ח',
    "קורות חיים",
    "according to the cv",
    "according to my cv",
    "from my cv",
)
# מילות חיפוש בלי תפקיד. python או backend לא נמצאות כאן
_SEARCH_ONLY = frozenset(
    {
        "חפש",
        "חיפוש",
        "תחפש",
        "תמצא",
        "מצא",
        "לי",
        "עבודה",
        "משרה",
        "משרות",
        "בבקשה",
        "אפשר",
        "רוצה",
        "אני",
        "find",
        "search",
        "look",
        "job",
        "jobs",
        "work",
        "please",
        "for",
        "me",
        "a",
        "the",
    }
)
_TOKEN = re.compile(r"[A-Za-z\u0590-\u05FF0-9]{3,}")


def wants_new_search(text: str) -> bool:
    """True when the user asked to drop the open list and search again."""
    folded = normalize_question(text)
    return any(phrase in folded for phrase in _NEW_SEARCH)


def wants_keep_list(text: str) -> bool:
    """True when the user asked to keep the openings already on the card."""
    folded = normalize_question(text)
    return any(phrase in folded for phrase in _KEEP_LIST)


def is_constraint(text: str) -> bool:
    """True when this line narrows the search that is already underway."""
    folded = normalize_question(text)
    return any(folded.startswith(prefix) for prefix in _CONSTRAINT_STARTS)


def is_fit_question(text: str) -> bool:
    """True when the user wants a comparison, not a new shortlist."""
    folded = normalize_question(text)
    return any(word in folded for word in _FIT)


def is_draft_approval(text: str) -> bool:
    """True when the user is confirming the draft card. This never sends mail."""
    folded = normalize_question(text)
    return any(phrase in folded for phrase in _APPROVE)


def vague_search(text: str) -> bool:
    """True when the line asks to search and does not name a role or a skill."""
    folded = normalize_question(text)
    if not any(word in folded for word in ("חפש", "חיפוש", "find", "search", "עבודה", "משרה", "job")):
        return False
    # נשארה מילה כמו python. זה חיפוש חדש, לא «תחפש לפי הקובץ»
    specific = [token for token in _TOKEN.findall(folded) if token.casefold() not in _SEARCH_ONLY]
    return not specific


def answers_with_file(text: str) -> bool:
    """True when the line answers a question by pointing at the CV or the file."""
    folded = normalize_question(text)
    return any(
        phrase in folded
        for phrase in ("לפי הקוח", "לפי הקובץ", "לפי המסמך", "לפי הקורות", "הקוח", "קורות", "the cv", "the file")
    )


def read_uploaded_file(text: str, messages: Sequence[Any]) -> bool:
    """True when this turn should be answered from the saved file, not by another question."""
    if points_at_prior(text) or answers_with_file(text):
        return True
    # «חפש» ו«חפש לי עבודה» אחרי צירוף קובץ כבר יודעים את התפקיד
    return vague_search(text) and thread_attached(messages)


def points_at_prior(text: str) -> bool:
    """True when this line points at an earlier turn or at the attached file."""
    folded = normalize_question(text)
    # «כך» פותח המשך. חיפוש שמנקוב תפקיד חדש לא נכנס לכאן
    if folded.startswith("כך "):
        return True
    return any(phrase in folded for phrase in _POINTING)


def keeps_current_opening(text: str) -> bool:
    """True when the line is about the opening already chosen."""
    folded = normalize_question(text)
    if is_fit_question(text) or is_draft_approval(text):
        return True
    return any(word in folded for word in _KEEP)


def search_text(current: str, earlier: list[str], *, reply: str = "", document: str = "") -> str:
    """The current line plus the last task, when this line continues it or points at it."""
    prior = [line for line in earlier if names_a_task(line)]
    # תשובה או קובץ שהועברו כבר נבחרו כהקשר. «משרה זאת» לא מוחקת אותם
    carry = bool(reply.strip() or document.strip()) or is_constraint(current) or not names_a_task(current)
    carry = carry or points_at_prior(current)
    parts: list[str] = []
    if carry and prior:
        parts.append(prior[-1])
    if reply.strip():
        parts.append(reply.strip())
    if document.strip():
        parts.append(document.strip())
    parts.append(current)
    if len(parts) == 1:
        return current
    return "\n".join(parts)


def ordinal_job_id(text: str, jobs: list[dict[str, object]]) -> str:
    """The listed opening an ordinal points at. Empty when the line names none."""
    folded = normalize_question(text)
    for index, phrases in _ORDINALS:
        if any(phrase in folded for phrase in phrases) and index < len(jobs):
            return str(jobs[index].get("job_id") or "")
    return ""


def decision_for_card(message: str, card: dict[str, object]) -> dict[str, object] | None:
    """A chat line that answers the open card. None leaves the card waiting."""
    kind = str(card.get("type") or "")
    if kind == "select_job":
        raw_jobs = card.get("jobs")
        jobs = [item for item in raw_jobs if isinstance(item, dict)] if isinstance(raw_jobs, list) else []
        picked = ordinal_job_id(message, jobs) or _label_job_id(message, jobs)
        if picked:
            return {"type": "select", "job_id": picked}
        # חיפוש חדש נאמר במפורש. כל משפט אחר משאיר את הרשימה פתוחה
        if wants_new_search(message):
            return {"type": "cancel", "refine": True}
        return None
    if kind in {"approve_draft", "approve_outreach"} and is_draft_approval(message):
        return {"type": "approve"}
    return None


def _label_job_id(text: str, jobs: list[dict[str, object]]) -> str:
    """One company or title named in the reply. A new task is not a pick."""
    # «מצא משרת backend» הוא חיפוש. הוא לא בחירה בכרטיס שכבר פתוח
    if names_a_task(text):
        return ""
    folded = normalize_question(text)
    found: list[str] = []
    for job in jobs:
        for key in ("company", "title"):
            label = str(job.get(key) or "").casefold().strip()
            if len(label) >= 4 and label in folded:
                job_id = str(job.get("job_id") or "")
                if job_id:
                    found.append(job_id)
                break
    unique = set(found)
    if len(unique) == 1:
        return found[0]
    return ""
