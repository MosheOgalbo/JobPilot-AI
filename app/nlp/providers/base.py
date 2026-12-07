"""Provider interface. Implementations live next to this file."""

from __future__ import annotations

from typing import Protocol

from app.schemas.hebrew_nlp import HebrewNlpResult


class NlpProvider(Protocol):
    """One step in the Hebrew chain. A failure raises and the chain continues."""

    name: str

    async def analyze(self, text: str) -> HebrewNlpResult:
        """Return entities for ``text``, or raise if this provider cannot run."""
