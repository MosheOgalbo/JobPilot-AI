"""Run the Hebrew provider chain. A failure never raises out of :func:`analyze`."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

from app.nlp.providers.base import NlpProvider
from app.nlp.providers.dictabert import DictaBertProvider
from app.nlp.providers.melingo import MelingoProvider
from app.nlp.providers.rules import RulesProvider
from app.nlp.providers.stanza_provider import StanzaProvider
from app.schemas.hebrew_nlp import HebrewNlpResult
from app.settings import Settings

logger = logging.getLogger("jobpilot.nlp")


class _UnknownProvider:
    """A name that is not in the chain. It fails so the next provider can run."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def analyze(self, text: str) -> HebrewNlpResult:
        """Always fail. The text is not echoed into the error."""
        del text
        raise RuntimeError(f"unknown nlp provider: {self.name}")


def build_providers(settings: Settings) -> list[NlpProvider]:
    """Build the chain in ``HEBREW_NLP_PROVIDERS`` order."""
    # כל שם הופך לאובייקט. שם לא מוכר נכשל וממשיכים הלאה.
    built: list[NlpProvider] = []
    for name in settings.hebrew_nlp_providers:
        if name == "melingo":
            built.append(MelingoProvider(settings))
        elif name == "dictabert":
            built.append(DictaBertProvider())
        elif name == "stanza":
            built.append(StanzaProvider())
        elif name == "rules":
            built.append(RulesProvider())
        else:
            built.append(_UnknownProvider(name))
    return built


def analyze(
    text: str,
    *,
    settings: Settings,
    providers: Sequence[NlpProvider] | None = None,
) -> HebrewNlpResult:
    """Normalize ``text``. ``providers`` is for tests. Production uses ``settings``."""
    # בדיקה מזריקה ספקים. ריצה רגילה בונה אותם מההגדרות.
    chosen = list(providers) if providers is not None else build_providers(settings)
    return asyncio.run(_analyze(text, settings, chosen))


async def _analyze(text: str, settings: Settings, providers: Sequence[NlpProvider]) -> HebrewNlpResult:
    """Try each provider. The first success wins. Total failure returns the raw text."""
    saw_failure = False
    for provider in providers:
        try:
            result = await asyncio.wait_for(provider.analyze(text), timeout=settings.hebrew_nlp_timeout_seconds)
        except Exception as exc:
            saw_failure = True
            # רק שם הספק וסוג החריגה. לא הטקסט ולא מפתח.
            logger.info("nlp_fallback provider=%s reason=%s", provider.name, type(exc).__name__)
            continue
        status = "fallback" if saw_failure else "ok"
        source = "melingo" if provider.name == "melingo" else "fallback"
        return result.model_copy(update={"provider_status": status, "source": source, "provider": provider.name})
    return HebrewNlpResult(
        source="fallback",
        normalized_text=text,
        entities=[],
        provider_status="failed",
        provider="none",
    )
