"""Run both proposal-only scans. Disabled unless ROUTINES_ENABLED is true."""

from __future__ import annotations

import logging
from datetime import datetime

from app.i18n.catalog import Lang
from app.routines.job_scan import run_job_scan
from app.routines.ports import RoutinePorts
from app.routines.stale_followup import run_stale_followup
from app.settings import Settings

logger = logging.getLogger("jobpilot.routines")


def run_routines(
    settings: Settings,
    ports: RoutinePorts,
    *,
    force: bool = False,
    now: datetime | None = None,
) -> dict[str, object]:
    """Scan and propose. When the flag is off, nothing is read and nothing is stored."""
    # הדגל כבוי: יוצאים לפני קריאת משרות או כתיבת כרטיס
    if not force and not settings.routines_enabled:
        logger.info("routines skipped enabled=false")
        return {"ran": False, "reason": "disabled", "job_scan": 0, "stale_followup": 0}
    lang: Lang = settings.default_language
    profile_id = settings.profile_id
    job_count = run_job_scan(ports, profile_id, lang)
    stale_count = run_stale_followup(
        ports,
        profile_id,
        lang,
        stale_days=settings.routines_stale_days,
        now=now,
    )
    logger.info("routines finished job_scan=%s stale_followup=%s", job_count, stale_count)
    return {
        "ran": True,
        "reason": "",
        "job_scan": job_count,
        "stale_followup": stale_count,
    }
