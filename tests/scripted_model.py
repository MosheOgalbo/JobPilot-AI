"""Chat-model doubles for tests. Not AI.

Pattern from ``examples/fakes.py``. The app does not import that module.
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import count
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

# מונה כדי שכל מזהה tool_call יהיה ייחודי בתוך הריצה
_ids = count(1)


class FakeProviderError(Exception):
    """An SDK-shaped error with an HTTP status. Not a real provider."""

    def __init__(
        self,
        status_code: int,
        message: str = "fake provider error",
        code: str | None = None,
    ) -> None:
        """Store the status and an optional provider code such as ``insufficient_quota``."""
        super().__init__(f"{status_code}: {message}")
        self.status_code = status_code
        self.code = code


class ScriptedChatModel(GenericFakeChatModel):
    """Replay fixed replies and count calls. A test double, not AI."""

    calls: int = 0

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChatModel:
        """``create_agent`` calls this. The script already holds the reply."""
        # ל-GenericFakeChatModel אין bind_tools, לכן מחזירים את עצמנו
        return self

    def _generate(self, *args: Any, **kwargs: Any) -> Any:
        """Count the call, then take the next scripted reply."""
        self.calls += 1
        try:
            return super()._generate(*args, **kwargs)
        except StopIteration:
            raise AssertionError(f"scripted model ran out of replies after {self.calls - 1} calls") from None


class FailingChatModel(ScriptedChatModel):
    """Raise for the first ``fail_times`` calls, then replay the script."""

    fail_times: int = 10**6
    status_code: int = 503
    error_code: str | None = None
    error_message: str = "fake provider error"

    def _generate(self, *args: Any, **kwargs: Any) -> Any:
        """Fail while the budget lasts. Status 408 becomes ``TimeoutError``."""
        # סופרים גם ניסיונות שנכשלו
        self.calls += 1
        if self.calls <= self.fail_times:
            if self.status_code == 408:
                raise TimeoutError("fake timeout")
            raise FakeProviderError(self.status_code, message=self.error_message, code=self.error_code)
        return GenericFakeChatModel._generate(self, *args, **kwargs)


def scripted(*replies: str | AIMessage) -> ScriptedChatModel:
    """Build a fresh scripted model. One iterator per call."""
    messages: Iterator[AIMessage] = iter(
        reply if isinstance(reply, AIMessage) else AIMessage(content=reply) for reply in replies
    )
    return ScriptedChatModel(messages=messages)


def tool_call_message(name: str, **args: Any) -> AIMessage:
    """An AIMessage that returns one structured tool call."""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": f"{name}-{next(_ids)}", "type": "tool_call"}],
    )
