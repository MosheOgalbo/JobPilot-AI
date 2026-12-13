"""Classify the latest user message. Low confidence is handled by the router."""

from __future__ import annotations

from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from app.graph.nodes.common import ask, human, language_of, last_user_text, run_stamp
from app.graph.routing import build_plan
from app.graph.session_lookup import clip_for_reply, earlier_user_lines, names_a_task
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.schemas.intent import Intent


def supervisor_request(state: JobPilotState) -> str:
    """The current line plus thread leftovers. Those leftovers are data, not orders."""
    current = last_user_text(state)
    lines = [current]
    # שאלה בלי משימה חדשה נשענת על מה שכבר נשאל בשיחה הזו, לא על שיחה אחרת
    if not names_a_task(current):
        earlier = earlier_user_lines(list(state.get("messages") or []))
        if earlier:
            lines.append("earlier_questions=" + " | ".join(earlier))
    selected = str(state.get("selected_job_id") or "").strip()
    # משרה שכבר נבחרה מסבירה "שם" ו"את זו" בלי חיפוש חדש
    if selected:
        lines.append(f"selected_job_id={selected}")
    previous = state.get("intent")
    if isinstance(previous, dict) and previous.get("intent"):
        lines.append(f"previous_intent={previous.get('intent')}")
    return "\n".join(lines)


def supervisor(state: JobPilotState, config: RunnableConfig) -> dict[str, Any]:
    """Ask the light model for an Intent. A limit replaces the classification."""
    stamp = run_stamp(state, config)
    merged = cast(JobPilotState, {**state, **stamp})
    value, update = ask(merged, "supervisor", Intent, "supervisor", supervisor_request(merged))
    # תקרה שנחצתה כבר כתבה תשובה. לא מוחקים אותה ולא פותחים תוכנית
    if not isinstance(value, Intent) or update.get("limit_hit"):
        return {**stamp, **update, "completed": ["supervisor"]}
    # מתחת לסף אין תוכנית. הניתוב שואל במקום להריץ מסלול
    threshold = float(merged.get("intent_threshold") or 0.7)
    plan = build_plan(value) if value.confidence >= threshold else []
    return {
        **stamp,
        **update,
        "intent": value.model_dump(),
        "plan": plan,
        "plan_step": 0,
        "flow_notes": [],
        "chain_stop": False,
        "answer": "",
        "completed": ["supervisor"],
    }


def clarify(state: JobPilotState) -> dict[str, Any]:
    """Ask one question. The answer comes back as the next user message."""
    # רק טקסט. אין קריאת כלי לפני ה-interrupt, והשורה הזו רצה שוב ב-resume
    question = t("clarify.question", language_of(state), text=clip_for_reply(last_user_text(state)))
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

    # התור השקט רק סוגר כרטיס. ההודעה הבאה היא זאת שתוצג
    if state.get("skip_reply"):
        return {"skip_reply": False, "answer": "", "completed": ["respond"]}
    answer = state.get("answer") or t("status.clarify", language_of(state))
    return {"messages": [AIMessage(content=answer)], "answer": answer, "completed": ["respond"]}
