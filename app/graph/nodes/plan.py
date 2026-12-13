"""Run the next planned flow, then speak only from answers the flows already wrote."""

from __future__ import annotations

from typing import Any

from app.graph.nodes.common import language_of, last_user_text
from app.graph.session_lookup import clip_for_reply
from app.graph.state import JobPilotState
from app.i18n.catalog import t


def advance(state: JobPilotState) -> dict[str, Any]:
    """Remember this flow's answer and move the plan forward."""
    notes = [str(item).strip() for item in (state.get("flow_notes") or []) if str(item).strip()]
    answer = str(state.get("answer") or "").strip()
    # אותה תשובה לא נשמרת פעמיים כשהצומת רץ שוב אחרי resume
    if answer and (not notes or notes[-1] != answer):
        notes.append(answer)
    step = int(state.get("plan_step") or 0) + 1
    return {"flow_notes": notes, "plan_step": step, "completed": ["advance"]}


def compose(state: JobPilotState) -> dict[str, Any]:
    """Join verified flow answers, or ask one question when none came back."""
    # תקרת ריצה כבר כתבה את המשפט. לא דורסים אותו בחיבור
    if state.get("limit_hit"):
        return {"completed": ["compose"]}
    # חידוד חיפוש כבר סגר את הכרטיס. אין מה להציג בתור הזה
    if state.get("skip_reply"):
        return {"answer": "", "completed": ["compose"]}
    notes = [str(item).strip() for item in (state.get("flow_notes") or []) if str(item).strip()]
    if not notes:
        return {"answer": _next_question(state), "completed": ["compose"]}
    return {"answer": "\n\n".join(notes), "completed": ["compose"]}


def _next_question(state: JobPilotState) -> str:
    """One catalog question. A picked opening is not the same as a cold start."""
    lang = language_of(state)
    if str(state.get("selected_job_id") or "").strip():
        return t("compose.ask_selected", lang)
    return t("clarify.question", lang, text=clip_for_reply(last_user_text(state)))
