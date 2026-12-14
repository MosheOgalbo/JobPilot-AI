"""Conversation with no tools. A job task never reaches this node."""

from __future__ import annotations

from typing import Any

from app.graph.nodes.common import ask, classified_text, language_of
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.schemas.chat_reply import ChatReply


def chat_turn(state: JobPilotState) -> dict[str, Any]:
    """Answer from the capability catalog. A limit keeps the stop that was already written."""
    if state.get("limit_hit"):
        return {}
    lang = language_of(state)
    catalog = t("chat.capabilities", lang)
    # הקטלוג הוא נתון. הבקשה הנוכחית נשארת השורה שהמודל מסווג לפיה
    user = f"capability_catalog:\n{catalog}\n\nrequest:\n{classified_text(state)}"
    value, update = ask(state, "chat", ChatReply, "chat", user)
    if update.get("limit_hit"):
        return {**update, "completed": ["chat"]}
    text = value.text.strip() if isinstance(value, ChatReply) else ""
    return {**update, "answer": text or catalog, "completed": ["chat"]}
