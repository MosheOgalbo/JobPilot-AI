"""Intent the supervisor returns. Unknown labels are rejected by the enum."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

IntentName = Literal["apply", "skills", "links", "people", "chat"]


class Intent(BaseModel):
    """One classification of the user's message, plus the entities that were named."""

    intent: IntentName = Field(description="apply, skills, links, people, or chat.")
    confidence: float = Field(ge=0, le=1, description="1 is certain. Below 0.7 the graph asks a question.")
    follow_up: IntentName | None = Field(
        default=None,
        description="A second intent when the user asked for two tasks. Null when there is only one.",
    )
    reading: str = Field(
        default="",
        description="One sentence of what the user wants, using this turn and the thread.",
    )
    agents: list[IntentName] = Field(
        default_factory=list,
        description="Flows to run, in order, at most three. Empty when intent and follow_up are enough. Never chat.",
    )
    company: str | None = None
    role: str | None = None
    location: str | None = None
    job_id: str | None = None
    skill: str | None = None

    @field_validator("reading", mode="before")
    @classmethod
    def _blank_reading(cls, value: Any) -> str:
        """A missing reading is an empty sentence, not a failure."""
        if value is None:
            return ""
        return str(value)

    @field_validator("agents", mode="before")
    @classmethod
    def _blank_agents(cls, value: Any) -> list[Any]:
        """Null means no extra flows. The planner still uses intent and follow_up."""
        if value is None:
            return []
        return value
