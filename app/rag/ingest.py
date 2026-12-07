"""Index the anonymous profile. A second run changes nothing when the text is unchanged."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from app.i18n.language import detect_language
from app.nlp.hebrew_nlp import analyze
from app.rag.chunking import Section, load_sections
from app.rag.store import open_store
from app.settings import Settings

logger = logging.getLogger("jobpilot.rag")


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


def evidence_id(source: str, text: str) -> str:
    """Stable id. The same source and the same text always hash the same."""
    # שינוי בתוכן משנה את המזהה, ולכן הצ'אנק הישן יוצא מהאינדקס
    return hashlib.sha256(f"{source}\n{text}".encode()).hexdigest()[:16]


def index_profile(settings: Settings) -> int:
    """Add new chunks and drop stale ones. Return how many rows changed."""
    chunks = build_chunks(settings)
    store = open_store(settings)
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
    # רק מונים. טקסט הפרופיל לא נכתב ללוג.
    logger.info("profile_index changed=%s total=%s", changed, len(chunks))
    return changed


def build_chunks(settings: Settings) -> list[IndexedChunk]:
    """Load, normalize Hebrew, then assign ids."""
    profile = Path(settings.profile_dir)
    sections = load_sections(
        profile,
        chunk_tokens=settings.rag_chunk_tokens,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    return [_index_section(section, settings) for section in sections]


def _index_section(section: Section, settings: Settings) -> IndexedChunk:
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
    }
