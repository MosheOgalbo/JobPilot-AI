"""The only path that may call a WRITE tool. The interrupt happens before the token."""

from __future__ import annotations

import json
from typing import Any

from langgraph.types import interrupt
from pydantic import ValidationError

from app.db.audit import AuditEvent
from app.graph.nodes.common import deps, language_of
from app.graph.state import JobPilotState
from app.guardrails.pii import redact_pii
from app.i18n.catalog import Lang, approval_label, t
from app.mcp.approval_token import business_args, issue_approval
from app.schemas.outreach_draft import OutreachDraft
from app.tools.job_email import clean_email

_TRACKER_STATUS = frozenset({"shortlisted", "draft_created", "applied_manually", "interview", "rejected", "offer"})


def build_preview(tool_name: str, args: dict[str, Any], lang: str) -> dict[str, Any]:
    """A readable card. The hash later covers these business arguments only."""
    chosen: Lang = "he" if lang == "he" else "en"
    return {
        "tool": tool_name,
        "label": approval_label(tool_name, chosen),
        "args": business_args(args),
    }


def validate_edited_args(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Check an edit on the server. The card is not trusted."""
    if tool_name == "gmail_create_draft":
        subject = str(args.get("subject") or "").strip()
        body = str(args.get("body") or "").strip()
        if len(subject) < 3 or len(body) < 10:
            raise ValueError("edited draft is too short")
        recipient = str(args.get("to") or "").strip()
        if recipient and not clean_email(recipient):
            raise ValueError("edited recipient is not an email")
        return {"subject": subject, "body": body, "to": recipient}
    if tool_name == "tracker_upsert":
        status = str(args.get("status") or "")
        if status not in _TRACKER_STATUS:
            raise ValueError("tracker status is not allowed")
        return {
            "job_id": str(args.get("job_id") or ""),
            "company": str(args.get("company") or ""),
            "title": str(args.get("title") or ""),
            "status": status,
            "draft_ref": str(args.get("draft_ref") or ""),
        }
    if tool_name == "outreach_save_draft":
        draft = OutreachDraft(body=str(args.get("body") or ""), source=str(args.get("source") or ""))
        return {"body": draft.body, "source": draft.source, "channel": "email"}
    raise ValueError(f"unknown write tool {tool_name}")


async def approved_write_call(
    state: JobPilotState,
    tool_name: str,
    args: dict[str, Any],
    *,
    kind: str,
    decision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pause for the user when no decision was given, then write at most once."""
    lang = language_of(state)
    # התצוגה נבנית בלי כתיבה. אחרי resume הצומת רץ שוב והשורה הזו רצה שוב
    preview = build_preview(tool_name, args, lang)
    if decision is None:
        decision = interrupt(
            {
                "type": kind,
                "tool": tool_name,
                "args": preview["args"],
                "preview": preview,
                "allowed_decisions": ["approve", "edit", "reject"],
            }
        )
    if not isinstance(decision, dict) or decision.get("type") == "reject":
        _audit(state, tool_name, args, "refused", None, "rejected")
        return {"tool": tool_name, "status": "rejected"}
    final_args = args
    if decision.get("type") == "edit":
        edited = _edited_for(tool_name, decision)
        # None משאיר את הארגומנטים המקוריים. עריכת המייל לא נמרחת על המעקב
        if edited is not None:
            try:
                final_args = validate_edited_args(tool_name, edited)
                # עריכת נושא וגוף לא מוחקת נמען שהמשתמש כבר ראה בכרטיס
                if tool_name == "gmail_create_draft" and "to" not in edited:
                    final_args["to"] = str(args.get("to") or "")
            except (ValidationError, ValueError):
                _audit(state, tool_name, args, "refused", None, "edit failed validation")
                return {"tool": tool_name, "status": "rejected"}
    elif decision.get("type") != "approve":
        _audit(state, tool_name, args, "refused", None, "unknown decision")
        return {"tool": tool_name, "status": "rejected"}
    token = issue_approval(
        tool_name,
        final_args,
        thread_id=str(state.get("thread_id") or "local"),
        decision=str(decision["type"]),
        secret=deps().approval_secret,
        store=deps().approval_store(),
        settings=deps().settings,
    )
    tool = deps().writes[tool_name]
    payload = {
        **final_args,
        "approval_id": token,
        "thread_id": str(state.get("thread_id") or ""),
        "run_id": str(state.get("run_id") or ""),
    }
    result = await tool.ainvoke(payload)
    return {"tool": tool_name, "status": "executed", "result": str(result)}


def _edited_for(tool_name: str, decision: dict[str, Any]) -> dict[str, Any] | None:
    """Args for this tool only. None keeps the original payload."""
    raw = decision.get("args")
    if not isinstance(raw, dict):
        return None
    nested = raw.get(tool_name)
    if isinstance(nested, dict):
        return nested
    # המסך שולח נושא וגוף בלי שם כלי. זה שייך לטיוטת המייל, לא למעקב
    if tool_name == "gmail_create_draft" and ("subject" in raw or "body" in raw):
        return raw
    return None


def _audit(
    state: JobPilotState,
    tool_name: str,
    args: dict[str, Any],
    outcome: str,
    approval_id: str | None,
    reason: str,
) -> None:
    """Record a refusal. Arguments are redacted before they are stored."""
    blob = json.dumps(business_args(args), ensure_ascii=False, default=str)
    deps().approval_store().audit(
        AuditEvent(
            tool_name=tool_name,
            outcome=outcome,
            detail={"reason": reason, "args": redact_pii(blob)},
            run_id=str(state.get("run_id") or "") or None,
            thread_id=str(state.get("thread_id") or "") or None,
            approval_id=approval_id,
        )
    )


def rejection_answer(state: JobPilotState) -> str:
    """The user-facing line when every write on the card was refused."""
    return t("approval.rejected", language_of(state))
