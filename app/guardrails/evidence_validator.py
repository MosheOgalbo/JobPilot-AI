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


def is_web_page(value: str) -> bool:
    """A web address. It can be study material, and it is not an evidence id."""
    text = value.strip().lower()
    return text.startswith("http://") or text.startswith("https://") or text.startswith("www.")


def experience_citations(cited: list[str], retrieved: set[str]) -> list[str]:
    """Bank ids from this run. A web address is dropped even if it was pasted into the set."""
    # טענת ניסיון חיה רק על מזהה מהבנק. דף רשת לא מוכיח שהעבודה נעשתה
    return [item for item in cited if item in retrieved and not is_web_page(item)]
