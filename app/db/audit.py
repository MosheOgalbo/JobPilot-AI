"""Append-only audit log. Rows are inserted, never updated here."""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class AuditEvent:
    """One executed or refused write. ``detail`` is already redacted."""

    tool_name: str
    outcome: str
    detail: dict[str, object]
    run_id: str | None = None
    thread_id: str | None = None
    approval_id: str | None = None


def append_audit(conn: Connection, event: AuditEvent) -> None:
    """Add one audit row. There is no update path."""
    # detail נשמר כ-JSON. הקורא אחראי שהוא בלי כתובת מייל ובלי מפתח.
    conn.execute(
        text(
            """
            INSERT INTO audit_log (run_id, thread_id, tool_name, approval_id, outcome, detail)
            VALUES (
                :run_id, :thread_id, :tool_name, CAST(:approval_id AS uuid), :outcome, CAST(:detail AS jsonb)
            )
            """
        ),
        {
            "run_id": event.run_id,
            "thread_id": event.thread_id,
            "tool_name": event.tool_name,
            "approval_id": event.approval_id,
            "outcome": event.outcome,
            "detail": json.dumps(event.detail, ensure_ascii=False),
        },
    )


def list_audit(conn: Connection, *, limit: int = 50) -> list[dict[str, object]]:
    """Recent rows for the audit screen. ``detail`` stays in the database."""
    # לא מחזירים את detail: הוא כבר מצונזר, אבל המסך צריך רק מה קרה
    capped = max(1, min(limit, 100))
    rows = (
        conn.execute(
            text(
                """
                SELECT tool_name, outcome, thread_id, ts
                FROM audit_log
                ORDER BY id DESC
                LIMIT :limit
                """
            ),
            {"limit": capped},
        )
        .mappings()
        .all()
    )
    listed: list[dict[str, object]] = []
    for row in rows:
        stamp = row["ts"]
        listed.append(
            {
                "tool_name": row["tool_name"],
                "outcome": row["outcome"],
                "thread_id": row["thread_id"],
                "ts": stamp.isoformat() if hasattr(stamp, "isoformat") else str(stamp),
            }
        )
    return listed


def count_audit(conn: Connection, *, run_id: str | None = None) -> int:
    """Count audit rows, optionally for one run."""
    if run_id is None:
        value = conn.execute(text("SELECT count(*) FROM audit_log")).scalar_one()
    else:
        value = conn.execute(
            text("SELECT count(*) FROM audit_log WHERE run_id = :run_id"),
            {"run_id": run_id},
        ).scalar_one()
    return int(value)
