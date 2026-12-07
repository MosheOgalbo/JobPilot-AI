"""DictaBERT hook. The import is lazy and the weights are not downloaded here."""

from __future__ import annotations

import importlib.util

from app.errors import ProviderUnavailableError
from app.schemas.hebrew_nlp import HebrewNlpResult


class DictaBertProvider:
    """Unavailable unless the optional package is installed. Tests do not install it."""

    name = "dictabert"

    async def analyze(self, text: str) -> HebrewNlpResult:
        """Report unavailable. Loading the model would fetch weights."""
        # בלי החבילה אין ניתוח. עם החבילה עדיין לא מורידים משקולות בשלב הזה.
        del text
        if importlib.util.find_spec("transformers") is None:
            raise ProviderUnavailableError("dictabert unavailable")
        # החבילה קיימת, אבל טעינת המשקולות מורידה קבצים. זה לא קורה כאן.
        raise ProviderUnavailableError("dictabert weights are not loaded")
