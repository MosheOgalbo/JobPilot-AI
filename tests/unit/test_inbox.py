"""Inbox helpers. No model and no network."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.service import _stale_applications


def test_a_week_old_draft_needs_a_follow_up() -> None:
    """A recent interview is not stale. An old draft is."""
    old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    fresh = datetime.now(UTC).isoformat()
    rows = [
        {"job_id": "1", "company": "Northwind", "title": "Backend", "status": "draft_created", "updated_at": old},
        {"job_id": "2", "company": "Contoso", "title": "Data", "status": "interview", "updated_at": old},
        {"job_id": "3", "company": "Fabrikam", "title": "QA", "status": "draft_created", "updated_at": fresh},
    ]
    stale = _stale_applications(rows)
    assert [row["job_id"] for row in stale] == ["1"]
