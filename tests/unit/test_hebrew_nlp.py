"""The Hebrew chain: prefixes, mixed text, fallback, and a total failure."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.nlp import analyze
from app.nlp.providers.rules import RulesProvider, strip_prefixes
from app.schemas.hebrew_nlp import HebrewNlpResult
from app.settings import Settings

_ROOT = Path(__file__).resolve().parents[2]


def _settings(**overrides: object) -> Settings:
    """Offline settings that do not read the project ``.env``."""
    values: dict[str, object] = {
        "model_name": "offline:demo",
        "fallback_model_names": [],
        "hebrew_nlp_providers": ["rules"],
        "hebrew_nlp_allow_commercial": False,
        "hebrew_nlp_timeout_seconds": 2,
        "openai_api_key": None,
        "melingo_api_url": "",
        "melingo_api_key": None,
    }
    values.update(overrides)
    return Settings(**values, _env_file=None)  # type: ignore[arg-type]


def test_prefixes_keep_protected_words() -> None:
    """One and two prefixes come off. משרה stays משרה."""
    assert strip_prefixes("הניסיון") == "ניסיון"
    assert strip_prefixes("והניסיון") == "ניסיון"
    assert strip_prefixes("משרה") == "משרה"
    assert strip_prefixes("המשרה") == "משרה"


def test_mixed_sentence_keeps_english_terms() -> None:
    """Python and Docker stay intact and are tagged as technologies."""
    result = analyze("ניסיון ב-Python ו-Docker", settings=_settings())
    assert result.provider == "rules"
    assert result.provider_status == "ok"
    assert result.source == "fallback"
    assert "Python" in result.normalized_text
    assert "Docker" in result.normalized_text
    lemmas = {entity.lemma for entity in result.entities}
    assert {"Python", "Docker"} <= lemmas


def test_niqqud_is_stripped_and_final_letters_fold_for_lookup() -> None:
    """Points leave the text. Final letters fold only in the lookup key."""
    from app.nlp.providers.rules import fold_finals

    pointed = "סו\u05b9ף"
    result = analyze(pointed, settings=_settings())
    assert "\u05b9" not in result.normalized_text
    assert result.normalized_text == "סוף"
    assert fold_finals("סוף") == "סופ"


def test_first_provider_fails_and_rules_answer(caplog: pytest.LogCaptureFixture) -> None:
    """Melingo is off, so the chain logs a fallback and the rules provider answers."""
    settings = _settings(
        hebrew_nlp_providers=["melingo", "dictabert", "stanza", "rules"],
        melingo_api_url="https://melingo.example/analyze",
        melingo_api_key=SecretStr("not-a-real-key"),
    )
    with caplog.at_level(logging.INFO, logger="jobpilot.nlp"):
        result = analyze("דרוש מפתח Backend בתל אביב", settings=settings)
    assert result.provider == "rules"
    assert result.provider_status == "fallback"
    assert any(entity.typ == "location" and entity.lemma == "תל אביב" for entity in result.entities)
    assert any("nlp_fallback" in record.getMessage() and "melingo" in record.getMessage() for record in caplog.records)
    assert "not-a-real-key" not in caplog.text


def test_all_providers_fail_and_the_raw_text_comes_back() -> None:
    """When every provider fails, the original text is returned and the call does not raise."""
    settings = _settings(hebrew_nlp_providers=["melingo"])
    result = analyze("שלום", settings=settings)
    assert result.provider_status == "failed"
    assert result.provider == "none"
    assert result.normalized_text == "שלום"
    assert result.entities == []


def test_timeout_moves_to_the_next_provider() -> None:
    """A provider that exceeds the timeout is skipped."""

    class _Slow:
        name = "slow"

        async def analyze(self, text: str) -> HebrewNlpResult:
            await asyncio.sleep(0.3)
            raise AssertionError(text)

    result = analyze(
        "שלום",
        settings=_settings(hebrew_nlp_timeout_seconds=0.05),
        providers=[_Slow(), RulesProvider()],
    )
    assert result.provider == "rules"
    assert result.provider_status == "fallback"
    assert "שלום" in result.normalized_text


def test_melingo_module_does_not_call_the_network() -> None:
    """The adapter has no HTTP client. The commercial flag keeps it closed."""
    source = (_ROOT / "app" / "nlp" / "providers" / "melingo.py").read_text(encoding="utf-8")
    assert "httpx" not in source
    assert "urlopen" not in source
    assert "requests" not in source
    assert "ASSUMPTION" in source
