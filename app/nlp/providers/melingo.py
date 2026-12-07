"""Melingo adapter.

ASSUMPTION — replace after obtaining official docs.

There is no verified public Melingo API in this project. This class does not
invent a URL, a JSON body, or a price. When the commercial flag is off, or the
URL or key is missing, it raises and the chain moves on. When a URL and a key
are both present the request shape is still unverified, so no text is sent.
"""

from __future__ import annotations

from app.errors import ProviderUnavailableError
from app.schemas.hebrew_nlp import HebrewNlpResult
from app.settings import Settings


class MelingoProvider:
    """Adapter only. It never opens a socket."""

    name = "melingo"

    def __init__(self, settings: Settings) -> None:
        """Keep settings. The key is checked for emptiness and never logged."""
        self._settings = settings

    async def analyze(self, text: str) -> HebrewNlpResult:
        """Refuse to call Melingo until there is a real contract."""
        # בלי חוזה מסחרי הספק לא רץ, גם אם מישהו השאיר אותו ברשימה
        if not self._settings.hebrew_nlp_allow_commercial:
            raise ProviderUnavailableError("melingo skipped: commercial providers are off")
        url = self._settings.melingo_api_url.strip()
        secret = self._settings.melingo_api_key
        has_key = secret is not None and bool(secret.get_secret_value().strip())
        # חסר כתובת או מפתח: אין מה לקרוא
        if not url or not has_key:
            raise ProviderUnavailableError("melingo skipped: endpoint or key is missing")
        # הצורה של הבקשה לא מאומתת, אז הטקסט לא יוצא מהתהליך
        del text
        raise ProviderUnavailableError("melingo skipped: official interface is not verified")
