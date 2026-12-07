"""Postgres repositories. Needs the pilot container from ``docker compose up``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.approvals import Approval, count_approvals, insert_approval
from app.db.audit import AuditEvent, append_audit, count_audit
from app.db.job_postings import count_job_postings
from app.db.schema import apply_schema
from app.db.session import connection
from app.db.tracker import Application, count_applications, insert_application
from scripts.seed import main as seed_main

pytestmark = pytest.mark.integration

_DUP_KEY = "test-idempotency-block"
_AUDIT_RUN = "test-audit-run"


@pytest.fixture(scope="module")
def postgres_ready() -> None:
    """Skip the module when the pilot database is not accepting connections."""
    try:
        with connection() as conn:
            apply_schema(conn)
    except OperationalError as exc:
        pytest.skip(f"postgres is not reachable: {type(exc).__name__}")


def test_idempotency_key_blocks_a_duplicate(postgres_ready: None) -> None:
    """The same tracker key inserts once. The row count for that key stays 1."""
    row = Application(
        job_id="fixture-northwind",
        company="Northwind Labs",
        title="Backend engineer",
        status="draft_created",
        idempotency_key=_DUP_KEY,
    )
    with connection() as conn:
        insert_application(conn, row)
        again = insert_application(conn, row)
        found = conn.execute(
            text("SELECT count(*) FROM applications WHERE idempotency_key = :key"),
            {"key": _DUP_KEY},
        ).scalar_one()
    assert again is False
    assert int(found) == 1


def test_seed_twice_keeps_the_same_counts(postgres_ready: None) -> None:
    """A second seed inserts nothing and the totals stay put."""
    assert seed_main() == 0
    with connection() as conn:
        applications_first = count_applications(conn)
        jobs_first = count_job_postings(conn)
    assert seed_main() == 0
    with connection() as conn:
        applications_second = count_applications(conn)
        jobs_second = count_job_postings(conn)
    assert applications_second == applications_first
    assert jobs_second == jobs_first
    assert applications_second >= 3
    assert jobs_second >= 5


def test_approval_id_is_stored_once_and_audit_appends(postgres_ready: None) -> None:
    """An approval id is unique. An audit event is added, not overwritten."""
    approval = Approval(
        approval_id="00000000-0000-4000-8000-0000000000a3",
        thread_id="thread-seed",
        tool_name="gmail_create_draft",
        args_hash="abc123",
        decision="approve",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    with connection() as conn:
        insert_approval(conn, approval)
        second = insert_approval(conn, approval)
        approvals = count_approvals(conn)
        before = count_audit(conn, run_id=_AUDIT_RUN)
        append_audit(
            conn,
            AuditEvent(
                tool_name="gmail_create_draft",
                outcome="refused",
                detail={"reason": "test"},
                run_id=_AUDIT_RUN,
            ),
        )
        after = count_audit(conn, run_id=_AUDIT_RUN)
    assert second is False
    assert approvals >= 1
    assert after == before + 1


def test_memory_replaces_the_same_key_and_redacts_email(postgres_ready: None) -> None:
    """A repeated fact updates one row. An email in the session note is removed."""
    from app.db.memory import MemoryFact, fold_summary, list_facts, load_session, upsert_fact, upsert_session

    profile = "memory-test-user"
    thread = "memory-test-thread"
    summary = fold_summary("", "write me at person@example.com", "draft is ready")
    with connection() as conn:
        upsert_session(conn, thread, profile, summary)
        upsert_fact(conn, MemoryFact(profile, "language", "preference", "he", thread))
        upsert_fact(conn, MemoryFact(profile, "language", "preference", "en", thread))
        stored = load_session(conn, thread)
        lines = list_facts(conn, profile)
    assert "person@" not in stored
    assert "[email]" in stored
    assert lines == ["preference language=en"]
