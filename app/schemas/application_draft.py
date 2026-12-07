"""An application draft. Every claim sentence points at evidence. Nothing is sent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

DraftLanguage = Literal["he", "en"]


class DraftClaim(BaseModel):
    """One sentence in the draft and the evidence that is allowed to support it."""

    sentence: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)

    @field_validator("evidence_ids")
    @classmethod
    def _real_ids(cls, values: list[str]) -> list[str]:
        """A whitespace id does not count."""
        # אחרי הניקוי חייב להישאר לפחות מזהה אחד, אחרת זו טענה בלי ראיה
        cleaned = [item.strip() for item in values if item.strip()]
        if not cleaned:
            raise ValueError("every claim needs at least one evidence_id")
        return cleaned


class ApplicationDraft(BaseModel):
    """The letter the user will approve later. Creating it does not send it."""

    job_id: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)
    claims: list[DraftClaim] = Field(default_factory=list)
    language: DraftLanguage
