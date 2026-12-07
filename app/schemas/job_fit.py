"""How a posting matches evidence already retrieved in this run."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

FitStatus = Literal["met", "partial", "missing"]


class RequirementFit(BaseModel):
    """One requirement. ``met`` and ``partial`` are illegal without an evidence id."""

    requirement: str = Field(min_length=1)
    status: FitStatus
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def _drop_blank_ids(cls, values: list[str]) -> list[str]:
        """Blank ids are not evidence."""
        # מזהה ריק לא מצביע על שום קטע בבנק הראיות
        return [item.strip() for item in values if item.strip()]

    @model_validator(mode="after")
    def evidence_required(self) -> Self:
        """Refuse a covered requirement that cites nothing."""
        # met ו-partial בלי ראיה הם טענה באוויר. missing בלי ראיה הוא המצב התקין.
        if self.status in ("met", "partial") and not self.evidence_ids:
            raise ValueError("met/partial requires at least one evidence_id")
        return self


class JobFit(BaseModel):
    """The fit analyst's structured result for one job."""

    job_id: str = Field(min_length=1)
    summary: str = ""
    requirements: list[RequirementFit] = Field(default_factory=list)
