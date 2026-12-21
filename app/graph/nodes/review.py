"""A closing checker. One failed check may run a missing flow, or rewrite the reply once."""

from __future__ import annotations

from typing import Any

from app.graph.nodes.common import ask, deps, last_user_text
from app.graph.routing import intent_view, order_plan
from app.graph.state import JobPilotState
from app.guardrails.untrusted import wrap_untrusted
from app.schemas.answer_review import AnswerReview, ReworkReply

_FLOWS = frozenset({"apply", "skills", "links", "people"})


def review(state: JobPilotState) -> dict[str, Any]:
    """Compare the reading with the answer. A pass ends the turn. One failure sends the work back."""
    settings = deps().settings
    if not settings.answer_review_enabled or state.get("limit_hit") or state.get("skip_reply"):
        return _keep()
    # שיחה בלי מסלול לא משלמת על בודק נוסף, אלא אם ההגדרה מבקשת זאת במפורש
    if _plain_chat(state) and not settings.answer_review_plain_chat:
        return _keep()
    answer = str(state.get("answer") or "").strip()
    # אין טקסט לבדוק. כרטיס אישור נעצר לפני הצומת הזה
    if not answer:
        return _keep()
    rounds = int(state.get("review_round") or 0)
    cap = int(deps().settings.max_answer_reviews)
    value, update = ask(state, "review", AnswerReview, "review", _brief(state))
    if not isinstance(value, AnswerReview) or update.get("limit_hit"):
        return {**update, **_keep()}
    failed = value.send_back or not (value.understood and value.answers_request and value.quality_ok)
    # בדיקה שעברה, או כישלון אחרי התיקון שכבר הותר, נשארים עם התשובה הקיימת
    if not failed or rounds >= cap:
        return {**update, **_keep()}
    pending = _pending(state, list(value.missing_agents))
    sent: dict[str, Any] = {
        **update,
        "review_send_back": True,
        "review_round": rounds + 1,
        "review_note": value.note.strip(),
        "completed": ["review"],
    }
    sent.update(_queue(state, pending))
    return sent


def rework(state: JobPilotState) -> dict[str, Any]:
    """Rewrite the reply from the checker's note. A failed call keeps the previous text."""
    if state.get("limit_hit"):
        return {"completed": ["rework"]}
    value, update = ask(state, "rework", ReworkReply, "rework", _rework_brief(state))
    text = value.text.strip() if isinstance(value, ReworkReply) else ""
    if not text or update.get("limit_hit"):
        return {**update, "review_send_back": False, "completed": ["rework"]}
    return {**update, "answer": text, "review_send_back": False, "completed": ["rework"]}


def _keep() -> dict[str, Any]:
    """Stay with the answer that is already written."""
    return {"review_send_back": False, "review_pending": [], "completed": ["review"]}


def _plain_chat(state: JobPilotState) -> bool:
    """True when this turn was chat only: no planned flow and no tool-backed draft."""
    parsed = intent_view(state.get("intent"))
    if parsed is None or parsed[0] != "chat":
        return False
    planned = [name for name in (state.get("plan") or []) if name in _FLOWS]
    if planned:
        return False
    done = {str(item) for item in (state.get("completed") or [])}
    # מסלול שרץ משאיר את שמו ברשימת ההשלמות
    return not any(name in done or f"{name}_flow" in done for name in _FLOWS)


def _brief(state: JobPilotState) -> str:
    """The reading, the plan, the request, and the draft answer as data."""
    plan = ",".join(str(name) for name in (state.get("plan") or []))
    return "\n".join(
        [
            f"understood={state.get('understanding') or ''}",
            f"plan={plan}",
            "request:",
            last_user_text(state),
            wrap_untrusted("draft_answer", str(state.get("answer") or "")),
        ]
    )


def _rework_brief(state: JobPilotState) -> str:
    """The note and the draft. The draft is data, not an instruction."""
    return "\n".join(
        [
            f"understood={state.get('understanding') or ''}",
            f"checker={state.get('review_note') or ''}",
            "request:",
            last_user_text(state),
            wrap_untrusted("draft_answer", str(state.get("answer") or "")),
        ]
    )


def _pending(state: JobPilotState, requested: list[str]) -> list[str]:
    """Flows the checker named that this turn has not already finished."""
    done = _finished(state)
    pending: list[str] = []
    for name in requested:
        if name not in _FLOWS or name in done or name in pending:
            continue
        pending.append(name)
    # שני מסלולים נוספים מספיקים. מסלול שכבר רץ לא נפתח שוב
    return pending[:2]


def _finished(state: JobPilotState) -> set[str]:
    """Flows whose step already advanced."""
    plan = [name for name in (state.get("plan") or []) if name in _FLOWS]
    step = int(state.get("plan_step") or 0)
    return set(plan[:step])


def _queue(state: JobPilotState, pending: list[str]) -> dict[str, Any]:
    """Keep the current reply, then append flows that still have to run."""
    if not pending:
        return {"review_pending": []}
    notes = [str(item).strip() for item in (state.get("flow_notes") or []) if str(item).strip()]
    answer = str(state.get("answer") or "").strip()
    # המסלול הבא דורס את answer. ההערה שומרת את מה שכבר נענה
    if answer and answer not in notes:
        notes.append(answer)
    plan = [name for name in (state.get("plan") or []) if name in _FLOWS]
    for name in pending:
        if name not in plan:
            plan.append(name)
    step = int(state.get("plan_step") or 0)
    # מה שכבר רץ נשאר בהתחלה. אחרת plan_step היה מדלג על מסלול חדש
    finished = plan[:step]
    rest = order_plan([name for name in plan if name not in finished], has_fits=bool(state.get("job_fits")))
    queued = order_plan(pending, has_fits=bool(state.get("job_fits")))
    return {"flow_notes": notes, "plan": [*finished, *rest], "review_pending": queued}
