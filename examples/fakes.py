"""Test doubles shared by the examples: scripted and failing chat models. NOT AI.

Sources:
- Course: project/support_app_solution/tests/scripted_model.py, guide/fake.py (Naya College, modules 7-8)
- Official: https://docs.langchain.com/oss/python/langchain/test/unit-testing (GenericFakeChatModel + bind_tools)
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import count
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

# מונה גלובלי כדי שכל מזהה tool_call יהיה ייחודי
_ids = count(1)


class ScriptedChatModel(GenericFakeChatModel):
    """Replays fixed replies in order and counts calls (a test double, not AI)."""

    # כמה פעמים המודל נקרא בפועל
    calls: int = 0

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChatModel:
        """create_agent calls bind_tools; the script already holds the tool calls, so return self."""
        # GenericFakeChatModel לא תומך ב-bind_tools, לכן מחזירים את עצמנו (כמו בתיעוד הרשמי)
        return self

    def _generate(self, *args: Any, **kwargs: Any) -> Any:
        """Count the call, then return the next scripted reply."""
        # סופרים כל קריאה כדי שבדיקות יוכלו לוודא כמה פעמים נקרא המודל
        self.calls += 1
        try:
            # מחזירים את התשובה הבאה מהתסריט
            return super()._generate(*args, **kwargs)
        except StopIteration:
            # התסריט נגמר: הודעה ברורה במקום traceback ארוך
            raise AssertionError(f"scripted model ran out of replies after {self.calls - 1} calls") from None


def scripted(*replies: str | AIMessage) -> ScriptedChatModel:
    """Build a ScriptedChatModel from strings or AIMessages."""
    # ממירים מחרוזות להודעות AI כדי שהתסריט יהיה אחיד
    msgs: Iterator[AIMessage] = iter([r if isinstance(r, AIMessage) else AIMessage(content=r) for r in replies])
    # מחזירים מודל מזויף חדש (iterator חדש לכל בדיקה)
    return ScriptedChatModel(messages=msgs)


def tool_call_message(name: str, **args: Any) -> AIMessage:
    """An AIMessage that asks to call one tool."""
    # הודעת AI ריקה מטקסט שמבקשת להריץ כלי אחד עם ארגומנטים
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"{name}-{next(_ids)}"}])


class FakeProviderError(Exception):
    """Imitates an SDK error that carries an HTTP status code (429, 500, 401...)."""

    def __init__(self, status_code: int, message: str = "fake provider error") -> None:
        # שומרים את קוד הסטטוס כמו ש-SDK אמיתי עושה
        super().__init__(f"{status_code}: {message}")
        # הקוד שמנגנון ה-retry בודק
        self.status_code = status_code


class FailingChatModel(ScriptedChatModel):
    """Raises `error` for the first `fail_times` calls, then replays its script (simulates an outage)."""

    # כמה פעמים להיכשל לפני שמצליחים (מספר גדול = תמיד נכשל)
    fail_times: int = 10**6
    # איזה קוד סטטוס לזרוק
    status_code: int = 503

    def _generate(self, *args: Any, **kwargs: Any) -> Any:
        """Fail while the budget lasts, then answer from the script."""
        # סופרים גם ניסיונות שנכשלו
        self.calls += 1
        if self.calls <= self.fail_times:
            # מדמים timeout בקוד 408, אחרת שגיאת ספק עם קוד סטטוס
            if self.status_code == 408:
                raise TimeoutError("fake timeout")
            raise FakeProviderError(self.status_code)
        # אחרי מכסת הכישלונות: עונים מהתסריט
        return GenericFakeChatModel._generate(self, *args, **kwargs)
