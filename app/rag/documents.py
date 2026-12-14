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


_EXCERPT = 700
_EMAIL = re.compile(r"\S+@\S+")
_URL = re.compile(r"https?://\S+|h\?ps://\S+", re.IGNORECASE)
_PHONE = re.compile(r"\+?\d[\d\-\s().]{6,}\d")
_ROLE = re.compile(
    r"(?:senior\s+)?(?:full[\s-]*stack\s+)?(?:developer|engineer|architect|lead|מפתח|מהנדס).{0,80}",
    re.IGNORECASE,
)
_CONTACT_LABELS = ("email:", "phone:", "linkedin:", "github:", "אימייל", "טלפון", "נייד")


def latest_upload_excerpt(settings: Settings, limit: int = _EXCERPT) -> tuple[str, str]:
    """The newest uploaded file name and a short quote. Contact lines are left out."""
    folder = Path(settings.profile_dir) / "uploads"
    if not folder.is_dir():
        return "", ""
    files = [path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in _TEXT_SUFFIXES]
    if not files:
        return "", ""
    # הקובץ האחרון הוא זה שהמשתמש מצביע עליו ב«חפש» או ב«לפי הקוח»
    latest = max(files, key=lambda path: path.stat().st_mtime)
    try:
        text = _without_contacts(latest.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return "", ""
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return latest.name, text


def role_from_excerpt(text: str) -> str:
    """A job title written in the file. Empty when the file does not name one."""
    cleaned = _without_contacts(text)
    found = _ROLE.search(cleaned)
    # בלי תפקיד נשארות המילים הראשונות, כדי שהחיפוש לא יישאל שוב
    chosen = found.group(0) if found else " ".join(cleaned.split()[:12])
    return " ".join(chosen.split())[:120]


def _without_contacts(text: str) -> str:
    """Drop addresses, numbers, and links. The title and the stack stay."""
    cleaned = _EMAIL.sub(" ", text)
    cleaned = _URL.sub(" ", cleaned)
    cleaned = _PHONE.sub(" ", cleaned)
    folded = cleaned
    for label in _CONTACT_LABELS:
        folded = re.sub(re.escape(label), " ", folded, flags=re.IGNORECASE)
    return " ".join(folded.split())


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
