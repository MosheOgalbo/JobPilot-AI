"""Hard limits for a routine. A write or a send is refused before it can run."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from app.mcp.registry import WRITE_TOOLS

# שמות שאסור לשגרה לקרוא, גם אם מישהו יוסיף אותם בטעות
FORBIDDEN_TOOLS: frozenset[str] = WRITE_TOOLS | frozenset({"send", "gmail_send", "send_email"})

T = TypeVar("T")


class RoutineWriteBlocked(RuntimeError):
    """Raised when a routine tries to call a write or send tool."""


def refuse_write(tool_name: str) -> None:
    """Stop the routine. Inbox cards are the only output."""
    # סיווג WRITE או שם עם send נחסמים כאן, לפני כל פעולה
    if tool_name in FORBIDDEN_TOOLS or "send" in tool_name:
        raise RoutineWriteBlocked(f"routine refused {tool_name}")


def read_only(tool_name: str, action: Callable[[], T]) -> T:
    """Run a read. A write name never reaches ``action``."""
    refuse_write(tool_name)
    return action()
