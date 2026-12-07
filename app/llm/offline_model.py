"""Deterministic chat model for tests and demos. Not AI.

``offline:demo`` never opens a socket and never reads an API key. The reply
echoes the last user text so a test can see that its input arrived.
"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class OfflineDemoModel(BaseChatModel):
    """Stand-in labelled not AI. Same input, same reply."""

    # השם שטלמטריה משווה אליו כדי לדעת אם עברנו למודל חלופי
    name: str = "offline:demo"

    @property
    def _llm_type(self) -> str:
        """Short type name for logs. It is not a provider id."""
        return "offline-demo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> OfflineDemoModel:
        """Agents call this. The stand-in never executes tools, so return self."""
        # אין כלים אמיתיים במצב הלא-מקוון
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Reply with the last user text, marked as not AI."""
        # מוצאים את הטקסט האחרון של המשתמש, אם יש
        text = _last_user_text(messages)
        # התווית חובה: מי שקורא את התשובה יודע שזה לא מודל
        reply = f"[offline:demo - not AI] {text}".rstrip()
        message = AIMessage(content=reply)
        return ChatResult(generations=[ChatGeneration(message=message)])


def _last_user_text(messages: list[BaseMessage]) -> str:
    """Return the last human message as plain text."""
    # הולכים מהסוף כי ההודעה האחרונה היא הבקשה הנוכחית
    for message in reversed(messages):
        if getattr(message, "type", "") != "human":
            continue
        content = message.content
        if isinstance(content, str):
            return content
        return str(content)
    return ""
