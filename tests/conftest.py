"""Shared fixtures. Clears the settings cache so tests do not leak state."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.settings import get_settings


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    """Drop the process-wide settings cache around every test."""
    # בדיקה שקוראת ל-get_settings לא תירש תוצאה מהבדיקה שלפניה
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
