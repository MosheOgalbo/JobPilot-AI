"""WRITE MCP tools. Each one checks a signed approval before it changes anything."""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp.exceptions import ToolError

from app.db.session import connection
from app.db.tracker import Application, insert_application
from app.mcp.approval_token import (
    PostgresApprovalStore,
    audit_write,
    verify_and_consume_approval,
)
from app.mcp.server import mcp
from app.schemas.outreach_draft import OutreachDraft
from app.settings import get_settings
from app.tools.faults import next_fault
from app.tools.gmail_drafts import save_gmail_draft, save_outreach_draft, write_key

_STATUSES = frozenset(
    {"shortlisted", "draft_created", "applied_manually", "interview", "rejected", "offer"}
)


def _finish(
    *,
    tool_name: str,
    outcome: str,
    message: str,
    args: dict[str, Any],
    approval_id: str,
    run_id: str,
    thread_id: str,
    confirm_timeout: bool,
) -> str:
    """Audit the write, then surface a timeout that happened after the data was stored."""
    audit_write(
        PostgresApprovalStore(),
        tool_name=tool_name,
        outcome=outcome,
        args=args,
        approval_id=approval_id,
        run_id=run_id or None,
        thread_id=thread_id or None,
        reason=message,
    )
    if confirm_timeout:
        raise TimeoutError(f"{tool_name} did not confirm the write")
    return message


@mcp.tool
def gmail_create_draft(
    subject: Annotated[str, "Draft subject"],
    body: Annotated[str, "Draft body"],
    approval_id: Annotated[str, "Signed approval token"] = "",
    thread_id: Annotated[str, "Conversation id"] = "",
    run_id: Annotated[str, "Run id copied into the audit row"] = "",
    to: Annotated[str, "Optional recipient. The draft is not sent."] = "",
) -> str:
    """WRITE: create a draft. A missing or reused approval is refused."""
    args = {"subject": subject, "body": body, "to": to, "thread_id": thread_id, "run_id": run_id}
    granted = verify_and_consume_approval(
        approval_id,
        "gmail_create_draft",
        args,
        run_id=run_id or None,
        thread_id=thread_id or None,
    )
    try:
        result = save_gmail_draft(subject=subject, body=body, to=to, settings=get_settings())
    except TimeoutError:
        _finish(
            tool_name="gmail_create_draft",
            outcome="failed",
            message="gmail_create_draft failed",
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise
    if result.outcome == "failed":
        _finish(
            tool_name="gmail_create_draft",
            outcome="failed",
            message=result.message,
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise ToolError(f"refused: {result.message}")
    return _finish(
        tool_name="gmail_create_draft",
        outcome=result.outcome,
        message=result.message,
        args=args,
        approval_id=granted,
        run_id=run_id,
        thread_id=thread_id,
        confirm_timeout=result.confirm_timeout,
    )


@mcp.tool
def tracker_upsert(
    job_id: Annotated[str, "Opening id"],
    company: Annotated[str, "Company name"],
    title: Annotated[str, "Job title"],
    status: Annotated[str, "shortlisted, draft_created, applied_manually, interview, rejected, or offer"],
    approval_id: Annotated[str, "Signed approval token"] = "",
    thread_id: Annotated[str, "Conversation id"] = "",
    run_id: Annotated[str, "Run id copied into the audit row"] = "",
    draft_ref: Annotated[str, "Optional draft id"] = "",
) -> str:
    """WRITE: insert a tracker row once. The same key does not create a second row."""
    args = {
        "job_id": job_id,
        "company": company,
        "title": title,
        "status": status,
        "draft_ref": draft_ref,
        "thread_id": thread_id,
        "run_id": run_id,
    }
    granted = verify_and_consume_approval(
        approval_id,
        "tracker_upsert",
        args,
        run_id=run_id or None,
        thread_id=thread_id or None,
    )
    if status not in _STATUSES:
        _finish(
            tool_name="tracker_upsert",
            outcome="failed",
            message="tracker_upsert failed",
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise ToolError("refused: tracker status is not allowed")
    fault = next_fault("tracker_upsert")
    if fault == "timeout":
        _finish(
            tool_name="tracker_upsert",
            outcome="failed",
            message="tracker_upsert failed",
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise TimeoutError("tracker_upsert did not answer in time")
    key = write_key("tracker_upsert", job_id, company, title, status, draft_ref)
    try:
        with connection() as conn:
            inserted = insert_application(
                conn,
                Application(
                    job_id=job_id,
                    company=company,
                    title=title,
                    status=status,
                    idempotency_key=key,
                    draft_ref=draft_ref or None,
                ),
            )
    except Exception:
        _finish(
            tool_name="tracker_upsert",
            outcome="failed",
            message="tracker_upsert failed",
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise ToolError("refused: tracker_upsert failed") from None
    outcome = "executed" if inserted else "duplicate"
    message = "tracked" if inserted else "already done"
    return _finish(
        tool_name="tracker_upsert",
        outcome=outcome,
        message=message,
        args=args,
        approval_id=granted,
        run_id=run_id,
        thread_id=thread_id,
        confirm_timeout=fault == "timeout_after_write",
    )


@mcp.tool
def outreach_save_draft(
    body: Annotated[str, "Outreach text"],
    source: Annotated[str, "Where the contact came from"],
    approval_id: Annotated[str, "Signed approval token"] = "",
    thread_id: Annotated[str, "Conversation id"] = "",
    run_id: Annotated[str, "Run id copied into the audit row"] = "",
    channel: Annotated[str, "Channel. Only email is stored."] = "email",
) -> str:
    """WRITE: store an outreach draft locally. A missing approval is refused."""
    args = {"body": body, "source": source, "channel": channel, "thread_id": thread_id, "run_id": run_id}
    granted = verify_and_consume_approval(
        approval_id,
        "outreach_save_draft",
        args,
        run_id=run_id or None,
        thread_id=thread_id or None,
    )
    try:
        draft = OutreachDraft(body=body, source=source, channel="email")
    except Exception:
        _finish(
            tool_name="outreach_save_draft",
            outcome="failed",
            message="outreach_save_draft failed",
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise ToolError("refused: outreach draft is incomplete") from None
    try:
        result = save_outreach_draft(
            body=draft.body,
            source=draft.source,
            channel=draft.channel,
            settings=get_settings(),
        )
    except TimeoutError:
        _finish(
            tool_name="outreach_save_draft",
            outcome="failed",
            message="outreach_save_draft failed",
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise
    if result.outcome == "failed":
        _finish(
            tool_name="outreach_save_draft",
            outcome="failed",
            message=result.message,
            args=args,
            approval_id=granted,
            run_id=run_id,
            thread_id=thread_id,
            confirm_timeout=False,
        )
        raise ToolError(f"refused: {result.message}")
    return _finish(
        tool_name="outreach_save_draft",
        outcome=result.outcome,
        message=result.message,
        args=args,
        approval_id=granted,
        run_id=run_id,
        thread_id=thread_id,
        confirm_timeout=result.confirm_timeout,
    )
