"""Citations must belong to the set retrieved in this run.

This is the deterministic check. Whether the snippet really supports the
sentence is measured later, offline.
"""

from __future__ import annotations


class UnknownEvidenceError(ValueError):
    """One or more cited ids were not retrieved in the current run."""

    def __init__(self, unknown: list[str]) -> None:
        """Keep the unknown ids. They are content hashes, not secrets."""
        # הרשימה חוזרת לקריטיק. אין בה טקסט של קו"ח.
        self.unknown = list(unknown)
        super().__init__(f"cites evidence that was not retrieved: {unknown}")


def unknown_evidence_ids(cited: list[str], retrieved: set[str]) -> list[str]:
    """Ids in ``cited`` that are outside ``retrieved``. Order is preserved."""
    # מזהה שנשלף בריצה מותר. כל השאר נכשל.
    return [item for item in cited if item not in retrieved]


def require_retrieved(cited: list[str], retrieved: set[str]) -> None:
    """Raise when any cited id is outside the current retrieval set."""
    unknown = unknown_evidence_ids(cited, retrieved)
    if unknown:
        raise UnknownEvidenceError(unknown)
