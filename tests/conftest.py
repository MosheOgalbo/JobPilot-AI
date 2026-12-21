"""Shared fixtures. Clears the settings cache so tests do not leak state."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.settings import get_settings


@pytest.fixture(autouse=True)
def _clear_settings_cache(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Force the offline model and keep traces and run files off."""
    # בדיקה לא קוראת לספק ולא כותבת רשומת ריצה
    monkeypatch.setenv("MODEL_NAME", "offline:demo")
    monkeypatch.setenv("RECORD_RUNS", "false")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("ROUTINES_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
