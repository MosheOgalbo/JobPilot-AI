"""Split the profile into sections. A role, project, or achievement stays one unit."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

_HEADING = re.compile(r"^#{1,3} +(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class Section:
    """One profile unit before Hebrew normalization."""

    source: str
    doc_type: str
    section: str
    text: str


def load_sections(profile_dir: Path, *, chunk_tokens: int, chunk_overlap: int) -> list[Section]:
    """Read cv, projects, achievements, and the skills matrix."""
    sections: list[Section] = []
    cv = profile_dir / "cv.md"
    if cv.is_file():
        sections.extend(_markdown(cv, "cv.md", "cv", chunk_tokens, chunk_overlap))
    achievements = profile_dir / "achievements.md"
    if achievements.is_file():
        sections.extend(_markdown(achievements, "achievements.md", "achievement", chunk_tokens, chunk_overlap))
    projects = profile_dir / "projects"
    if projects.is_dir():
        for path in sorted(projects.glob("*.md")):
            sections.extend(_markdown(path, f"projects/{path.name}", "project", chunk_tokens, chunk_overlap))
    matrix = profile_dir / "skills_matrix.csv"
    if matrix.is_file():
        sections.extend(_skills(matrix, chunk_tokens, chunk_overlap))
    uploads = profile_dir / "uploads"
    if uploads.is_dir():
        # מסמך שהמשתמש צירף נשאר דאטה. הוא לא מורץ
        for path in sorted(uploads.glob("*.md")):
            sections.extend(_markdown(path, f"uploads/{path.name}", "client", chunk_tokens, chunk_overlap))
        for path in sorted(uploads.glob("*.txt")):
            sections.extend(
                _split(
                    f"uploads/{path.name}",
                    "client",
                    path.stem,
                    path.read_text(encoding="utf-8"),
                    chunk_tokens,
                    chunk_overlap,
                )
            )
    return [item for item in sections if item.text.strip()]


def _markdown(path: Path, source: str, doc_type: str, chunk_tokens: int, chunk_overlap: int) -> list[Section]:
    """One section per heading. A long section is split with overlap."""
    raw = path.read_text(encoding="utf-8")
    matches = list(_HEADING.finditer(raw))
    if not matches:
        return _split(source, doc_type, path.stem, raw, chunk_tokens, chunk_overlap)
    sections: list[Section] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
        body = raw[start:end].strip()
        title = match.group(1).strip()
        sections.extend(_split(f"{source}#{title}", doc_type, title, body, chunk_tokens, chunk_overlap))
    return sections


def _skills(path: Path, chunk_tokens: int, chunk_overlap: int) -> list[Section]:
    """Turn each matrix row into a short line, then split only if the file is long."""
    lines: list[str] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            skill = (row.get("skill") or "").strip()
            level = (row.get("level") or "").strip()
            if skill:
                lines.append(f"{skill} {level}".strip())
    return _split("skills_matrix.csv", "skills", "skills", "\n".join(lines), chunk_tokens, chunk_overlap)


def _split(source: str, doc_type: str, section: str, text: str, chunk_tokens: int, chunk_overlap: int) -> list[Section]:
    """Keep a short unit whole. Split a long one on paragraph boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    # יחידה קצרה נשארת שלמה. רק טקסט ארוך נחתך עם חפיפה.
    if len(cleaned) <= chunk_tokens:
        return [Section(source=source, doc_type=doc_type, section=section, text=cleaned)]
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_tokens, chunk_overlap=chunk_overlap)
    return [
        Section(source=f"{source}#{index}", doc_type=doc_type, section=section, text=part.strip())
        for index, part in enumerate(splitter.split_text(cleaned), start=1)
        if part.strip()
    ]
