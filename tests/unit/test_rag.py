"""Evidence bank. Offline embeddings only, so the test never calls a provider."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.guardrails.evidence_validator import UnknownEvidenceError
from app.rag.ingest import index_jobs, index_profile
from app.rag.retriever import require_current_evidence, search_evidence, search_jobs
from app.rag.store import JOBS_COLLECTION, open_store
from app.settings import Settings

_ROOT = Path(__file__).resolve().parents[2]


def _settings(tmp_path: Path) -> Settings:
    """A private Chroma directory and the fictional profile."""
    return Settings(
        _env_file=None,
        embedding_model="offline:demo",
        chroma_persist_dir=str(tmp_path / "chroma"),
        chroma_collection="evidence-test",
        profile_dir=str(_ROOT / "data" / "profile"),
        rag_k=4,
        rag_similarity_threshold=0.35,
        rag_chunk_tokens=500,
        rag_chunk_overlap=50,
        hebrew_nlp_providers=["rules"],
    )  # type: ignore[arg-type]


def test_ingest_is_idempotent_and_hebrew_is_normalized(tmp_path: Path) -> None:
    """The second ingest changes nothing, and niqqud is gone from the stored Hebrew."""
    settings = _settings(tmp_path)
    first = index_profile(settings)
    second = index_profile(settings)
    stored = open_store(settings).get()
    documents = "\n".join(stored.get("documents") or [])
    assert first > 0
    assert second == 0
    assert "\u05b8" not in documents
    assert "מסמכים" in documents


def test_retrieval_returns_ids_and_marks_a_weak_requirement_missing(tmp_path: Path) -> None:
    """Hebrew and English requirements cite ids. An unsupported skill is missing."""
    settings = _settings(tmp_path)
    index_profile(settings)
    english = search_evidence("FastAPI and Docker backend", settings)
    hebrew = search_evidence("ניסיון ב-RAG בעברית", settings)
    missing = search_evidence("Kubernetes operator in Go", settings)
    assert english.status == "met"
    assert english.hits[0].evidence_id
    assert "FastAPI" in english.hits[0].text
    assert hebrew.status == "met"
    assert hebrew.hits[0].evidence_id
    assert missing.status == "missing"
    assert missing.hits == []
    pytest_docs = search_evidence("pytest", settings)
    sql = search_evidence("PostgreSQL", settings)
    assert pytest_docs.status == "met"
    assert sql.status == "met"
    require_current_evidence([english.hits[0].evidence_id], english)
    with pytest.raises(UnknownEvidenceError):
        require_current_evidence(["not-retrieved"], english)


def test_evidence_tool_splits_text_from_ids(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The model sees wrapped text. The ids and scores stay on the structured result."""
    from app.mcp import read_tools

    settings = _settings(tmp_path)
    index_profile(settings)
    monkeypatch.setattr(read_tools, "get_settings", lambda: settings)
    result = read_tools.evidence_search("FastAPI and Docker backend")
    assert result.structured_content is not None
    assert result.structured_content["status"] == "met"
    assert result.structured_content["matches"][0]["evidence_id"]
    assert "<<<UNTRUSTED" in str(result.content)
    assert "evidence_id" not in str(result.content)


def test_a_vector_mismatch_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A collection built by another embedding model does not crash the chat."""
    settings = _settings(tmp_path)
    index_profile(settings)

    class InvalidArgumentError(Exception):
        """Same name Chroma raises when the vector width does not match."""

    class Broken:
        def invoke(self, _query: str) -> list[object]:
            raise InvalidArgumentError("dimension")

    monkeypatch.setattr("langchain_chroma.Chroma.as_retriever", lambda self, **kwargs: Broken())
    found = search_evidence("pytest", settings)
    assert found.status == "missing"
    assert found.hits == []


def test_job_postings_are_indexed_apart_from_profile_evidence(tmp_path: Path) -> None:
    """Civil-service tenders live in their own collection. A second index changes nothing."""
    settings = _settings(tmp_path)
    index_profile(settings)
    first = index_jobs(settings)
    second = index_jobs(settings)
    stored = open_store(settings, collection_name=JOBS_COLLECTION).get(include=["metadatas"])
    metas = stored.get("metadatas") or []
    assert first == 14
    assert second == 0
    assert len(stored.get("ids") or []) == 14
    assert {str((meta or {}).get("doc_type")) for meta in metas} == {"job"}
    jobs = search_jobs("מנהל מערכות מידע בבית חולים", settings)
    assert all(hit.source.startswith("civil-service#") for hit in jobs.hits)
    evidence = search_evidence("מנהל מערכות מידע בבית חולים", settings)
    assert all(not hit.source.startswith("civil-service#") for hit in evidence.hits)
