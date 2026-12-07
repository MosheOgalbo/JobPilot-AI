"""Real stdio MCP. Postgres must be up; the job board is the local fixture set."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.schema import apply_schema
from app.db.session import connection
from app.mcp.approval_token import issue_approval
from app.mcp.client import describe, load_tools
from app.settings import get_settings
from app.tools.gmail_drafts import write_key

pytestmark = pytest.mark.integration


def _outcomes(run_id: str) -> list[str]:
    """Audit outcomes for one run, in insert order."""
    with connection() as conn:
        rows = conn.execute(
            text("SELECT outcome FROM audit_log WHERE run_id = :run_id ORDER BY id"),
            {"run_id": run_id},
        ).scalars()
        return [str(item) for item in rows]


async def _call(tool: object, args: dict[str, str]) -> str:
    """Invoke a tool. A refusal comes back as text."""
    try:
        result = await tool.ainvoke(args)  # type: ignore[attr-defined]
    except Exception as exc:
        return f"ERROR {type(exc).__name__}: {exc}"
    return str(result)


def test_stdio_read_is_free_and_write_is_gated_once() -> None:
    """A fixture read works. A draft without approval is refused; the same draft is stored once."""
    try:
        with connection() as conn:
            apply_schema(conn)
    except OperationalError as exc:
        pytest.skip(f"postgres is not reachable: {type(exc).__name__}")

    settings = get_settings()
    run_id = f"phase4-{uuid.uuid4()}"
    subject = f"Fixture draft {run_id}"
    body = "Hello. This fixture draft must not be sent."
    args = {"subject": subject, "body": body, "to": ""}
    path = Path(settings.drafts_dir) / f"{write_key('gmail_create_draft', subject, body, '')}.json"

    async def scenario() -> tuple[list[tuple[str, str]], str, str, str]:
        loaded = await load_tools(settings)
        draft = next(tool for tool in loaded.write if tool.name == "gmail_create_draft")
        listed = next(tool for tool in loaded.read if tool.name == "greenhouse_list_jobs")
        jobs = await _call(listed, {"board_token": "northwind"})
        refused = await _call(draft, {**args, "run_id": run_id, "thread_id": "thread-phase4"})
        token = issue_approval("gmail_create_draft", args, thread_id="thread-phase4")
        created = await _call(draft, {**args, "approval_id": token, "run_id": run_id, "thread_id": "thread-phase4"})
        again = issue_approval("gmail_create_draft", args, thread_id="thread-phase4")
        duplicate = await _call(draft, {**args, "approval_id": again, "run_id": run_id, "thread_id": "thread-phase4"})
        return describe(loaded), jobs, refused, created, duplicate

    try:
        classes, jobs, refused, created, duplicate = asyncio.run(scenario())
    finally:
        path.unlink(missing_ok=True)

    assert ("greenhouse_list_jobs", "read") in classes
    assert ("gmail_create_draft", "write") in classes
    assert not any("send" in name for name, _kind in classes)
    assert "Backend engineer" in jobs
    assert "refused" in refused
    assert "draft created" in created
    assert "already done" in duplicate
    assert _outcomes(run_id) == ["refused", "executed", "duplicate"]
