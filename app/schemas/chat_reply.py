"""A free reply. The chat node has no tools and writes nothing."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatReply(BaseModel):
    """What the user reads when the turn is conversation, not a job task."""

    text: str = Field(min_length=1, description="The reply, in the user's language.")
