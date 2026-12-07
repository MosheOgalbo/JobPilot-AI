"""SQLite checkpoints. A new connection to the same file resumes the thread."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver


@asynccontextmanager
async def open_checkpointer(path: str) -> AsyncIterator[AsyncSqliteSaver]:
    """Open the checkpoint file. The caller closes it by leaving the context."""
    # התיקייה נוצרת כאן כדי שהרצה ראשונה לא תיכשל על נתיב חסר
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(target)) as saver:
        yield saver
