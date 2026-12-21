"""Tracker status updates. The SQL helpers are checked with a fake connection."""

from __future__ import annotations

from typing import Any

from app.db.tracker import ALLOWED_STATUSES, update_application_status


class _Result:
    """A SQLAlchemy-shaped result with one mapping row."""

    def __init__(self, row: dict[str, object] | None) -> None:
        self._row = row

    def mappings(self) -> _Result:
        return self

    def first(self) -> dict[str, object] | None:
        return self._row


class _Conn:
    """Records the last statement. The test decides which row comes back."""

    def __init__(self, row: dict[str, object] | None) -> None:
        self.row = row
        self.params: dict[str, Any] = {}

    def execute(self, _statement: object, params: dict[str, Any]) -> _Result:
        self.params = params
        return _Result(self.row)


def test_status_update_writes_the_new_value() -> None:
    """An existing opening can move to interview. Creation is a different path."""
    conn = _Conn({"job_id": "1001", "status": "interview", "company": "Northwind", "title": "Backend"})
    updated = update_application_status(conn, "1001", "interview")  # type: ignore[arg-type]
    assert updated is not None
    assert updated["status"] == "interview"
    assert conn.params == {"job_id": "1001", "status": "interview"}
    assert "interview" in ALLOWED_STATUSES


def test_unknown_status_is_rejected() -> None:
    """A status outside the schema check never reaches the database."""
    conn = _Conn(None)
    try:
        update_application_status(conn, "1001", "sent")  # type: ignore[arg-type]
    except ValueError:
        assert conn.params == {}
        return
    raise AssertionError("expected ValueError")
