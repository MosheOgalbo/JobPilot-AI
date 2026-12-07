"""What the Hebrew NLP chain returns. ``typ`` is the entity kind."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

EntityType = Literal["skill", "technology", "title", "location", "seniority"]
NlpSource = Literal["melingo", "fallback"]
ProviderStatus = Literal["ok", "fallback", "failed"]


class NlpEntity(BaseModel):
    """One span. ``start`` and ``end`` are indexes into ``normalized_text``."""

    text: str = Field(min_length=1)
    typ: EntityType
    lemma: str = Field(min_length=1)
    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @model_validator(mode="after")
    def span_is_ordered(self) -> Self:
        """The end index sits on or after the start."""
        # טווח הפוך לא ניתן לסימון בטקסט
        if self.end < self.start:
            raise ValueError("entity end is before its start")
        return self


class HebrewNlpResult(BaseModel):
    """Normalized text plus entities. ``failed`` still carries the original text."""

    source: NlpSource
    normalized_text: str
    entities: list[NlpEntity] = Field(default_factory=list)
    provider_status: ProviderStatus
    provider: str = Field(description="melingo, dictabert, stanza, rules, or none.")
