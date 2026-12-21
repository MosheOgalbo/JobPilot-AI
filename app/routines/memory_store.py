"""In-memory inbox for tests and for a process that cannot reach Postgres."""

from __future__ import annotations

from app.db.inbox import InboxProposal


class MemoryInbox:
    """Dedup by profile and key. A second insert returns False."""

    def __init__(self) -> None:
        """Start empty."""
        self.rows: list[InboxProposal] = []

    def insert(self, row: InboxProposal) -> bool:
        """Keep the first card for this key."""
        # המפתח כבר קיים: לא מוסיפים עותק ולא דורסים את הסיכום
        if any(item.profile_id == row.profile_id and item.proposal_key == row.proposal_key for item in self.rows):
            return False
        self.rows.append(row)
        return True

    def list_for(self, profile_id: str) -> list[dict[str, object]]:
        """Cards for this profile, newest first."""
        found = [item for item in reversed(self.rows) if item.profile_id == profile_id]
        return [
            {
                "proposal_key": item.proposal_key,
                "kind": item.kind,
                "job_id": item.job_id,
                "company": item.company,
                "title": item.title,
                "summary": item.summary,
                "draft_trigger": item.draft_trigger,
                "payload": dict(item.payload),
            }
            for item in found
        ]
