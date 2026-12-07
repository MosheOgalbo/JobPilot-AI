"""Embedding factory. Tests use the offline hash embedder, which is not AI."""

from __future__ import annotations

import hashlib

from langchain_core.embeddings import Embeddings

from app.llm.factory import resolve_api_key
from app.settings import Settings

# שמונה מספרים מספיקים לבדיקה שהטקסט נכנס לווקטור. זה לא מודל שפה.
_DIMENSIONS = 8


class OfflineHashEmbeddings(Embeddings):
    """Hash text into a fixed vector. Not AI, and not a similarity model."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed each document on its own. Order is preserved."""
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed one query with the same function as a document."""
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        """Map text to ``_DIMENSIONS`` floats in ``[0, 1]``."""
        # אותו טקסט תמיד נותן אותו וקטור, בלי רשת
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [byte / 255.0 for byte in digest[:_DIMENSIONS]]


def create_embeddings(settings: Settings) -> Embeddings:
    """Build the configured embedder. ``offline:`` stays on the hash."""
    name = settings.embedding_model.strip()
    # ברירת המחדל לבדיקות: בלי מפתח ובלי הורדה
    if name.startswith("offline:"):
        return OfflineHashEmbeddings()
    # אותו כלל כמו במודל שיחה: אין מפתח, אין קריאה
    api_key = resolve_api_key(settings, name)
    from langchain.embeddings import init_embeddings

    return init_embeddings(name, api_key=api_key)
