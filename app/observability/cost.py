"""Per-run USD from the local price table. Missing tokens stay missing."""

from __future__ import annotations

from app.llm.pricing import estimate_cost_usd


def call_cost_usd(model_name: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    """Price one call. ``None`` when the provider did not report tokens."""
    # חוסר הוא לא אפס. סכום חלקי היה מטעה
    if input_tokens is None or output_tokens is None:
        return None
    return estimate_cost_usd(model_name, input_tokens, output_tokens)


def within_cap(spent_usd: float, cap_usd: float) -> bool:
    """True while the run is still under ``MAX_COST_PER_RUN_USD``."""
    return spent_usd < cap_usd
