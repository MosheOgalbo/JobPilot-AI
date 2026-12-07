"""Fictional job openings. A repeated job id does not create a second row."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class JobPostingRow:
    """One opening stored for the pilot. The text is sample data, not a scraped post."""

    job_id: str
    company: str
    title: str
    location: str
    description: str
    url: str = ""
    source: str = "fixture"


def insert_job_posting(conn: Connection, row: JobPostingRow) -> bool:
    """Insert the opening. Return False when ``job_id`` is already there."""
    # המזהה קבוע, אז זריעה שנייה לא משכפלת את המשרה
    result = conn.execute(
        text(
            """
            INSERT INTO job_postings (job_id, company, title, location, url, description, source)
            VALUES (:job_id, :company, :title, :location, :url, :description, :source)
            ON CONFLICT (job_id) DO NOTHING
            """
        ),
        {
            "job_id": row.job_id,
            "company": row.company,
            "title": row.title,
            "location": row.location,
            "url": row.url,
            "description": row.description,
            "source": row.source,
        },
    )
    return result.rowcount == 1


def count_job_postings(conn: Connection) -> int:
    """How many openings are stored."""
    value = conn.execute(text("SELECT count(*) FROM job_postings")).scalar_one()
    return int(value)
