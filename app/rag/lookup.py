"""Evidence bank first. Another source runs only when the bank has no hit."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

_URL = re.compile(r"https?://[^\s)>]+")

EvidenceFn = Callable[[str], list[dict[str, Any]]]
WebFn = Callable[[str], dict[str, Any]]


def evidence_first(query: str, evidence: EvidenceFn, web: WebFn) -> dict[str, Any]:
    """Return bank hits when they exist. Call ``web`` only when the bank is empty."""
    hits = [hit for hit in evidence(query) if isinstance(hit, dict)]
    # יש ראיה מהבנק: לא פונים לרשת
    if hits:
        return {"origin": "evidence", "hits": hits, "web": None}
    return {"origin": "web", "hits": [], "web": web(query)}


def urls_in_text(text: str) -> list[str]:
    """Pull plain http(s) URLs out of a chunk. The chunk stays data."""
    return _URL.findall(text)
