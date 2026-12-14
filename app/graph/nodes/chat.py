"""Conversation with no tools. A job task never reaches this node."""

from __future__ import annotations

from typing import Any

from app.graph.nodes.common import ask, language_of
from app.graph.nodes.supervisor import supervisor_request
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.schemas.chat_reply import ChatReply


def chat_turn(state: JobPilotState) -> dict[str, Any]:
    """Answer from the capability catalog. A limit keeps the stop that was already written."""
    if state.get("limit_hit"):
        return {}
    lang = language_of(state)
    catalog = t("chat.capabilities", lang)
    # אותה בקשה שהמפקח ראה, כולל התור הקודם והקובץ כנתון
    user = f"capability_catalog:\n{catalog}\n\nrequest:\n{supervisor_request(state)}"
    value, update = ask(state, "chat", ChatReply, "chat", user)
    if update.get("limit_hit"):
        return {**update, "completed": ["chat"]}
    text = value.text.strip() if isinstance(value, ChatReply) else ""
    return {**update, "answer": text or catalog, "completed": ["chat"]}
