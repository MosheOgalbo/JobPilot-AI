"""Embedding factory. Tests use the offline hash embedder, which is not AI."""

from __future__ import annotations

import hashlib
import math
import re

from langchain_core.embeddings import Embeddings

from app.llm.factory import resolve_api_key
from app.settings import Settings

# שקית מילים לדטרמיניזם. זה לא מודל שפה ולא embedding מאומן.
_DIMENSIONS = 256
_TOKEN = re.compile(r"[\w\u0590-\u05FF]+")
_HEBREW_PREFIX = re.compile(r"^[ובלמהש](?=[\u0590-\u05FF]{3,})")


class OfflineHashEmbeddings(Embeddings):
    """Bag-of-words hash. Not AI. Same tokens land in the same buckets."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed each document on its own. Order is preserved."""
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed one query with the same function as a document."""
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        """Hash tokens into a unit vector so cosine reflects shared words."""
        # אותו טקסט תמיד נותן אותו וקטור, בלי רשת
        vector = [0.0] * _DIMENSIONS
        for token in _TOKEN.findall(text.lower()):
            # תחילית עברית אחת יורדת כדי ש"בעברית" ו"עברית" ייפגשו
            token = _HEBREW_PREFIX.sub("", token)
            if len(token) < 2:
                continue
            bucket = int(hashlib.md5(token.encode()).hexdigest(), 16) % _DIMENSIONS
            vector[bucket] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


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
