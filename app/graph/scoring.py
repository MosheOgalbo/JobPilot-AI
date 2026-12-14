"""Deterministic fit score. The model classifies requirements. It does not invent the number."""

from __future__ import annotations

from typing import Any


def fit_score(requirements: list[dict[str, Any]]) -> int:
    """Coverage as 0–100. A long list of gaps cannot outrank a short, covered one."""
    raw = 0
    ceiling = 0
    for item in requirements:
        status = item.get("status")
        # יתרון שכוסה שווה פחות מדרישת חובה שכוסתה
        advantage = item.get("importance") == "advantage"
        ceiling += 1 if advantage else 2
        if status == "met":
            raw += 1 if advantage else 2
        elif status == "partial":
            raw += 1
    if ceiling <= 0:
        return 0
    return round(100 * raw / ceiling)
