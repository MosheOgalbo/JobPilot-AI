"""Follow-ups in the same chat. No model and no tool calls."""

from __future__ import annotations

from app.graph.session_lookup import names_a_task, normalize_question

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


def keeps_current_opening(text: str) -> bool:
    """True when the line is about the opening already chosen."""
    folded = normalize_question(text)
    if is_fit_question(text) or is_draft_approval(text):
        return True
    return any(word in folded for word in _KEEP)


def search_text(current: str, earlier: list[str]) -> str:
    """The current line plus the last task, when this line only continues it."""
    prior = [line for line in earlier if names_a_task(line)]
    # אילוץ או הפניה בלי משימה חדשה לא מוחקים את התפקיד שכבר ביקשו
    if prior and (is_constraint(current) or not names_a_task(current)):
        return "\n".join([*prior[-1:], current])
    return current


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
        # אילוץ חדש סוגר את הכרטיס הישן כדי שהחיפוש ירוץ שוב עם המגבלה
        if is_constraint(message):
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
