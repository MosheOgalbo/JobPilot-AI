"""Per-user cost. Each profile keeps its own total, and a thread is counted once."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Connection, text

from app.db.schema import apply_schema
from app.db.session import connection

logger = logging.getLogger("jobpilot.usage")

# מזהה מהדפדפן: אותיות, ספרות, מקף. בלי רווחים ובלי טקסט חופשי
_PROFILE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")


@dataclass(frozen=True)
class UserTotals:
    """What this user has spent so far. Zero means no finished run yet."""

    profile_id: str
    cost_usd: float = 0.0
    model_calls: int = 0
    run_count: int = 0


def resolve_profile_id(raw: str | None, fallback: str) -> str:
    """Use the caller's id when it is a safe token. Otherwise the configured user."""
    candidate = (raw or "").strip()
    if _PROFILE_ID.fullmatch(candidate):
        return candidate
    return fallback


def apply_turn(
    current: UserTotals,
    thread_cost: float,
    thread_calls: int,
    seen_cost: float,
    seen_calls: int,
) -> tuple[UserTotals, float, int]:
    """Add only the part of this thread that was not billed yet."""
    # ירידה לא מחזירה כסף. הסימן הגבוה נשאר, כדי שאותו תור לא יחויב שוב
    extra_cost = max(0.0, float(thread_cost) - float(seen_cost))
    extra_calls = max(0, int(thread_calls) - int(seen_calls))
    updated = UserTotals(
        profile_id=current.profile_id,
        cost_usd=round(current.cost_usd + extra_cost, 6),
        model_calls=current.model_calls + extra_calls,
        run_count=current.run_count + 1,
    )
    return updated, round(max(float(thread_cost), float(seen_cost)), 6), max(int(thread_calls), int(seen_calls))


def read_totals(conn: Connection, profile_id: str) -> UserTotals:
    """The stored total, or zeros when this user has no row yet."""
    row = (
        conn.execute(
            text(
                """
                SELECT cost_usd, model_calls, run_count
                FROM user_usage
                WHERE profile_id = :profile_id
                """
            ),
            {"profile_id": profile_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        return UserTotals(profile_id)
    return UserTotals(
        profile_id=profile_id,
        cost_usd=float(row["cost_usd"]),
        model_calls=int(row["model_calls"]),
        run_count=int(row["run_count"]),
    )


def read_seen(conn: Connection, thread_id: str) -> tuple[float, int]:
    """Cost and calls already billed for this thread."""
    row = (
        conn.execute(
            text("SELECT cost_usd, model_calls FROM thread_usage WHERE thread_id = :thread_id"),
            {"thread_id": thread_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        return 0.0, 0
    return float(row["cost_usd"]), int(row["model_calls"])


def write_turn(conn: Connection, totals: UserTotals, thread_id: str, seen_cost: float, seen_calls: int) -> None:
    """Replace the user total and the thread mark in one transaction."""
    conn.execute(
        text(
            """
            INSERT INTO user_usage (profile_id, cost_usd, model_calls, run_count)
            VALUES (:profile_id, :cost_usd, :model_calls, :run_count)
            ON CONFLICT (profile_id) DO UPDATE
            SET cost_usd = EXCLUDED.cost_usd,
                model_calls = EXCLUDED.model_calls,
                run_count = EXCLUDED.run_count,
                updated_at = now()
            """
        ),
        {
            "profile_id": totals.profile_id,
            "cost_usd": totals.cost_usd,
            "model_calls": totals.model_calls,
            "run_count": totals.run_count,
        },
    )
    conn.execute(
        text(
            """
            INSERT INTO thread_usage (thread_id, profile_id, cost_usd, model_calls)
            VALUES (:thread_id, :profile_id, :cost_usd, :model_calls)
            ON CONFLICT (thread_id) DO UPDATE
            SET profile_id = EXCLUDED.profile_id,
                cost_usd = EXCLUDED.cost_usd,
                model_calls = EXCLUDED.model_calls,
                updated_at = now()
            """
        ),
        {
            "thread_id": thread_id,
            "profile_id": totals.profile_id,
            "cost_usd": seen_cost,
            "model_calls": seen_calls,
        },
    )


def delete_usage(conn: Connection) -> dict[str, int]:
    """Remove every user's total. Used by the privacy wipe."""
    users = conn.execute(text("DELETE FROM user_usage"))
    threads = conn.execute(text("DELETE FROM thread_usage"))
    return {
        "usage_deleted": int(users.rowcount or 0),
        "thread_usage_deleted": int(threads.rowcount or 0),
    }


class UsagePort(Protocol):
    """Add one finished run and read one user's total. Tests pass a stand-in."""

    def add(self, profile_id: str, thread_id: str, cost_usd: float, model_calls: int) -> UserTotals:
        """Bill the new part of this thread to this user."""

    def read(self, profile_id: str) -> UserTotals:
        """The total stored for this user."""


class MemoryUsage:
    """Process-local ledger. Two profiles never share a total."""

    def __init__(self) -> None:
        """Start empty. Nothing is billed until a run finishes."""
        self._users: dict[str, UserTotals] = {}
        self._seen: dict[str, tuple[float, int]] = {}

    def add(self, profile_id: str, thread_id: str, cost_usd: float, model_calls: int) -> UserTotals:
        """Apply one turn and remember how far this thread was billed."""
        seen_cost, seen_calls = self._seen.get(thread_id, (0.0, 0))
        current = self._users.get(profile_id) or UserTotals(profile_id)
        updated, marked_cost, marked_calls = apply_turn(current, cost_usd, model_calls, seen_cost, seen_calls)
        self._users[profile_id] = updated
        self._seen[thread_id] = (marked_cost, marked_calls)
        return updated

    def read(self, profile_id: str) -> UserTotals:
        """Zeros when this profile has not run yet."""
        return self._users.get(profile_id) or UserTotals(profile_id)


class PostgresUsage:
    """The same ledger in Postgres. A database error leaves the chat running."""

    def __init__(self, database_url: str) -> None:
        """Keep the URL. Tables are created on the first use."""
        self._url = database_url
        self._ready = False

    def add(self, profile_id: str, thread_id: str, cost_usd: float, model_calls: int) -> UserTotals:
        """Read the marks, add the delta, and write both rows."""
        try:
            self._ensure()
            with connection(self._url) as conn:
                current = read_totals(conn, profile_id)
                seen_cost, seen_calls = read_seen(conn, thread_id)
                updated, marked_cost, marked_calls = apply_turn(
                    current, cost_usd, model_calls, seen_cost, seen_calls
                )
                write_turn(conn, updated, thread_id, marked_cost, marked_calls)
        except Exception as exc:
            logger.warning("usage write failed type=%s", type(exc).__name__)
            return UserTotals(profile_id)
        return updated

    def read(self, profile_id: str) -> UserTotals:
        """The stored total. A failure looks like a user who has not run yet."""
        try:
            self._ensure()
            with connection(self._url) as conn:
                return read_totals(conn, profile_id)
        except Exception as exc:
            logger.warning("usage read failed type=%s", type(exc).__name__)
            return UserTotals(profile_id)

    def _ensure(self) -> None:
        """Create the tables when this process has not done it yet."""
        if self._ready:
            return
        with connection(self._url) as conn:
            apply_schema(conn)
        self._ready = True
