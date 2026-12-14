"""Intent the supervisor returns. Unknown labels are rejected by the enum."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

IntentName = Literal["apply", "skills", "links", "people", "chat"]


class Intent(BaseModel):
    """One classification of the user's message, plus the entities that were named."""

    intent: IntentName = Field(description="apply, skills, links, people, or chat.")
    confidence: float = Field(ge=0, le=1, description="1 is certain. Below 0.7 the graph asks a question.")
    follow_up: IntentName | None = Field(
        default=None,
        description="A second intent when the user asked for two tasks. Null when there is only one.",
    )
    company: str | None = None
    role: str | None = None
    location: str | None = None
    job_id: str | None = None
    skill: str | None = None
