"""Optional LangSmith tags. Tracing off means this function does nothing."""

from __future__ import annotations

import logging
from typing import Any

from app.settings import Settings

logger = logging.getLogger("jobpilot.langsmith")


def annotate_current_run(settings: Settings, event: dict[str, Any]) -> None:
    """Attach model and prompt metadata to the current run. Never raises."""
    if not settings.langsmith_tracing:
        return
    try:
        from langsmith.run_helpers import get_current_run_tree

        tree = get_current_run_tree()
        if tree is None:
            return
        # גרסת הפרומפט נשמרת כדי שלא ישוו ריצות מגרסאות שונות
        tree.add_metadata(
            {
                "prompt_version": settings.prompt_version,
                "model_requested": event.get("model_requested"),
                "model_used": event.get("model_used"),
                "attempts": event.get("attempts"),
                "fallback_used": event.get("fallback_used"),
                "fallback_reason": event.get("fallback_reason"),
                "latency_ms": event.get("latency_ms"),
            }
        )
        if event.get("fallback_used") and "fallback" not in (tree.tags or []):
            tree.add_tags(["fallback"])
    except Exception:
        # מעקב לא מפיל תשובה. טקסט החריגה לא נרשם
        logger.debug("langsmith metadata was not updated")
