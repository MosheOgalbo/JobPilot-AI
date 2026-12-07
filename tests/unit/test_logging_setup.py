"""Redaction and structured log lines. No secrets leave the formatter."""

from __future__ import annotations

import json
import logging
from io import StringIO
from pathlib import Path

from app.logging_setup import configure_logging, redact_text

_ROOT = Path(__file__).resolve().parents[2]


def test_redacts_api_key_and_approval_id() -> None:
    """A key and an approval id are removed. The surrounding words stay."""
    raw = "call sk-supersecretvalue123 approval_id=abc123def456"
    redacted = redact_text(raw)
    assert "sk-supersecretvalue123" not in redacted
    assert "abc123def456" not in redacted
    assert "approval_id=" in redacted
    assert "[redacted]" in redacted


def test_json_line_keeps_correlation_fields_and_hides_the_key() -> None:
    """JSON logs carry run_id and friends, and the message is already redacted."""
    stream = StringIO()
    configure_logging("INFO", "json")
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)
    logging.getLogger("jobpilot.test").info(
        "hello sk-supersecretvalue123",
        extra={"run_id": "r1", "thread_id": "t1", "node": "supervisor", "tool": "evidence_search", "latency_ms": 3},
    )
    payload = json.loads(stream.getvalue().strip())
    assert payload["run_id"] == "r1"
    assert payload["thread_id"] == "t1"
    assert payload["node"] == "supervisor"
    assert payload["tool"] == "evidence_search"
    assert payload["latency_ms"] == 3
    assert "sk-supersecretvalue123" not in stream.getvalue()


def test_app_package_does_not_call_print() -> None:
    """User-facing output stays in scripts. The app package only logs."""
    for path in (_ROOT / "app").rglob("*.py"):
        assert "print(" not in path.read_text(encoding="utf-8"), path.name
