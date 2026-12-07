"""Apply ``db/init.sql``. The file is idempotent, so a second run changes nothing."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Connection, text

_INIT_SQL = Path(__file__).resolve().parents[2] / "db" / "init.sql"


def apply_schema(conn: Connection) -> None:
    """Create any missing tables. Existing rows stay."""
    # init.sql רץ ב-Docker רק על volume חדש, אז מריצים אותו גם מהאפליקציה
    script = _INIT_SQL.read_text(encoding="utf-8")
    for statement in _statements(script):
        conn.execute(text(statement))


def _statements(script: str) -> list[str]:
    """Split on semicolons and drop comment-only chunks."""
    statements: list[str] = []
    for chunk in script.split(";"):
        lines = [line for line in chunk.splitlines() if not line.strip().startswith("--")]
        statement = "\n".join(lines).strip()
        if statement:
            statements.append(statement)
    return statements
