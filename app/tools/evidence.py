"""Fault gate for evidence search. The bank itself lives in ``app.rag``."""

from __future__ import annotations

from app.tools.faults import raise_if_planned


def guard_evidence_search(query: str) -> str:
    """Raise a planned fault before the bank is opened. The query is unchanged."""
    raise_if_planned("evidence_search")
    return query
