"""A networking draft. It always needs a source and a human approval before it is saved."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

OutreachChannel = Literal["email"]


class OutreachDraft(BaseModel):
    """Text for a person. ``requires_approval`` cannot be turned off."""

    body: str = Field(min_length=1)
    source: str = Field(min_length=1, description="Where the contact came from. Required.")
    channel: OutreachChannel = "email"
    requires_approval: Literal[True] = True
