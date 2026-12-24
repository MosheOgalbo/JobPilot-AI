"""A job the search layer can hand to the fit analyst. The description is untrusted data."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

JobSource = Literal["greenhouse", "fixture"]


class JobPosting(BaseModel):
    """One opening. ``description`` is wrapped before it is shown to a model."""

    job_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    company: str = Field(min_length=1)
    location: str = ""
    url: str = ""
    description: str = ""
    apply_email: str = ""
    source: JobSource
