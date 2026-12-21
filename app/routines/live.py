"""Live readers for a scheduled run. Every database call is a read or an inbox insert."""

from __future__ import annotations

from sqlalchemy import text

from app.db.inbox import InboxProposal, insert_proposal, list_proposals
from app.db.schema import apply_schema
from app.db.session import connection
from app.db.tracker import list_applications
from app.routines.guard import read_only
from app.settings import Settings
from app.tools.greenhouse import list_all_openings


class LiveJobs:
    """Fixture or board openings. The live board is a read."""

    def __init__(self, settings: Settings) -> None:
        """Keep settings for the job source."""
        self._settings = settings

    def list_jobs(self) -> list[dict[str, object]]:
        """Current openings. Descriptions stay wrapped as data."""
        return read_only("greenhouse_list_jobs", lambda: [dict(item) for item in list_all_openings(self._settings)])


class LiveMemory:
    """Search-domain facts from Postgres."""

    def __init__(self, settings: Settings) -> None:
        """Keep the database URL. The schema is applied on the first read."""
        self._settings = settings
        self._ready = False

    def search_facts(self, profile_id: str) -> list[dict[str, object]]:
        """Facts in the search domain. Other domains stay out."""
        if not profile_id:
            return []
        self._ensure()
        with connection(self._settings.database_url) as conn:
            rows = (
                conn.execute(
                    text(
                        """
                        SELECT memory_key, content, domain
                        FROM user_memory
                        WHERE profile_id = :profile_id
                          AND domain = 'search'
                          AND (expires_at IS NULL OR expires_at > now())
                        ORDER BY updated_at DESC
                        """
                    ),
                    {"profile_id": profile_id},
                )
                .mappings()
                .all()
            )
        return [
            {
                "memory_key": str(row["memory_key"]),
                "content": str(row["content"]),
                "domain": str(row["domain"] or "search"),
            }
            for row in rows
        ]

    def _ensure(self) -> None:
        """Create missing tables once per process."""
        if self._ready:
            return
        with connection(self._settings.database_url) as conn:
            apply_schema(conn)
        self._ready = True


class LiveApplications:
    """Tracker list. Status changes stay on the approved write path."""

    def __init__(self, settings: Settings) -> None:
        """Keep settings for the database URL."""
        self._settings = settings

    def list_applications(self) -> list[dict[str, object]]:
        """Current tracker rows."""
        with connection(self._settings.database_url) as conn:
            apply_schema(conn)
            return list_applications(conn)


class PostgresInbox:
    """Persist proposals. A repeated key inserts nothing."""

    def __init__(self, settings: Settings) -> None:
        """Keep settings for the database URL."""
        self._settings = settings

    def insert(self, row: InboxProposal) -> bool:
        """Store one card. This is not a tracker or Gmail write."""
        with connection(self._settings.database_url) as conn:
            apply_schema(conn)
            return insert_proposal(conn, row)

    def list_for(self, profile_id: str) -> list[dict[str, object]]:
        """Cards waiting for this profile."""
        with connection(self._settings.database_url) as conn:
            apply_schema(conn)
            return list_proposals(conn, profile_id)
