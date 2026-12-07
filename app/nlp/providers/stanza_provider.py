"""Stanza hook. The import is lazy and the models are not downloaded here."""

from __future__ import annotations

import importlib.util

from app.errors import ProviderUnavailableError
from app.schemas.hebrew_nlp import HebrewNlpResult


class StanzaProvider:
    """Unavailable unless stanza is installed. ``make setup`` does not install it."""

    name = "stanza"

    async def analyze(self, text: str) -> HebrewNlpResult:
        """Report unavailable. A first import would download Hebrew models."""
        del text
        if importlib.util.find_spec("stanza") is None:
            raise ProviderUnavailableError("stanza unavailable")
        # החבילה קיימת, אבל מודל העברית מוריד קבצים. זה לא קורה כאן.
        raise ProviderUnavailableError("stanza models are not loaded")
