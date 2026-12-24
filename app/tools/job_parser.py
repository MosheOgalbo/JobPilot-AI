"""Turn pasted job text into a JobPosting. Incomplete text asks for the missing fields."""

from __future__ import annotations

import json

from pydantic import ValidationError

from app.guardrails.untrusted import wrap_untrusted
from app.schemas.job_posting import JobPosting
from app.tools.faults import raise_if_planned
from app.tools.job_email import posting_apply_email


def parse_job_description(text: str) -> dict[str, object]:
    """Parse JSON or ``key: value`` lines. Missing company or title is not a posting."""
    raise_if_planned("parse_job_description")
    fields = _fields(text)
    company = str(fields.get("company") or "").strip()
    title = str(fields.get("title") or "").strip()
    if not company or not title:
        return {"ok": False, "ask": "Add the company and the title, then paste the description again."}
    description = str(fields.get("description") or text)
    try:
        posting = JobPosting(
            job_id=str(fields.get("job_id") or fields.get("id") or "pasted"),
            title=title,
            company=company,
            location=str(fields.get("location") or ""),
            url=str(fields.get("url") or ""),
            description=wrap_untrusted("pasted", description),
            apply_email=posting_apply_email(
                str(fields.get("apply_email") or fields.get("email") or ""),
                description,
            ),
            source="fixture",
        )
    except ValidationError:
        return {"ok": False, "ask": "Add the company and the title, then paste the description again."}
    return {"ok": True, "job": posting.model_dump()}


def _fields(text: str) -> dict[str, object]:
    """Accept a JSON object, otherwise one ``key: value`` pair per line."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed
    found: dict[str, object] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        found[key.strip().lower()] = value.strip()
    return found
