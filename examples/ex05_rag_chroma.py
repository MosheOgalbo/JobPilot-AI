"""Example 05 - Evidence Bank: chunks with stable evidence_ids in ChromaDB, idempotent ingest, threshold.

Run:  python examples/ex05_rag_chroma.py     (offline hashing embeddings: deterministic, NOT AI, no key)

Sources (adapted, not copied):
- Course: course_scan/04/rag-demo-4-vector-store-chromadb.ipynb, rag-demo-6-putting-it-all-together.ipynb,
  m06/rag_load_utils.py (open_vector_store with cosine space), cmdguide/e04_rag_building_blocks.py
- Official: https://docs.langchain.com/oss/python/integrations/vectorstores/chroma  (langchain-chroma)
- Official: https://docs.trychroma.com/docs/overview/introduction  (Chroma, Apache-2.0)
Verified against chromadb 1.5.9 + langchain-chroma 1.2.0 on 2026-12-06.
"""

from __future__ import annotations

import hashlib
import math
import re
import tempfile

from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

# סף רלוונטיות: מתחתיו הדרישה מסומנת missing ("אין ראיה => אין טענה")
SIMILARITY_THRESHOLD = 0.30
# פרופיל דוגמה אנונימי (בפרויקט: data/profile/*.md)
PROFILE = [
    ("cv.md#exp1", "Built a FastAPI backend with PostgreSQL and Docker for 20k daily users."),
    ("cv.md#exp2", "פיתחתי צינור RAG עם ChromaDB ו-LangChain לחיפוש מסמכים בעברית."),
    ("projects/jobpilot.md", "Multi-agent LangGraph app with human approval and MCP tools."),
]


class HashingEmbeddings(Embeddings):
    """Bag-of-words hashed into a fixed vector. Deterministic and offline - NOT AI, for demos/tests only."""

    def __init__(self, dim: int = 256) -> None:
        # גודל הווקטור
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        """Hash each token into a bucket, then L2-normalise."""
        # ווקטור אפסים
        vec = [0.0] * self.dim
        # מפרקים למילים (אותיות עבריות ולטיניות וספרות), באותיות קטנות
        for token in re.findall(r"[\w\u0590-\u05FF]+", text.lower()):
            # מסירים תחיליות עבריות נפוצות כדי ש"בעברית" ו"עברית" יתקרבו (פשטני מאוד)
            token = re.sub(r"^[ובלמהש](?=[\u0590-\u05FF]{3,})", "", token)
            # מדלגים על אות בודדת (למשל "ב" ב-"ב-RAG")
            if len(token) < 2:
                continue
            # כל מילה נופלת לתא קבוע לפי hash
            vec[int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim] += 1.0
        # נרמול לאורך 1 כדי שמרחק cosine יהיה משמעותי
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed many texts."""
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed one query."""
        return self._embed(text)


def evidence_id(source: str, text: str) -> str:
    """Stable id: same source + same text -> same id (so citations and re-ingest are stable)."""
    # hash של המקור והתוכן
    return hashlib.sha256(f"{source}\n{text}".encode()).hexdigest()[:12]


def open_store(persist_dir: str) -> Chroma:
    """Open (or create) a persistent collection with cosine distance."""
    # hnsw:space נקבע רק ביצירת האוסף, לכן חשוב להגדיר אותו מההתחלה (כמו ב-m06/rag_load_utils.py)
    return Chroma(
        collection_name="evidence_bank",
        embedding_function=HashingEmbeddings(),
        persist_directory=persist_dir,
        collection_metadata={"hnsw:space": "cosine"},
    )


def ingest(store: Chroma, items: list[tuple[str, str]]) -> int:
    """Add only chunks whose evidence_id is not stored yet. Returns how many were added (idempotent)."""
    # מחשבים מזהים לכל הקטעים
    ids = [evidence_id(src, txt) for src, txt in items]
    # בודקים אילו כבר קיימים
    existing = set(store.get(ids=ids)["ids"])
    # מוסיפים רק חדשים
    new = [(i, src, txt) for i, (src, txt) in zip(ids, items, strict=True) if i not in existing]
    if new:
        store.add_texts(
            texts=[t for _, _, t in new],
            ids=[i for i, _, _ in new],
            metadatas=[{"evidence_id": i, "source": s} for i, s, _ in new],
        )
    return len(new)


def find_evidence(store: Chroma, requirement: str, k: int = 2) -> list[tuple[str, float]]:
    """Return (evidence_id, score) above the threshold; empty list => requirement is 'missing'."""
    # חיפוש עם ציון רלוונטיות (0..1)
    hits = store.similarity_search_with_relevance_scores(requirement, k=k)
    # מסננים מתחת לסף
    return [(doc.metadata["evidence_id"], round(score, 3)) for doc, score in hits if score >= SIMILARITY_THRESHOLD]


def demo() -> dict[str, object]:
    """Ingest twice (second adds 0), then look up three requirements."""
    with tempfile.TemporaryDirectory() as tmp:
        store = open_store(tmp)
        # אינדוקס ראשון ושני: השני לא מוסיף כלום
        first, second = ingest(store, PROFILE), ingest(store, PROFILE)
        print("ingest #1 added:", first, "| ingest #2 added:", second)
        results = {}
        for req in ["FastAPI and Docker backend", "ניסיון ב-RAG בעברית", "Kubernetes operator in Go"]:
            # מחפשים ראיות לכל דרישה
            found = find_evidence(store, req)
            status = "met" if found else "missing"
            print(f"{req!r:32} -> {status:7} {found}")
            results[req] = found
    return {"first": first, "second": second, "results": results}


if __name__ == "__main__":
    demo()
