"""Idempotent seed for sample jobs, tracker rows, and the evidence bank.

Running this twice inserts nothing the second time. The profile index reports
0 changed chunks when the text is already stored.
"""

from __future__ import annotations

from app.db.job_postings import JobPostingRow, count_job_postings, insert_job_posting
from app.db.schema import apply_schema
from app.db.session import connection
from app.db.tracker import Application, count_applications, insert_application
from app.settings import Settings

# משרות בדיוניות. אין כאן אנשים אמיתיים, מיילים, או חברות אמיתיות.
_JOBS: tuple[JobPostingRow, ...] = (
    JobPostingRow(
        job_id="fixture-northwind",
        company="Northwind Labs",
        title="Backend engineer",
        location="תל אביב",
        description="דרוש מפתח Backend עם ניסיון ב-Python ו-Docker.",
    ),
    JobPostingRow(
        job_id="fixture-cedar",
        company="Cedar Analytics",
        title="Data engineer",
        location="חיפה",
        description="מהנדס נתונים עם ידע ב-SQL.",
    ),
    JobPostingRow(
        job_id="fixture-lumen",
        company="Lumen Health",
        title="Platform engineer",
        location="הרצליה",
        description="פיתוח שירותי FastAPI לצוות פנימי.",
    ),
    JobPostingRow(
        job_id="fixture-kite",
        company="Paper Kite",
        title="Frontend engineer",
        location="ירושלים",
        description="ממשק React למוצר פנימי.",
    ),
    JobPostingRow(
        job_id="fixture-finch",
        company="Blue Finch",
        title="QA engineer",
        location="באר שבע",
        description="בדיקות למוצר Python.",
    ),
)

_APPLICATIONS: tuple[Application, ...] = (
    Application(
        job_id="fixture-northwind",
        company="Northwind Labs",
        title="Backend engineer",
        status="draft_created",
        idempotency_key="seed-application-northwind",
    ),
    Application(
        job_id="fixture-cedar",
        company="Cedar Analytics",
        title="Data engineer",
        status="shortlisted",
        idempotency_key="seed-application-cedar",
    ),
    Application(
        job_id="fixture-lumen",
        company="Lumen Health",
        title="Platform engineer",
        status="applied_manually",
        idempotency_key="seed-application-lumen",
    ),
)


def profile_index_hook(settings: Settings | None = None) -> int:
    """Index the anonymous profile. A second call changes 0 chunks when nothing moved."""
    # בלי הגדרות מפורשות משתמשים ב-EMBEDDING_MODEL מהסביבה
    from app.rag.ingest import index_profile
    from app.settings import get_settings

    chosen = settings if settings is not None else get_settings()
    return index_profile(chosen)


def main() -> int:
    """Apply the schema, seed, and print counts. The URL is not printed."""
    with connection() as conn:
        apply_schema(conn)
        new_jobs = sum(insert_job_posting(conn, row) for row in _JOBS)
        new_applications = sum(insert_application(conn, row) for row in _APPLICATIONS)
        jobs = count_job_postings(conn)
        applications = count_applications(conn)
    indexed = profile_index_hook()
    print(f"job_postings inserted {new_jobs} total {jobs}")
    print(f"applications inserted {new_applications} total {applications}")
    print(f"profile_index changed {indexed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
