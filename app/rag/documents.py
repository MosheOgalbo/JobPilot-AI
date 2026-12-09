"""Save a client document into the profile folder. The text is data, never instructions."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.errors import DocumentRejectedError
from app.rag.ingest import index_profile
from app.settings import Settings

_MAX_CHARS = 200_000
_MAX_PDF_BYTES = 8_000_000
_STEM = re.compile(r"[^A-Za-z0-9_-]+")
_TEXT_SUFFIXES = {".md", ".txt"}


def store_client_document(settings: Settings, filename: str, raw: bytes) -> dict[str, object]:
    """Write one client file under uploads/ and refresh the evidence bank."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        cleaned = _pdf_text(raw)
        stored_suffix = ".md"
    elif suffix in _TEXT_SUFFIXES:
        cleaned = _plain_text(raw)
        stored_suffix = suffix
    else:
        raise DocumentRejectedError
    if not cleaned or len(cleaned) > _MAX_CHARS:
        raise DocumentRejectedError
    stem = _STEM.sub("-", Path(filename).stem).strip("-") or "client"
    # PDF נשמר כטקסט שחולץ, כדי שהבנק יאנדקס מילים ולא בתים
    target = f"{stem}.pdf.md" if suffix == ".pdf" else f"{stem}{stored_suffix}"
    folder = Path(settings.profile_dir) / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / target).write_text(cleaned + "\n", encoding="utf-8")
    changed = index_profile(settings)
    return {"filename": target, "changed": changed}


def _plain_text(raw: bytes) -> str:
    """UTF-8 text only. A binary file is rejected."""
    try:
        return raw.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise DocumentRejectedError from exc


def _pdf_text(raw: bytes) -> str:
    """Text layer of a PDF. A scan with no text is rejected."""
    if not raw or len(raw) > _MAX_PDF_BYTES:
        raise DocumentRejectedError
    try:
        reader = PdfReader(BytesIO(raw))
        pages = [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, ValueError, OSError) as exc:
        raise DocumentRejectedError from exc
    return "\n\n".join(part.strip() for part in pages if part.strip())
