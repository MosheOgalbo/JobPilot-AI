"""Planned failures for tests. The API never turns a fault on by itself."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Literal

FaultKind = Literal["timeout", "unavailable", "timeout_after_write"]

_planned: dict[str, list[FaultKind]] = {}
_lock = Lock()


class ToolUnavailableError(Exception):
    """The dependency refused the call. Retrying it will not help."""


@contextmanager
def inject(tool_name: str, kind: FaultKind, times: int = 1) -> Iterator[None]:
    """Fail the next ``times`` calls of ``tool_name``. ``times`` large means always."""
    # התקלה חיה רק בתוך הבלוק, ואז נמחקת גם אם הבדיקה נכשלה
    with _lock:
        _planned[tool_name] = [kind] * times
    try:
        yield
    finally:
        with _lock:
            _planned.pop(tool_name, None)


def next_fault(tool_name: str) -> FaultKind | None:
    """Return the fault planned for this call, if a test armed one."""
    with _lock:
        planned = _planned.get(tool_name)
        return planned.pop(0) if planned else None


def raise_if_planned(tool_name: str) -> None:
    """Fail a read before it does any work, when a fault is waiting."""
    fault = next_fault(tool_name)
    if fault == "timeout":
        raise TimeoutError(f"{tool_name} did not answer in time")
    if fault == "unavailable":
        raise ToolUnavailableError(f"{tool_name} refused the call")
    if fault == "timeout_after_write":
        # לקריאה אין כתיבה. מתייחסים לזה כאל timeout רגיל.
        raise TimeoutError(f"{tool_name} did not answer in time")
