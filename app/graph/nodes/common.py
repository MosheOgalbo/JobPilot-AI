"""Shared helpers for nodes: language, prompts, limits, and the last user text."""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any, cast

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from app.db.memory import memory_for_prompt, memory_preface, session_from_messages
from app.errors import JobPilotError
from app.graph.deps import GraphDeps
from app.graph.limits import limit_reason, limit_update
from app.graph.state import JobPilotState
from app.i18n.catalog import Lang
from app.i18n.language import detect_language
from app.llm.factory import is_light_agent
from app.llm.provider import call_structured
from app.prompts.loader import load_prompt

# כל משימה מחזיקה את הפורטים של הגרף שלה. בניית גרף שני לא דורסת את הראשון
_deps: ContextVar[GraphDeps | None] = ContextVar("jobpilot_graph_deps", default=None)


def bind_deps(deps: GraphDeps) -> None:
    """Remember the ports for the current task. Tests still call this before a node."""
    _deps.set(deps)


def set_deps(deps: GraphDeps) -> Token[GraphDeps | None]:
    """Bind ports for one graph call. The caller resets the token afterwards."""
    return _deps.set(deps)


def reset_deps(token: Token[GraphDeps | None]) -> None:
    """Restore the ports that were bound before this graph call."""
    try:
        _deps.reset(token)
    except ValueError:
        # ביטול זרם עלול לסגור את הגנרטור בהקשר אחר. מאפסים במקום לקרוס
        _deps.set(None)


def deps() -> GraphDeps:
    """The ports bound by ``build_graph``. Tests bind the same object."""
    bound = _deps.get()
    if bound is None:
        raise RuntimeError("graph dependencies were not bound")
    return bound


def classified_text(state: JobPilotState) -> str:
    """Normalized Hebrew when preprocess ran. Otherwise the raw user line."""
    results = state.get("nlp_results") or []
    if results:
        last = results[-1]
        if isinstance(last, dict):
            normalized = str(last.get("normalized_text") or "").strip()
            # נירמול ריק לא מחליף את מה שהמשתמש באמת כתב
            if normalized:
                return normalized
    return last_user_text(state)


def last_user_text(state: JobPilotState) -> str:
    """The latest human message. Tool and model messages are ignored."""
    messages = state.get("messages") or []
    for message in reversed(messages):
        if getattr(message, "type", "") != "human":
            continue
        content = message.content
        return content if isinstance(content, str) else str(content)
    return ""


def language_of(state: JobPilotState) -> Lang:
    """Stored language, otherwise detection. Mixed text uses Hebrew."""
    if state.get("language") == "he":
        return "he"
    if state.get("language") == "en":
        return "en"
    return "en" if detect_language(last_user_text(state)) == "en" else "he"


def thread_of(state: JobPilotState, config: RunnableConfig | None) -> str:
    """Prefer the checkpoint thread. The state copy is the fallback."""
    configurable = (config or {}).get("configurable") or {}
    if isinstance(configurable, dict) and configurable.get("thread_id"):
        return str(configurable["thread_id"])
    return str(state.get("thread_id") or "")


def run_stamp(state: JobPilotState, config: RunnableConfig | None) -> dict[str, Any]:
    """Fill the clock and the thread once. Later nodes only read them."""
    settings = deps().settings
    started = state.get("started_at")
    if not isinstance(started, (int, float)):
        started = deps().clock()
    rewrites = state.get("max_rewrites")
    return {
        "started_at": float(started),
        "thread_id": thread_of(state, config),
        "run_id": str(state.get("run_id") or ""),
        "language": language_of(state),
        "intent_threshold": float(state.get("intent_threshold") or settings.intent_confidence_threshold),
        "max_rewrites": int(settings.max_rewrites if rewrites is None else rewrites),
    }


def ask(
    state: JobPilotState,
    role: str,
    schema: type[BaseModel],
    prompt_name: str,
    user_text: str,
) -> tuple[BaseModel | None, dict[str, Any]]:
    """One structured model call, or a translated stop when a limit is already hit."""
    settings = deps().settings
    reason = limit_reason(state, settings, deps().clock)
    if reason:
        return None, limit_update(state, reason)
    messages = model_messages(state, prompt_name, user_text)
    try:
        value = invoke_prepared(role, schema, messages)
    except JobPilotError:
        return None, limit_update(state, "provider")
    calls = int(state.get("model_calls") or 0) + 1
    spent = float(state.get("cost_usd") or 0) + deps().call_cost()
    update: dict[str, Any] = {"model_calls": calls, "cost_usd": spent}
    # אחרי החיוב בודקים אם הקריאה הזו עצמה חצתה תקרה. הקריאה הבאה תיעצר
    projected = cast(JobPilotState, {**state, **update})
    after = limit_reason(projected, settings, deps().clock)
    if after == "cost":
        update.update(limit_update(projected, "cost"))
    return value, update


def model_messages(state: JobPilotState, prompt_name: str, user_text: str) -> list[dict[str, str]]:
    """The system prompt plus one user text. Tests read the text from ``deps.seen``."""
    # הרשימה היא לצפייה בבדיקות. היא לא גלאי הזרקה, לא נכתבת ללוג, וחסומה כדי שלא תצבור PII
    seen = deps().seen
    seen.append(user_text)
    if len(seen) > 32:
        del seen[:-32]
    lang = language_of(state)
    # הזיכרון הוא הודעת משתמש נפרדת, לא הוראת מערכת. הבקשה הנוכחית נשארת אחרונה
    stored = str(state.get("session_summary") or "").strip()
    summary = stored or session_from_messages(list(state.get("messages") or []))
    remembered = state.get("user_memory") or []
    raw_lines = [str(item) for item in remembered] if isinstance(remembered, list) else []
    # כל צומת מקבל רק את תחומי הזיכרון ששייכים לו
    lines = memory_for_prompt(raw_lines, prompt_name)
    system = load_prompt(prompt_name, lang)
    if prompt_name == "supervisor":
        # הסף מגיע מההגדרות, לא מספר קשיח בתוך קובץ הפרומפט
        settings = deps().settings
        system = f"{system}\nintent_confidence_threshold={settings.intent_confidence_threshold}\n"
    messages: list[dict[str, str]] = [{"role": "system", "content": system}]
    preface = memory_preface(summary, lines)
    if preface:
        messages.append({"role": "user", "content": preface})
    messages.append({"role": "user", "content": user_text})
    return messages


def invoke_prepared(role: str, schema: type[BaseModel], messages: list[dict[str, str]]) -> BaseModel:
    """One model call. The caller updates the counters after the threads join."""
    model = deps().model_for(role)
    return call_structured(
        deps().settings,
        "light" if is_light_agent(role) else "main",
        schema,
        messages,
        primary=model,
    )


def human(text: str) -> HumanMessage:
    """One user turn."""
    return HumanMessage(text)
