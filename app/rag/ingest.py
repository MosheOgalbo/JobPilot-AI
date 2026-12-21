"""Index the anonymous profile. A second run changes nothing when the text is unchanged."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from langchain_chroma import Chroma

from app.i18n.language import detect_language
from app.nlp.hebrew_nlp import analyze
from app.rag.chunking import Section, load_sections
from app.rag.store import JOBS_COLLECTION, open_store
from app.settings import Settings

_JOBS_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "jobs"
# שירות המדינה, ומשרות פיתוח לדוגמה. שאר הקבצים בתיקייה הם לוח בדיקות ולא אינדקס
_INDEXED_BOARDS = ("civil-service.json", "dev-roles.json")

logger = logging.getLogger("jobpilot.rag")
# חותמת קבצי המשרות אחרי אינדקס מוצלח. חיפוש חוזר לא בונה מחדש כששום קובץ לא השתנה
_JOBS_STAMP: dict[str, tuple[object, ...]] = {}


@dataclass(frozen=True)
class IndexedChunk:
    """One chunk after Hebrew normalization. ``evidence_id`` is a content hash."""

    evidence_id: str
    text: str
    source: str
    doc_type: str
    section: str
    skills: str
    nlp_source: str
    company: str = ""


def evidence_id(source: str, text: str) -> str:
    """Stable id. The same source and the same text always hash the same."""
    # שינוי בתוכן משנה את המזהה, ולכן הצ'אנק הישן יוצא מהאינדקס
    return hashlib.sha256(f"{source}\n{text}".encode()).hexdigest()[:16]


def index_profile(settings: Settings) -> int:
    """Add new chunks and drop stale ones. Return how many rows changed."""
    return _sync(open_store(settings), build_chunks(settings), "profile_index")


def index_jobs(settings: Settings) -> int:
    """Index tenders and the sample development roles. A second run changes nothing."""
    changed = _sync(open_store(settings, collection_name=JOBS_COLLECTION), build_job_chunks(settings), "job_index")
    # החותמת נשמרת רק אחרי סנכרון, כדי שכשל לא ייחשב כאינדקס עדכני
    _JOBS_STAMP[settings.chroma_persist_dir] = _jobs_stamp(settings)
    return changed


def ensure_jobs_index(settings: Settings) -> int:
    """Index jobs only when the fixture stamp changed or the collection is empty."""
    stamp = _jobs_stamp(settings)
    store = open_store(settings, collection_name=JOBS_COLLECTION)
    stored = store.get().get("ids") or []
    # אותו תהליך, אותם קבצים, ויש שורות: החיפוש קורא את האינדקס הקיים
    if _JOBS_STAMP.get(settings.chroma_persist_dir) == stamp and stored:
        return 0
    return index_jobs(settings)


def _jobs_stamp(settings: Settings) -> tuple[object, ...]:
    """Fixture names plus mtime and size. A missing file is part of the stamp."""
    parts: list[object] = [settings.embedding_model, settings.chroma_persist_dir]
    for name in _INDEXED_BOARDS:
        path = _JOBS_DIR / name
        if path.exists():
            stat = path.stat()
            parts.append((name, stat.st_mtime_ns, stat.st_size))
        else:
            parts.append((name, 0, 0))
    return tuple(parts)


def _sync(store: Chroma, chunks: list[IndexedChunk], label: str) -> int:
    """Upsert by evidence id. Return how many rows were added or removed."""
    incoming = {chunk.evidence_id for chunk in chunks}
    stored = set(store.get().get("ids") or [])
    stale = stored - incoming
    fresh = [chunk for chunk in chunks if chunk.evidence_id not in stored]
    if stale:
        store.delete(ids=sorted(stale))
    if fresh:
        store.add_texts(
            texts=[chunk.text for chunk in fresh],
            ids=[chunk.evidence_id for chunk in fresh],
            metadatas=[_metadata(chunk) for chunk in fresh],
        )
    changed = len(fresh) + len(stale)
    # רק מונים. טקסט המשרות והפרופיל לא נכתב ללוג.
    logger.info("%s changed=%s total=%s", label, changed, len(chunks))
    return changed


def build_job_chunks(settings: Settings) -> list[IndexedChunk]:
    """One chunk per posting. The text stays untrusted data, not profile evidence."""
    chunks: list[IndexedChunk] = []
    for name in _INDEXED_BOARDS:
        chunks.extend(_chunks_from_fixture(_JOBS_DIR / name, settings))
    return chunks


def _chunks_from_fixture(path: Path, settings: Settings) -> list[IndexedChunk]:
    """Read one board file. A job may name its own company."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    board = str(payload.get("board_token") or "jobs")
    fallback = str(payload.get("company") or board).strip()
    chunks: list[IndexedChunk] = []
    for job in payload.get("jobs") or []:
        title = str(job.get("title") or "").strip()
        body = str(job.get("content") or "").strip()
        job_id = str(job.get("id") or "").strip()
        if not title or not body or not job_id:
            continue
        company = str(job.get("company") or fallback).strip()
        section = Section(source=f"{board}#{job_id}", doc_type="job", section=title, text=body)
        chunks.append(_index_section(section, settings, company=company))
    return chunks


def build_chunks(settings: Settings) -> list[IndexedChunk]:
    """Load, normalize Hebrew, then assign ids."""
    profile = Path(settings.profile_dir)
    sections = load_sections(
        profile,
        chunk_tokens=settings.rag_chunk_tokens,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    return [_index_section(section, settings) for section in sections]


def _index_section(section: Section, settings: Settings, company: str = "") -> IndexedChunk:
    """Run Hebrew NLP on Hebrew text. English stays as written."""
    text, nlp_source, skills = _normalize(section.text, settings)
    return IndexedChunk(
        evidence_id=evidence_id(section.source, text),
        text=text,
        source=section.source,
        doc_type=section.doc_type,
        section=section.section,
        skills=",".join(skills),
        nlp_source=nlp_source,
        company=company,
    )


def _normalize(text: str, settings: Settings) -> tuple[str, str, list[str]]:
    """Return normalized text, the NLP provider, and skill lemmas."""
    # אנגלית לא עוברת את שרשרת העברית. עברית ומעורב כן.
    if detect_language(text) == "en":
        return " ".join(text.split()), "none", []
    result = analyze(text, settings=settings)
    skills = [entity.lemma for entity in result.entities if entity.typ in {"skill", "technology"}]
    return result.normalized_text, result.provider, skills


def _metadata(chunk: IndexedChunk) -> dict[str, str]:
    """Scalar metadata only. Chroma rejects lists."""
    return {
        "evidence_id": chunk.evidence_id,
        "source": chunk.source,
        "doc_type": chunk.doc_type,
        "section": chunk.section,
        "skills": chunk.skills,
        "nlp_source": chunk.nlp_source,
        "company": chunk.company,
    }
