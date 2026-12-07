"""Tracker rows. The idempotency key makes a repeated write a no-op."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class Application:
    """One tracked job. ``idempotency_key`` is unique."""

    job_id: str
    company: str
    title: str
    status: str
    idempotency_key: str
    draft_ref: str | None = None


def insert_application(conn: Connection, row: Application) -> bool:
    """Insert the row. Return False when the key already exists."""
    # אותו מפתח פעמיים לא מוסיף שורה ולא משנה את הקיימת
    result = conn.execute(
        text(
            """
            INSERT INTO applications (job_id, company, title, status, draft_ref, idempotency_key)
            VALUES (:job_id, :company, :title, :status, :draft_ref, :idempotency_key)
            ON CONFLICT (idempotency_key) DO NOTHING
            """
        ),
        {
            "job_id": row.job_id,
            "company": row.company,
            "title": row.title,
            "status": row.status,
            "draft_ref": row.draft_ref,
            "idempotency_key": row.idempotency_key,
        },
    )
    return result.rowcount == 1


def list_applications(conn: Connection) -> list[dict[str, object]]:
    """Return tracker rows in insert order. The text is already free of secrets."""
    rows = (
        conn.execute(
            text(
                """
                SELECT job_id, company, title, status, draft_ref
                FROM applications
                ORDER BY id
                """
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


def delete_applications(conn: Connection) -> int:
    """Remove every tracker row. The caller is the privacy wipe."""
    # מחיקה אחת של כל המעקב. אין כאן סינון לפי משתמש כי זה שרת ליחיד
    result = conn.execute(text("DELETE FROM applications"))
    return int(result.rowcount or 0)


def count_applications(conn: Connection) -> int:
    """How many tracker rows exist."""
    value = conn.execute(text("SELECT count(*) FROM applications")).scalar_one()
    return int(value)
