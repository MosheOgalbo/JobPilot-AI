"""Retrieve evidence for one requirement. Below the threshold the requirement is missing."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from langchain_chroma import Chroma

from app.guardrails.evidence_validator import require_retrieved
from app.guardrails.untrusted import wrap_untrusted
from app.rag.ingest import _normalize
from app.rag.store import JOBS_COLLECTION, open_store
from app.settings import Settings

logger = logging.getLogger("jobpilot.rag")


@dataclass(frozen=True)
class EvidenceHit:
    """One chunk the current search kept."""

    evidence_id: str
    score: float
    text: str
    source: str


@dataclass(frozen=True)
class EvidenceSearch:
    """The result of one requirement. ``missing`` has no hits."""

    status: str
    query: str
    hits: list[EvidenceHit]

    @property
    def retrieved_ids(self) -> set[str]:
        """Ids the validator may cite for this run."""
        return {hit.evidence_id for hit in self.hits}

    def model_text(self) -> str:
        """Wrapped snippets for a model. Ids stay in ``hits`` for the application."""
        if not self.hits:
            return "missing"
        return "\n\n".join(wrap_untrusted("evidence", hit.text) for hit in self.hits)


def search_jobs(query: str, settings: Settings, store: Chroma | None = None) -> EvidenceSearch:
    """Semantic search over indexed job postings. This collection is not profile evidence."""
    bank = store if store is not None else open_store(settings, collection_name=JOBS_COLLECTION)
    return _retrieve(query, settings, bank)


def search_evidence(query: str, settings: Settings, store: Chroma | None = None) -> EvidenceSearch:
    """Ranked retrieval, then drop hits under ``RAG_SIMILARITY_THRESHOLD``."""
    bank = store if store is not None else open_store(settings)
    return _retrieve(query, settings, bank)


def _retrieve(query: str, settings: Settings, bank: Chroma) -> EvidenceSearch:
    """Cosine over one collection, then drop hits under the similarity threshold."""
    normalized, _provider, _skills = _normalize(query, settings)
    payload = bank.get(include=["documents", "metadatas", "embeddings"])
    documents = payload.get("documents") or []
    metadatas = payload.get("metadatas") or []
    embeddings = payload.get("embeddings")
    if not documents:
        return EvidenceSearch(status="missing", query=query, hits=[])
    embedder = bank.embeddings
    if embedder is None:
        return EvidenceSearch(status="missing", query=query, hits=[])
    try:
        query_vector = embedder.embed_query(normalized)
    except Exception as exc:
        # אוסף שנבנה במודל אחר לא מפיל את הצ'אט. הדרישה נשארת חסרה
        if type(exc).__name__ != "InvalidArgumentError":
            raise
        logger.warning("retrieval failed type=%s", type(exc).__name__)
        return EvidenceSearch(status="missing", query=query, hits=[])
    sample = _vector_at(embeddings, 0)
    # רוחב שונה אומר שהאוסף נבנה במודל אחר. לא מחשבים ציון שגוי
    if sample is not None and len(sample) != len(query_vector):
        logger.warning("retrieval failed type=InvalidArgumentError")
        return EvidenceSearch(status="missing", query=query, hits=[])
    hits: list[EvidenceHit] = []
    for index, text in enumerate(documents):
        metadata = metadatas[index] if index < len(metadatas) and metadatas[index] else {}
        # וקטור שמור. HNSW של Chroma מערבב תוצאות על אוסף קטן ושומט ראיה
        stored = _vector_at(embeddings, index)
        body = stored if stored is not None else embedder.embed_query(text or "")
        vectors = [body]
        title = str(metadata.get("section") or "")
        # רק משרה נמדדת גם לפי הכותרת. כותרת בפרופיל לא הופכת פער לניסיון.
        if metadata.get("doc_type") == "job" and title.strip():
            vectors.append(embedder.embed_query(title))
        score = max(_cosine(query_vector, vector) for vector in vectors)
        if score < settings.rag_similarity_threshold:
            continue
        hits.append(
            EvidenceHit(
                evidence_id=str(metadata.get("evidence_id") or ""),
                score=round(score, 3),
                text=text or "",
                source=str(metadata.get("source") or ""),
            )
        )
    # אותו ציון נשבר לפי המזהה, כדי שהרשימה לא תתהפך בין הרצות
    hits.sort(key=lambda hit: (-hit.score, hit.evidence_id))
    hits = hits[: settings.rag_k]
    status = "met" if hits else "missing"
    return EvidenceSearch(status=status, query=query, hits=hits)


def require_current_evidence(cited: list[str], found: EvidenceSearch) -> None:
    """Reject a citation that this search did not return."""
    require_retrieved(cited, found.retrieved_ids)


def _vector_at(embeddings: object, index: int) -> list[float] | None:
    """One stored vector. A missing row is scored from the text instead."""
    if embeddings is None:
        return None
    try:
        row = embeddings[index]  # type: ignore[index]
    except (IndexError, TypeError, KeyError):
        return None
    if row is None:
        return None
    return [float(value) for value in row]


def _cosine(left: list[float], right: list[float]) -> float:
    """Cosine similarity. A zero vector scores 0."""
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    left_norm = math.sqrt(sum(value * value for value in left)) or 1.0
    right_norm = math.sqrt(sum(value * value for value in right)) or 1.0
    return dot / (left_norm * right_norm)
