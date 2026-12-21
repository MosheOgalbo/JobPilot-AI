"""Pure routing. These functions do not call a model."""

from __future__ import annotations

from typing import Any

from app.graph.state import JobPilotState
from app.i18n.language import detect_language
from app.schemas.intent import Intent

_FLOWS = frozenset({"apply", "skills", "links", "people"})
_INDEPENDENT = frozenset({"skills", "links"})
_HITL = frozenset({"apply", "people"})


_MAX_PLAN = 3


def build_plan(intent: Intent) -> list[str]:
    """The flows this reading needs, primary first. At most three."""
    named = _unique([name for name in intent.agents if name in _FLOWS])
    follow = intent.follow_up if intent.follow_up in _FLOWS else None
    # שיחה בלי משימה אינה מסלול. משימה שצמודה אליה כן רצה
    if intent.intent not in _FLOWS:
        if follow and follow not in named:
            named.append(follow)
        return named[:_MAX_PLAN]
    plan: list[str] = [intent.intent]
    for name in named:
        if name not in plan:
            plan.append(name)
    # אותו מסלול פעמיים אינו בקשה שנייה
    if follow and follow not in plan:
        plan.append(follow)
    return plan[:_MAX_PLAN]


def order_plan(plan: list[str], *, has_fits: bool = False) -> list[str]:
    """Independent flows first, then flows that pause for a decision.

    Skills wait for apply when this turn has no fits yet, because the gap uses those fits.
    Links do not need a picked opening, so they run before the interrupt.
    """
    names = [name for name in plan if name in _FLOWS]
    links = [name for name in names if name == "links"]
    apply_planned = "apply" in names
    skills_early = [name for name in names if name == "skills" and (has_fits or not apply_planned)]
    hitl = [name for name in names if name in _HITL]
    skills_late = [name for name in names if name == "skills" and name not in skills_early]
    return [*links, *skills_early, *hitl, *skills_late]


def next_flow_node(state: JobPilotState) -> str:
    """The next node for the remaining plan. Two independent flows run together."""
    plan = [name for name in (state.get("plan") or []) if name in _FLOWS]
    step = int(state.get("plan_step") or 0)
    remaining = plan[step:]
    if not remaining:
        return "compose"
    batch = _independent_prefix(remaining)
    if len(batch) >= 2:
        return "parallel_flows"
    return f"{remaining[0]}_flow"


def _independent_prefix(remaining: list[str]) -> list[str]:
    """Skills and links at the front of the remaining plan."""
    batch: list[str] = []
    for name in remaining:
        if name not in _INDEPENDENT:
            break
        batch.append(name)
    return batch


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
    planned = [item for item in (state.get("plan") or []) if item in _FLOWS]
    # הרשימה שנבנתה מההבנה קודמת לתווית הבודדת, כשהיא כבר נשמרה
    if name == "chat":
        if planned:
            return next_flow_node(state)
        return "chat"
    if name not in _FLOWS:
        return "clarify"
    if planned:
        return next_flow_node(state)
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
    return next_flow_node(state)


def route_after_review(state: JobPilotState) -> str:
    """A pass ends the turn. A missing flow runs next. Otherwise the reply is rewritten once."""
    if not state.get("review_send_back"):
        return "respond"
    pending = [name for name in (state.get("review_pending") or []) if name in _FLOWS]
    if pending:
        if len(_independent_prefix(pending)) >= 2:
            return "parallel_flows"
        return f"{pending[0]}_flow"
    return "rework"


def _unique(names: list[str]) -> list[str]:
    """Keep the first time each flow appears."""
    seen: list[str] = []
    for name in names:
        if name not in seen:
            seen.append(name)
    return seen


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
