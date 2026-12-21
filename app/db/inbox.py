"""Inbox proposals written by a routine. A repeated key is a no-op."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class InboxProposal:
    """One card waiting for the user. The routine never acts on it."""

    profile_id: str
    proposal_key: str
    kind: str
    job_id: str
    company: str
    title: str
    summary: str
    draft_trigger: bool = False
    payload: dict[str, object] = field(default_factory=dict)


def insert_proposal(conn: Connection, row: InboxProposal) -> bool:
    """Insert the card. Return False when this profile already has the key."""
    # אותו מפתח פעמיים לא מוסיף כרטיס ולא משנה את הקיים
    result = conn.execute(
        text(
            """
            INSERT INTO inbox_proposals (
                profile_id, proposal_key, kind, job_id, company, title, summary, draft_trigger, payload
            )
            VALUES (
                :profile_id, :proposal_key, :kind, :job_id, :company, :title, :summary, :draft_trigger,
                CAST(:payload AS JSONB)
            )
            ON CONFLICT (profile_id, proposal_key) DO NOTHING
            """
        ),
        {
            "profile_id": row.profile_id,
            "proposal_key": row.proposal_key,
            "kind": row.kind,
            "job_id": row.job_id,
            "company": row.company,
            "title": row.title,
            "summary": row.summary,
            "draft_trigger": row.draft_trigger,
            "payload": _payload_text(row.payload),
        },
    )
    return int(result.rowcount or 0) == 1


def list_proposals(conn: Connection, profile_id: str) -> list[dict[str, object]]:
    """Cards for this profile, newest first. Another profile's rows stay out."""
    if not profile_id:
        return []
    rows = (
        conn.execute(
            text(
                """
                SELECT proposal_key, kind, job_id, company, title, summary, draft_trigger, payload, created_at
                FROM inbox_proposals
                WHERE profile_id = :profile_id
                ORDER BY id DESC
                """
            ),
            {"profile_id": profile_id},
        )
        .mappings()
        .all()
    )
    listed: list[dict[str, object]] = []
    for row in rows:
        payload = dict(row)
        stamp = payload.get("created_at")
        if stamp is not None and hasattr(stamp, "isoformat"):
            payload["created_at"] = stamp.isoformat()
        listed.append(payload)
    return listed


def delete_proposals(conn: Connection) -> int:
    """Remove every proposal. The caller is the privacy wipe."""
    # מחיקה אחת של כל הכרטיסים. השרת הוא ליחיד
    result = conn.execute(text("DELETE FROM inbox_proposals"))
    return int(result.rowcount or 0)


def _payload_text(payload: dict[str, object]) -> str:
    """JSON text for the insert. The column stores structured extras, not secrets."""
    # הפיענוח נשאר מקומי. אין כאן מייל, מפתח, או גוף הודעה
    return json.dumps(payload, ensure_ascii=False)
