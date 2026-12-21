"""CLI entry: ``python -m app.routines.run``.

Cron can call the same command. There is no in-process scheduler, so a test
or a demo never starts a scan on its own. ROUTINES_ENABLED must be true.
"""

from __future__ import annotations

import logging
import sys

from app.logging_setup import configure_logging
from app.routines.live import LiveApplications, LiveJobs, LiveMemory, PostgresInbox
from app.routines.ports import RoutinePorts
from app.routines.runner import run_routines
from app.settings import get_settings

logger = logging.getLogger("jobpilot.routines")


def main() -> int:
    """Run both scans when the flag is on. Exit 0 when the flag keeps them off."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    # כבוי: רושמים בלוג ומסיימים. אין קריאה ללוח ואין כתיבה לתיבה
    if not settings.routines_enabled:
        logger.info("routines disabled enabled=false")
        return 0
    ports = RoutinePorts(
        jobs=LiveJobs(settings),
        memory=LiveMemory(settings),
        applications=LiveApplications(settings),
        inbox=PostgresInbox(settings),
    )
    try:
        result = run_routines(settings, ports)
    except Exception as exc:
        # סוג השגיאה בלבד. כתובת המסד והתוכן לא נכנסים לפלט
        logger.warning("routines failed type=%s", type(exc).__name__)
        return 1
    logger.info("routines ran job_scan=%s stale_followup=%s", result["job_scan"], result["stale_followup"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
