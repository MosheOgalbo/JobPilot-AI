"""Structured logging with a redaction filter.

Call :func:`configure_logging` once at startup. Nothing in this module prints.
Keys, bearer tokens, and ``approval_id`` values are replaced before a record
is formatted.
"""

from __future__ import annotations

import json
import logging
import re
import time

# תבניות של סודות נפוצים. הקבוצה הראשונה, אם יש, נשמרת (השם) והערך מוסתר.
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"lsv2_[A-Za-z0-9_\-]+"),
    re.compile(r"(?i)(bearer\s+)\S+"),
    re.compile(r"(?i)(approval_id\s*[:=]\s*)\S+"),
    re.compile(r"(?i)((?:api[_-]?key|secret|password|token)\s*[:=]\s*)\S+"),
)
_EXTRA_FIELDS = ("run_id", "thread_id", "node", "tool", "latency_ms")


def redact_text(text: str) -> str:
    """Replace secret-shaped substrings. The rest of the line stays readable."""
    redacted = text
    for pattern in _SECRET_PATTERNS:
        # שומרים את שם השדה ומחליפים רק את הערך
        redacted = pattern.sub(_keep_label, redacted)
    return redacted


def _keep_label(match: re.Match[str]) -> str:
    """Keep a field label and drop the secret that followed it."""
    if match.lastindex:
        return f"{match.group(1)}[redacted]"
    return "[redacted]"


class RedactionFilter(logging.Filter):
    """Rewrite a log record so formatters never see a secret."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Always keep the record, after the message has been redacted."""
        # getMessage מרכיב את הארגומנטים; אחר כך מוחקים אותם כדי לא להרכיב שוב
        record.msg = redact_text(record.getMessage())
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line, including the correlation fields when set."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize the record. ``message`` is already redacted."""
        payload: dict[str, object] = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in _EXTRA_FIELDS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str, log_format: str) -> None:
    """Attach one redacting handler to the root logger. Safe to call again."""
    root = logging.getLogger()
    # מנקים handlers קודמים כדי שבדיקות לא יצטברו
    root.handlers.clear()
    root.setLevel(level)
    handler = logging.StreamHandler()
    handler.addFilter(RedactionFilter())
    if log_format == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root.addHandler(handler)
