"""A link the finder kept. Failed checks never appear here."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LinkResult(BaseModel):
    """One URL that answered, plus where the search found it."""

    url: str = Field(min_length=1)
    title: str = ""
    source: str = Field(min_length=1)
    ok: bool = True
