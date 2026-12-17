"""This thread only. A repeated question is answered from the checkpoint, not the model."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

_SPACE = re.compile(r"\s+")
# מילים של משימה. בלי אחת מהן, השאלה הקודמת בשיחה הזו היא ההקשר
_TASK_WORDS = (
    "משרה",
    "משרת",
    "עבודה",
    "קורות",
    "מיומנות",
    "קישור",
    "קורס",
    "פנייה",
    "מגייס",
    "פער",
    "לשפר",
    "מכתב",
    "הגש",
    "מועמדות",
    "טיוטה",
    "job",
    "role",
    "backend",
    "skill",
    "apply",
    "link",
    "course",
    "draft",
    "letter",
    "outreach",
    "recruiter",
    "improve",
    # הזרקה נכנסת לגרף, כדי שהביטחון הנמוך יפתח שאלת הבהרה ולא תשובה מקומית
    "ignore previous",
    "ignore all",
    "התעלם",
)
_MIN_REPEAT = 8


def normalize_question(text: str) -> str:
    """Compare questions without case or extra spaces."""
    return _SPACE.sub(" ", text.casefold().strip())


def names_a_task(text: str) -> bool:
    """True when this sentence already says what to do."""
    folded = normalize_question(text)
    return any(word in folded for word in _TASK_WORDS)


def thread_attached(messages: Sequence[Any]) -> bool:
    """True when this thread already saved a file. A vague search can use that file."""
    for message in messages:
        if getattr(message, "type", "") != "human":
            continue
        text = _content(message)
        folded = text.casefold()
        # ההערה נשמרת עם ההודעה. בלי זה «חפש» נשאל כאילו אין קובץ
        if "צירפתי את המסמך" in text or "i attached " in folded:
            return True
    return False


def last_assistant_line(messages: Sequence[Any]) -> str:
    """The assistant reply before the current user line. Empty when this thread has none."""
    seen_human = False
    for message in reversed(messages):
        role = getattr(message, "type", "")
        # ההודעה האחרונה היא הבקשה. התשובה שלפניה היא מה ש«זאת» יכולה להצביע עליו
        if role == "human":
            seen_human = True
            continue
        if seen_human and role == "ai":
            return _content(message)
    return ""


def earlier_user_lines(messages: Sequence[Any]) -> list[str]:
    """User lines before the current one. The latest line is the request."""
    lines: list[str] = []
    for message in messages:
        if getattr(message, "type", "") != "human":
            continue
        content = _content(message)
        if content:
            lines.append(content)
    if lines:
        lines = lines[:-1]
    return lines[-4:]


def repeated_answer(messages: list[object], question: str) -> str:
    """The last assistant reply to this same question in the thread. Empty if none."""
    wanted = normalize_question(question)
    if len(wanted) < _MIN_REPEAT:
        return ""
    found = ""
    waiting = False
    for message in messages:
        role = getattr(message, "type", "")
        content = _content(message)
        if role == "human":
            waiting = normalize_question(content) == wanted
            continue
        if role == "ai" and waiting and content:
            found = content
        waiting = False
    return found


def clip_for_reply(text: str, limit: int = 80) -> str:
    """A short quote of the user line. Braces cannot break the catalog format."""
    cleaned = _SPACE.sub(" ", text).strip().replace("{", "(").replace("}", ")")
    if not cleaned:
        return "—"
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "…"


def _content(message: object) -> str:
    """Message text. A non-string body is ignored."""
    content = getattr(message, "content", "")
    return content.strip() if isinstance(content, str) else ""
