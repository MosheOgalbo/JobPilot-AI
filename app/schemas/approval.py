"""Approval cards. Unknown decisions and unknown write tools are rejected."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DecisionType = Literal["approve", "reject"]
WriteTool = Literal["gmail_create_draft", "tracker_upsert", "outreach_save_draft"]


class PendingWrite(BaseModel):
    """One write the user has not approved yet. Nothing has been saved."""

    model_config = ConfigDict(extra="forbid")

    tool_name: WriteTool
    summary: str = Field(min_length=1)


class ApprovalDecision(BaseModel):
    """The user's decision for one pending write."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    type: DecisionType
    approval_id: str = Field(min_length=1)
    message: str | None = Field(default=None, max_length=1000)


class DecisionRequest(BaseModel):
    """One or more decisions, in the same order as the pending writes."""

    model_config = ConfigDict(extra="forbid")

    decisions: list[ApprovalDecision] = Field(min_length=1)
    arguments_preview: dict[str, Any] | None = None
