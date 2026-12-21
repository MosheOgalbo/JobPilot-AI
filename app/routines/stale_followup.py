"""Propose a follow-up for an open application that has sat too long. The status stays."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.db.inbox import InboxProposal
from app.i18n.catalog import Lang, t
from app.routines.guard import read_only
from app.routines.ports import RoutinePorts

# סטטוסים פתוחים. נדחה והצעה לא מקבלים תזכורת
OPEN_STATUSES = frozenset({"shortlisted", "draft_created", "applied_manually", "interview", "applied"})


def run_stale_followup(
    ports: RoutinePorts,
    profile_id: str,
    lang: Lang,
    *,
    stale_days: int,
    now: datetime | None = None,
) -> int:
    """Write one proposal per stale row. The tracker is not updated."""
    moment = now or datetime.now(UTC)
    cutoff = moment - timedelta(days=stale_days)
    rows = read_only("tracker_list", ports.applications.list_applications)
    created = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        status = str(row.get("status") or "")
        if status not in OPEN_STATUSES:
            continue
        stamp = _parse_stamp(str(row.get("updated_at") or ""))
        # חותמת חסרה או עדכון טרי לא נכנסים לתיבה
        if stamp is None or stamp > cutoff:
            continue
        job_id = str(row.get("job_id") or "")
        if not job_id:
            continue
        company = str(row.get("company") or "")
        title = str(row.get("title") or "")
        updated = str(row.get("updated_at") or "")
        inserted = ports.inbox.insert(
            InboxProposal(
                profile_id=profile_id,
                proposal_key=f"stale_followup:{job_id}:{updated}",
                kind="stale_followup",
                job_id=job_id,
                company=company,
                title=title,
                summary=t("inbox.stale_followup", lang, company=company, title=title, days=stale_days),
                # הטריגר רק מציע להתחיל טיוטה. הוא לא יוצר אותה
                draft_trigger=True,
                payload={"status": status, "updated_at": updated, "suggested_action": "draft"},
            )
        )
        if inserted:
            created += 1
    return created


def _parse_stamp(value: str) -> datetime | None:
    """An ISO timestamp, or None when the row has no usable time."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed
