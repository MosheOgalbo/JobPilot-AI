"""Classify the latest user message. Low confidence is handled by the router."""

from __future__ import annotations

from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from app.graph.nodes.common import ask, human, language_of, last_user_text, run_stamp
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.schemas.intent import Intent


def supervisor(state: JobPilotState, config: RunnableConfig) -> dict[str, Any]:
    """Ask the light model for an Intent. A limit replaces the classification."""
    stamp = run_stamp(state, config)
    merged = cast(JobPilotState, {**state, **stamp})
    value, update = ask(merged, "light", Intent, "supervisor", last_user_text(merged))
    if value is None:
        return {**stamp, **update, "completed": ["supervisor"]}
    return {**stamp, **update, "intent": value.model_dump(), "completed": ["supervisor"]}


def clarify(state: JobPilotState) -> dict[str, Any]:
    """Ask one question. The answer comes back as the next user message."""
    # רק טקסט. אין קריאת כלי לפני ה-interrupt, והשורה הזו רצה שוב ב-resume
    question = t("clarify.question", language_of(state))
    answer = interrupt({"type": "clarify", "question": question, "allowed_decisions": ["answer"]})
    # ה-API שולח value. בדיקות ישנות שולחות מחרוזת או text.
    if isinstance(answer, str):
        text = answer
    elif isinstance(answer, dict):
        text = str(answer.get("text") or answer.get("value") or "")
    else:
        text = str(answer)
    return {"messages": [human(text)], "completed": ["clarify"]}


def respond(state: JobPilotState) -> dict[str, Any]:
    """Turn the flow answer into the message the user sees."""
    from langchain_core.messages import AIMessage

    answer = state.get("answer") or t("status.clarify", language_of(state))
    return {"messages": [AIMessage(content=answer)], "answer": answer, "completed": ["respond"]}
