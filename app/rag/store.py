"""Open the evidence collection. Cosine is fixed when the collection is created."""

from __future__ import annotations

from pathlib import Path

import chromadb
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

from app.llm.embeddings import create_embeddings
from app.settings import Settings

_SPACE = "cosine"


def open_store(settings: Settings, embeddings: Embeddings | None = None) -> Chroma:
    """Open or create the persistent bank. Refuse a collection that is not cosine."""
    directory = Path(settings.chroma_persist_dir)
    directory.mkdir(parents=True, exist_ok=True)
    embedder = embeddings if embeddings is not None else create_embeddings(settings)
    # המרחק נקבע רק ביצירה. ברירת המחדל של Chroma היא L2, והסף שלנו מניח cosine.
    store = Chroma(
        collection_name=settings.chroma_collection,
        embedding_function=embedder,
        persist_directory=str(directory),
        collection_metadata={"hnsw:space": _SPACE},
    )
    space = _distance_space(directory, settings.chroma_collection)
    if space != _SPACE:
        raise ValueError(
            f"Collection '{settings.chroma_collection}' uses '{space}' distance, not '{_SPACE}'. "
            "Delete the folder or choose a new collection name, then ingest again."
        )
    return store


def _distance_space(directory: Path, collection_name: str) -> str:
    """Read the space Chroma stored. Missing metadata is treated as L2."""
    collection = chromadb.PersistentClient(path=str(directory)).get_collection(collection_name)
    config = getattr(collection, "configuration_json", None) or {}
    hnsw = config.get("hnsw") or {}
    metadata = collection.metadata or {}
    return str(hnsw.get("space") or metadata.get("hnsw:space") or "l2")
