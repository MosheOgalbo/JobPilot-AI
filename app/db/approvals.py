"""Stored approval decisions. A repeated approval id is ignored."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class Approval:
    """One human decision. ``used_at`` stays empty until the write runs."""

    approval_id: str
    thread_id: str
    tool_name: str
    args_hash: str
    decision: str
    expires_at: datetime


def insert_approval(conn: Connection, row: Approval) -> bool:
    """Insert the decision. Return False when this id was already stored."""
    # המזהה הוא המפתח. כתיבה שנייה עם אותו מזהה לא יוצרת אישור נוסף.
    result = conn.execute(
        text(
            """
            INSERT INTO approvals (approval_id, thread_id, tool_name, args_hash, decision, expires_at)
            VALUES (CAST(:approval_id AS uuid), :thread_id, :tool_name, :args_hash, :decision, :expires_at)
            ON CONFLICT (approval_id) DO NOTHING
            """
        ),
        {
            "approval_id": row.approval_id,
            "thread_id": row.thread_id,
            "tool_name": row.tool_name,
            "args_hash": row.args_hash,
            "decision": row.decision,
            "expires_at": row.expires_at,
        },
    )
    return result.rowcount == 1


def count_approvals(conn: Connection) -> int:
    """How many approval rows exist."""
    value = conn.execute(text("SELECT count(*) FROM approvals")).scalar_one()
    return int(value)
