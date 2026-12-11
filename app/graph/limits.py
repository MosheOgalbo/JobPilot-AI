"""Stop a run when calls, time, or cost pass the settings. The answer stays translated."""

from __future__ import annotations

import time
from collections.abc import Callable
from contextvars import ContextVar, Token

from app.graph.state import JobPilotState
from app.i18n.catalog import Lang, t
from app.settings import Settings

Clock = Callable[[], float]
# שעון הבקשה הנוכחית. resume לא יורש את השעון של ההודעה הקודמת
_request_started: ContextVar[float | None] = ContextVar("jobpilot_request_started", default=None)


def begin_request() -> Token[float | None]:
    """Start the deadline at this HTTP turn. The checkpoint clock stays for the graph tests."""
    return _request_started.set(time.monotonic())


def end_request(token: Token[float | None]) -> None:
    """Drop the request clock so the next turn does not reuse it."""
    _request_started.reset(token)


def limit_reason(state: JobPilotState, settings: Settings, clock: Clock = time.monotonic) -> str | None:
    """Return the limit that is already used up, before the next model call."""
    if state.get("limit_hit"):
        return str(state["limit_hit"])
    # הקריאה הבאה הייתה עוברת את המונה
    if int(state.get("model_calls") or 0) >= settings.max_model_calls:
        return "model_calls"
    request_started = _request_started.get()
    if isinstance(request_started, (int, float)):
        # מדידה מול אותו שעון שנשמר בפתיחת הבקשה, לא מול חותמת ישנה
        if time.monotonic() - float(request_started) >= settings.request_deadline_seconds:
            return "deadline"
    else:
        started = state.get("started_at")
        if isinstance(started, (int, float)) and clock() - float(started) >= settings.request_deadline_seconds:
            return "deadline"
    if float(state.get("cost_usd") or 0) >= settings.max_cost_per_run_usd:
        return "cost"
    return None


def remaining_calls(
    state: JobPilotState,
    settings: Settings,
    count: int,
    cost_per_call: float,
    clock: Clock = time.monotonic,
) -> int:
    """How many model calls can still start. A call already over the cap is not counted."""
    room = 0
    calls = int(state.get("model_calls") or 0)
    spent = float(state.get("cost_usd") or 0)
    # כל מועמד נבדק כאילו הקריאות הקודמות באותה קבוצה כבר נספרו
    while room < count:
        projected: JobPilotState = {**state, "model_calls": calls + room, "cost_usd": spent + room * cost_per_call}
        if limit_reason(projected, settings, clock):
            break
        room += 1
    return room


def limit_update(state: JobPilotState, reason: str) -> dict[str, object]:
    """A translated stop, plus the steps that already finished."""
    lang = _lang(state)
    done = ", ".join(str(item) for item in state.get("completed") or []) or "-"
    # שתי שורות קטלוג: הסיבה, ואז מה כבר הושלם
    answer = f"{t(f'limit.{reason}', lang)} {t('status.limit_done', lang, done=done)}"
    return {"limit_hit": reason, "answer": answer, "errors": [reason]}


def _lang(state: JobPilotState) -> Lang:
    """Catalog language. Unknown values fall back to English."""
    return "he" if state.get("language") == "he" else "en"
