"""The closing check. It judges the answer. It does not search or write."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

FlowName = Literal["apply", "skills", "links", "people"]


class AnswerReview(BaseModel):
    """Whether the reply matches what was understood, and whether another pass should run."""

    understood: bool = Field(description="True when the reading matches the user's message and the thread.")
    answers_request: bool = Field(description="True when the answer covers that reading.")
    quality_ok: bool = Field(description="True when the answer is specific enough to use.")
    send_back: bool = Field(description="True when one more pass should redo the answer.")
    missing_agents: list[FlowName] = Field(
        default_factory=list,
        description="Flows the user needed that did not run. Empty when the plan was complete.",
    )
    note: str = Field(default="", description="What was wrong, in the user's language. Empty when the answer passes.")

    @field_validator("missing_agents", mode="before")
    @classmethod
    def _blank_agents(cls, value: Any) -> list[Any]:
        """Null means no flow was missing."""
        if value is None:
            return []
        return value

    @field_validator("note", mode="before")
    @classmethod
    def _blank_note(cls, value: Any) -> str:
        """Null means the checker had nothing to add."""
        if value is None:
            return ""
        return str(value)


class ReworkReply(BaseModel):
    """A replacement the user can read. It may not add facts that were not already in the draft."""

    text: str = Field(min_length=1, description="The revised reply, in the user's language.")
