"""Evidence bank. Offline embeddings only, so the test never calls a provider."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.errors import DocumentRejectedError
from app.guardrails.evidence_validator import UnknownEvidenceError
from app.rag.chunking import load_sections
from app.rag.documents import store_client_document
from app.rag.ingest import ensure_jobs_index, index_jobs, index_profile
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


def _pdf_with_text(text: str) -> bytes:
    """One-page PDF whose text layer is exactly ``text``. ASCII only."""
    stream = f"BT /F1 12 Tf 36 100 Td ({text}) Tj ET".encode()
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    header = b"%PDF-1.4\n"
    cursor = len(header)
    offsets = []
    for item in objects:
        offsets.append(cursor)
        cursor += len(item)
    xref = b"xref\n0 6\n0000000000 65535 f \n" + b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    trailer = f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{cursor}\n%%EOF\n".encode()
    return header + b"".join(objects) + xref + trailer


def test_client_document_joins_the_evidence_bank(tmp_path: Path) -> None:
    """Markdown and a text PDF are indexed. A broken PDF is refused."""
    chosen = Settings(
        _env_file=None,
        embedding_model="offline:demo",
        chroma_persist_dir=str(tmp_path / "chroma"),
        chroma_collection="client-doc",
        profile_dir=str(tmp_path / "profile"),
        rag_k=4,
        rag_similarity_threshold=0.35,
        rag_chunk_tokens=500,
        rag_chunk_overlap=50,
        hebrew_nlp_providers=["rules"],
    )  # type: ignore[arg-type]
    stored = store_client_document(chosen, "My CV.md", "# ניסיון\n\nבניתי FastAPI.\n".encode())
    assert stored["filename"] == "My-CV.md"
    pdf = store_client_document(chosen, "role.pdf", _pdf_with_text("Built FastAPI."))
    assert pdf["filename"] == "role.pdf.md"
    sections = load_sections(tmp_path / "profile", chunk_tokens=500, chunk_overlap=50)
    joined = "\n".join(section.text for section in sections)
    assert "FastAPI" in joined
    assert "Built FastAPI." in joined
    with pytest.raises(DocumentRejectedError):
        store_client_document(chosen, "scan.pdf", b"%PDF")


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

    def _boom(_self: object, _text: str) -> list[float]:
        raise InvalidArgumentError("dimension")

    monkeypatch.setattr("app.llm.embeddings.OfflineHashEmbeddings.embed_query", _boom)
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
    assert first == 20
    assert second == 0
    assert len(stored.get("ids") or []) == 20
    assert {str((meta or {}).get("doc_type")) for meta in metas} == {"job"}
    jobs = search_jobs("מנהל מערכות מידע בבית חולים", settings)
    assert jobs.hits
    assert all(hit.source.startswith("civil-service#") for hit in jobs.hits)
    development = search_jobs("Full Stack Python React GenAI", settings)
    assert any(hit.source.startswith("dev-roles#") for hit in development.hits)
    titled = next(hit for hit in development.hits if hit.source.startswith("dev-roles#"))
    assert titled.section
    assert titled.company
    evidence = search_evidence("מנהל מערכות מידע בבית חולים", settings)
    assert all(not hit.source.startswith("civil-service#") for hit in evidence.hits)


def test_job_titles_are_embedded_once(tmp_path: Path) -> None:
    """A second job search reuses the cached title vectors."""
    from app.llm.embeddings import OfflineHashEmbeddings

    settings = _settings(tmp_path)
    index_jobs(settings)
    bank = open_store(settings, collection_name=JOBS_COLLECTION)
    counted = {"titles": 0}
    original = bank.embeddings.embed_query

    def _count(text: str) -> list[float]:
        counted["titles"] += 1
        return original(text)

    bank.embeddings.embed_query = _count  # type: ignore[method-assign]
    first = search_jobs("Full Stack Python React GenAI", settings, store=bank)
    after_first = counted["titles"]
    second = search_jobs("backend engineer", settings, store=bank)
    assert first.hits
    assert second.hits or second.status == "missing"
    # החיפוש השני מטמיע רק את השאילתה החדשה, לא את כל הכותרות
    assert after_first > 2
    assert counted["titles"] - after_first == 1
    del OfflineHashEmbeddings


def test_jobs_are_not_reindexed_when_fixtures_are_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A search after a finished index does not rebuild the job chunks."""
    settings = _settings(tmp_path)
    first = ensure_jobs_index(settings)
    calls = {"n": 0}
    original = index_jobs

    def _wrapped(chosen: Settings) -> int:
        calls["n"] += 1
        return original(chosen)

    monkeypatch.setattr("app.rag.ingest.index_jobs", _wrapped)
    second = ensure_jobs_index(settings)
    assert first == 20
    assert second == 0
    assert calls["n"] == 0


def test_profile_rows_are_loaded_once(tmp_path: Path) -> None:
    """Two searches of the same bank read the stored vectors once."""
    from app.llm.embeddings import OfflineHashEmbeddings

    embedder = OfflineHashEmbeddings()
    text = "Built FastAPI services for a backend team"

    class Bank:
        def __init__(self) -> None:
            self.gets = 0
            self.embeddings = embedder

        def get(self, include: list[str]) -> dict[str, object]:
            self.gets += 1
            return {
                "documents": [text],
                "metadatas": [{"evidence_id": "ev-1", "source": "cv"}],
                "embeddings": [embedder.embed_query(text)],
            }

    bank = Bank()
    settings = _settings(tmp_path)
    first = search_evidence("FastAPI backend", settings, store=bank)  # type: ignore[arg-type]
    second = search_evidence("Docker and FastAPI", settings, store=bank)  # type: ignore[arg-type]
    assert bank.gets == 1
    assert first.status == "met"
    assert second.status == "missing"
