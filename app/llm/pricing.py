"""Token to USD planning estimates.

The numbers are a local table for the per-run cost cap. They are not a
provider invoice and they are not fetched from the network.
"""

from __future__ import annotations

# דולר למיליון טוקנים: (קלט, פלט). הערכה לתקרת הריצה, לא חשבון ספק.
_USD_PER_MILLION: dict[str, tuple[float, float]] = {
    "openai:gpt-5-mini": (0.25, 2.00),
    "openai:gpt-5-nano": (0.05, 0.40),
    "openai:gpt-6-luna": (0.05, 0.25),
    "openai:gpt-6.1-terra": (0.50, 2.50),
    "offline:demo": (0.0, 0.0),
}


def estimate_cost_usd(model_name: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate one call. An unknown model costs 0 so we do not invent a price."""
    # טוקנים שליליים הם באג אצל הקורא, לא מחיר
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("token counts must be zero or positive")
    # מודל שלא בטבלה לא מקבל מחיר מומצא
    input_rate, output_rate = _USD_PER_MILLION.get(model_name, (0.0, 0.0))
    return (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000
