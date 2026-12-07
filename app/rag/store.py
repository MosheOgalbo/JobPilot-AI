"""Open the evidence collection. Cosine is fixed when the collection is created."""

from __future__ import annotations

from pathlib import Path

import chromadb
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

from app.llm.embeddings import create_embeddings
from app.settings import Settings

_SPACE = "cosine"
# מודעות דרושים לא נשמרות באותו אוסף כמו קו"ח, כדי שלא יצוטטו כראיה על המועמד.
JOBS_COLLECTION = "job_openings"


def open_store(
    settings: Settings,
    embeddings: Embeddings | None = None,
    collection_name: str | None = None,
) -> Chroma:
    """Open or create the persistent bank. Refuse a collection that is not cosine."""
    directory = Path(settings.chroma_persist_dir)
    directory.mkdir(parents=True, exist_ok=True)
    name = collection_name or settings.chroma_collection
    embedder = embeddings if embeddings is not None else create_embeddings(settings)
    # המרחק נקבע רק ביצירה. ברירת המחדל של Chroma היא L2, והסף שלנו מניח cosine.
    store = Chroma(
        collection_name=name,
        embedding_function=embedder,
        persist_directory=str(directory),
        collection_metadata={"hnsw:space": _SPACE},
    )
    space = _distance_space(directory, name)
    if space != _SPACE:
        raise ValueError(
            f"Collection '{name}' uses '{space}' distance, not '{_SPACE}'. "
            "Delete the folder or choose a new collection name, then ingest again."
        )
    return store


def delete_documents(settings: Settings, collection_name: str | None = None) -> int:
    """Delete every document in one collection. Returns how many were removed."""
    # מוחקים את הבנק של המשתמש. מודעות הדרושים נשארות כי הן לא קו"ח
    store = open_store(settings, collection_name=collection_name)
    ids = [str(item) for item in (store.get().get("ids") or [])]
    if ids:
        store.delete(ids=ids)
    return len(ids)


def _distance_space(directory: Path, collection_name: str) -> str:
    """Read the space Chroma stored. Missing metadata is treated as L2."""
    collection = chromadb.PersistentClient(path=str(directory)).get_collection(collection_name)
    config = getattr(collection, "configuration_json", None) or {}
    hnsw = config.get("hnsw") or {}
    metadata = collection.metadata or {}
    return str(hnsw.get("space") or metadata.get("hnsw:space") or "l2")
