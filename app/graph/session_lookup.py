"""This thread only. A repeated question is answered from the checkpoint, not the model."""

from __future__ import annotations

import re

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


def earlier_user_lines(messages: list[object]) -> list[str]:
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
