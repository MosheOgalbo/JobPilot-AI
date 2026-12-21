"""Match openings to the user's search memory and propose them. Nothing is applied."""

from __future__ import annotations

import re

from app.db.inbox import InboxProposal
from app.i18n.catalog import Lang, t
from app.routines.guard import read_only
from app.routines.ports import RoutinePorts

# כוונה שנשמרה בזיכרון אינה שאילתת חיפוש
_INTENT_WORDS = frozenset({"apply", "skills", "links", "people", "chat"})
_TOKEN = re.compile(r"[\w\u0590-\u05ff]+", re.IGNORECASE)
_STOP = frozenset({"the", "and", "for", "with", "from", "this", "that", "job", "jobs", "role"})


def run_job_scan(ports: RoutinePorts, profile_id: str, lang: Lang) -> int:
    """Write one proposal per new match. A second run adds nothing."""
    query = _search_query(ports.memory.search_facts(profile_id))
    # בלי אילוץ חיפוש אין למה להשוות, ולא מציפים את התיבה בכל המשרות
    if not query:
        return 0
    openings = read_only("greenhouse_list_jobs", ports.jobs.list_jobs)
    tracked = {
        str(row.get("job_id") or "")
        for row in read_only("tracker_list", ports.applications.list_applications)
        if isinstance(row, dict)
    }
    created = 0
    for opening in openings:
        if not isinstance(opening, dict):
            continue
        job_id = str(opening.get("job_id") or "")
        if not job_id or job_id in tracked:
            continue
        if not _matches(query, opening):
            continue
        company = str(opening.get("company") or "")
        title = str(opening.get("title") or "")
        inserted = ports.inbox.insert(
            InboxProposal(
                profile_id=profile_id,
                proposal_key=f"job_scan:{job_id}",
                kind="job_scan",
                job_id=job_id,
                company=company,
                title=title,
                summary=t("inbox.job_scan", lang, company=company, title=title),
                draft_trigger=False,
                payload={"query": query, "location": str(opening.get("location") or "")},
            )
        )
        if inserted:
            created += 1
    return created


def _search_query(facts: list[dict[str, object]]) -> str:
    """Search-domain text the user actually stored. An intent label is dropped."""
    parts: list[str] = []
    for row in facts:
        if not isinstance(row, dict):
            continue
        domain = str(row.get("domain") or "")
        key = str(row.get("memory_key") or "")
        # רק תחום החיפוש. פרופיל ומועמדויות נשארים בחוץ
        if domain and domain != "search" and key not in {"search_constraint", "last_intent"}:
            continue
        content = str(row.get("content") or "").strip()
        if not content or content.lower() in _INTENT_WORDS:
            continue
        if key == "last_intent" and content.lower() in _INTENT_WORDS:
            continue
        parts.append(content)
    return " ".join(parts).strip()


def _matches(query: str, opening: dict[str, object]) -> bool:
    """True when every search token appears in the opening. The posting text is data."""
    tokens = [token for token in _TOKEN.findall(query.lower()) if len(token) > 2 and token not in _STOP]
    if not tokens:
        return False
    # התיאור נקרא כמחרוזת. אין כאן ביצוע של טקסט לא מהימן
    haystack = " ".join(
        str(opening.get(field) or "") for field in ("title", "company", "location", "description")
    ).lower()
    # כל האסימונים חייבים להופיע, אחרת מילה כללית כמו python מציפה את התיבה
    return all(token in haystack for token in tokens)
