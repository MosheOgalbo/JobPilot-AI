"""Deterministic fit score. The model classifies requirements. It does not invent the number."""

from __future__ import annotations

from typing import Any


def fit_score(requirements: list[dict[str, Any]]) -> int:
    """Required coverage counts more than an advantage. Gaps and unknowns add nothing."""
    score = 0
    for item in requirements:
        status = item.get("status")
        # יתרון שכוסה שווה פחות מדרישת חובה שכוסתה
        advantage = item.get("importance") == "advantage"
        if status == "met":
            score += 1 if advantage else 2
        elif status == "partial":
            score += 1
    return score
