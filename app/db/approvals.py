"""Stored approval decisions. A repeated approval id is ignored."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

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


def consume_approval(conn: Connection, approval_id: str, tool_name: str, args_hash: str) -> str | None:
    """Mark one unused approval as used. Return a reason when the write must stop."""
    # נועלים את השורה כדי ששתי קריאות לא יצרכו את אותו אישור
    row = (
        conn.execute(
            text(
                """
                SELECT tool_name, args_hash, decision, expires_at, used_at
                FROM approvals
                WHERE approval_id = CAST(:approval_id AS uuid)
                FOR UPDATE
                """
            ),
            {"approval_id": approval_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        return "approval not found"
    if row["used_at"] is not None:
        return "approval already used"
    if row["decision"] not in ("approve", "edit"):
        return "approval decision is not approve or edit"
    expires_at = row["expires_at"]
    if isinstance(expires_at, datetime) and expires_at <= datetime.now(UTC):
        return "approval expired"
    if row["tool_name"] != tool_name or row["args_hash"] != args_hash:
        return "arguments do not match the approval"
    updated = conn.execute(
        text(
            """
            UPDATE approvals
            SET used_at = now()
            WHERE approval_id = CAST(:approval_id AS uuid)
              AND used_at IS NULL
            RETURNING approval_id
            """
        ),
        {"approval_id": approval_id},
    ).first()
    if updated is None:
        return "approval already used"
    return None


def count_approvals(conn: Connection) -> int:
    """How many approval rows exist."""
    value = conn.execute(text("SELECT count(*) FROM approvals")).scalar_one()
    return int(value)
