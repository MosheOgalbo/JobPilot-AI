"""Pure routing. These functions do not call a model."""

from __future__ import annotations

from typing import Any

from app.graph.state import JobPilotState
from app.i18n.language import detect_language
from app.schemas.intent import Intent

_FLOWS = frozenset({"apply", "skills", "links", "people"})


def build_plan(intent: Intent) -> list[str]:
    """The primary flow, then one different follow-up. Never more than two."""
    # שיחה חופשית אינה מסלול משימה, ואין לה המשך
    if intent.intent not in _FLOWS:
        return []
    plan: list[str] = [intent.intent]
    follow = intent.follow_up
    # אותו מסלול פעמיים אינו בקשה שנייה
    if follow and follow != intent.intent and follow in _FLOWS:
        plan.append(follow)
    return plan


def route_by_intent(state: JobPilotState) -> str:
    """Send a low-confidence or missing intent to clarify. A hit limit ends the run."""
    # תקרה שנפרצה חשובה יותר מניתוב. התשובה כבר מתורגמת
    if state.get("limit_hit"):
        return "respond"
    # הכוונה ברורה, אבל חסר תפקיד, מקום, או פער. שואלים לפני המסלול
    if str(state.get("clarify_topic") or "").strip():
        return "clarify"
    parsed = intent_view(state.get("intent"))
    threshold = float(state.get("intent_threshold") or 0.7)
    # אין סיווג, או ביטחון מתחת לסף: שואלים, לא מנחשים
    if parsed is None or parsed[1] < threshold:
        return "clarify"
    name, _confidence = parsed
    # שיחה בלי כלים. ביטחון נמוך כבר חזר להבהרה למעלה
    if name == "chat":
        return "chat"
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
    """Cancel stops. A knowing acceptance is not an evidence pass, and it still continues."""
    if state.get("limit_hit"):
        return "end"
    report = state.get("critic_report") or {}
    # passed הוא אימות ראיות. user_accepted הוא החלטה של המשתמש אחרי ההסלמה
    if report.get("passed") or report.get("user_accepted"):
        return "approve_draft"
    return "end"


def route_after_advance(state: JobPilotState) -> str:
    """Run the next planned flow. A stop, a limit, or a finished plan goes to compose."""
    if state.get("limit_hit") or state.get("chain_stop"):
        return "compose"
    plan = [name for name in (state.get("plan") or []) if name in _FLOWS]
    step = int(state.get("plan_step") or 0)
    if step < len(plan):
        return f"{plan[step]}_flow"
    return "compose"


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
