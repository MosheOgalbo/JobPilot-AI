# מודול 04 (RAG): Document, ‏RecursiveCharacterTextSplitter, ממשק Embeddings, ו-TypedDict לתוצאת חיפוש
# ה"embedding" כאן הוא hashing מזויף (לא AI, לא OpenAI): רק כדי להראות את הממשק בלי מפתח
import hashlib, math                                           # hashing וחישוב cosine
from typing import Callable, TypedDict                         # Callable: טיפוס של פונקציה; TypedDict: צורת תוצאה
from langchain_core.documents import Document                  # Document = page_content + metadata
from langchain_core.embeddings import Embeddings               # הממשק ש-Chroma/OpenAIEmbeddings מממשים
from langchain_text_splitters import RecursiveCharacterTextSplitter  # המפצל של דמו 2 ושל demo-12

text = ("Reset the router by holding the button for 10 seconds. "  # טקסט קצר במקום PDF (בקורס: PyMuPDFLoader)
        "If the light stays red, check the fiber cable. "
        "Billing questions go to the finance team, not to support.")
splitter = RecursiveCharacterTextSplitter(chunk_size=60, chunk_overlap=15)  # chunk_size בתווים; overlap = חפיפה בין chunks
chunks = splitter.split_text(text)                             # split_text: מחרוזת -> רשימת מחרוזות
print("split_text ->", len(chunks), "chunks")                  # כמה חתיכות יצאו
for c in chunks: print("  |", c)                               # מדפיסים כל chunk

pages = [Document(page_content=text, metadata={"source": "manual.pdf", "page": 3})]  # כמו מה ש-PyMuPDFLoader(...).load() מחזיר
docs = splitter.split_documents(pages)                         # split_documents: שומר את ה-metadata בכל chunk
print("metadata kept:", docs[0].metadata)                      # source ו-page עברו הלאה

class HashEmbeddings(Embeddings):                              # מימוש מזויף של הממשק (לא סמנטי!)
    def _vec(self, t: str) -> list[float]:                     # וקטור מ-8 מספרים לפי hash של מילים
        v = [0.0] * 8                                          # וקטור אפסים
        for w in t.lower().split():                            # לכל מילה
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 8] += 1  # מוסיפים 1 בתא לפי hash
        n = math.sqrt(sum(x * x for x in v)) or 1.0            # נורמה
        return [x / n for x in v]                              # מנרמלים
    def embed_documents(self, texts: list[str]) -> list[list[float]]:  # חובה לממש: הרבה טקסטים
        return [self._vec(t) for t in texts]                   # וקטור לכל טקסט
    def embed_query(self, text: str) -> list[float]:           # חובה לממש: שאילתה אחת
        return self._vec(text)                                 # אותו חישוב

class Hit(TypedDict):                                          # צורת תוצאה (כמו בתרגיל 03 של מודול 04)
    score: float                                               # ציון דמיון
    text: str                                                  # הטקסט שנמצא

def search(q: str, emb: Embeddings, k: int = 1, scorer: Callable[[list[float], list[float]], float] = lambda a, b: sum(x * y for x, y in zip(a, b))) -> list[Hit]:
    qv = emb.embed_query(q)                                    # וקטור לשאילתה
    dv = emb.embed_documents([d.page_content for d in docs])   # וקטורים למסמכים
    hits = [Hit(score=round(scorer(qv, v), 3), text=d.page_content) for v, d in zip(dv, docs)]  # Hit(...) יוצר dict רגיל
    return sorted(hits, key=lambda h: -h["score"])[:k]         # k הטובים ביותר
print("search:", search("router light red", HashEmbeddings()))  # תוצאה (לפי hash, לא לפי משמעות)
