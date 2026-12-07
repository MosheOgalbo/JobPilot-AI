"""A study plan. Hours are a positive estimate, never zero."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SkillGap(BaseModel):
    """One missing skill and a rough hour estimate."""

    skill: str = Field(min_length=1)
    reason: str = ""
    est_hours: float = Field(gt=0)


class SkillGapPlan(BaseModel):
    """The whole plan. ``est_hours`` is the total and must be above zero."""

    est_hours: float = Field(gt=0)
    gaps: list[SkillGap] = Field(default_factory=list)
