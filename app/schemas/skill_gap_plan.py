"""A study plan. Hours are a positive estimate, never zero."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SkillResource(BaseModel):
    """A learning link. It never counts as proof of experience."""

    url: str = Field(min_length=1)
    title: str = ""
    role: Literal["learning"] = "learning"


class SkillGap(BaseModel):
    """One missing skill, why it matters, and only links that were checked."""

    skill: str = Field(min_length=1)
    reason: str = ""
    est_hours: float = Field(gt=0)
    priority: int = Field(default=1, ge=1)
    resources: list[SkillResource] = Field(default_factory=list)


class SkillGapPlan(BaseModel):
    """The whole plan. ``est_hours`` is the total and must be above zero."""

    est_hours: float = Field(gt=0)
    gaps: list[SkillGap] = Field(default_factory=list)
