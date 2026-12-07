"""Pure routing. These functions do not call a model."""

from __future__ import annotations

from typing import Any

from app.graph.state import JobPilotState
from app.i18n.language import detect_language

_FLOWS = frozenset({"apply", "skills", "links", "people"})


def route_by_intent(state: JobPilotState) -> str:
    """Send a low-confidence or missing intent to clarify. A hit limit ends the run."""
    # תקרה שנפרצה חשובה יותר מניתוב. התשובה כבר מתורגמת
    if state.get("limit_hit"):
        return "respond"
    parsed = intent_view(state.get("intent"))
    threshold = float(state.get("intent_threshold") or 0.7)
    # אין סיווג, או ביטחון מתחת לסף: שואלים, לא מנחשים
    if parsed is None or parsed[1] < threshold:
        return "clarify"
    name, _confidence = parsed
    if name not in _FLOWS:
        return "clarify"
    return f"{name}_flow"


def route_after_critic(state: JobPilotState) -> str:
    """Pass goes to approval. Two failed rewrites escalate. Otherwise write again."""
    if state.get("limit_hit"):
        return "end"
    report = state.get("critic_report") or {}
    if report.get("passed"):
        return "approve_draft"
    limit = int(state.get("max_rewrites") or 2)
    # סופרים תיקונים שכבר בוצעו. השוויון לסף עוצר את הלולאה
    if int(state.get("rewrite_count") or 0) < limit:
        return "writer"
    return "escalate"


def route_after_select(state: JobPilotState) -> str:
    """A cancelled choice writes nothing and leaves the flow."""
    if state.get("limit_hit") or not state.get("selected_job_id"):
        return "end"
    return "writer"


def route_after_escalate(state: JobPilotState) -> str:
    """Cancel stops. Edit or an informed approval continues to the write card."""
    if state.get("limit_hit"):
        return "end"
    report = state.get("critic_report") or {}
    if report.get("passed"):
        return "approve_draft"
    return "end"


def route_entry(text: str) -> str:
    """Hebrew or mixed text is normalized before the supervisor sees it."""
    if detect_language(text) == "en":
        return "supervisor"
    return "preprocess_hebrew"


def intent_view(raw: Any) -> tuple[str, float] | None:
    """Read a stored intent dict. Anything else is treated as missing."""
    if not isinstance(raw, dict):
        return None
    name = raw.get("intent")
    if not isinstance(name, str):
        return None
    try:
        confidence = float(raw.get("confidence") or 0)
    except (TypeError, ValueError):
        return None
    return name, confidence
