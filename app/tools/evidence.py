"""Evidence search stub. Phase 5 replaces this with the Chroma bank."""

from __future__ import annotations

from app.guardrails.untrusted import wrap_untrusted
from app.tools.faults import raise_if_planned


def evidence_search(query: str) -> dict[str, object]:
    """Return no hits. A requirement with no evidence stays ``missing``."""
    raise_if_planned("evidence_search")
    return {
        "query": query,
        "text": wrap_untrusted("evidence", ""),
        "matches": [],
        "notice": "nothing above threshold",
    }
