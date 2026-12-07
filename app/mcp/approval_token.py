"""Signed, expiring, single-use approvals bound to the exact write arguments."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from fastmcp.exceptions import ToolError

from app.db.approvals import Approval, consume_approval, insert_approval
from app.db.audit import AuditEvent, append_audit
from app.db.session import connection
from app.guardrails.pii import redact_pii
from app.settings import Settings, get_settings

_META = frozenset({"approval_id", "thread_id", "run_id"})


def business_args(args: dict[str, Any]) -> dict[str, Any]:
    """Drop transport fields so the hash covers only what the user approved."""
    return {key: value for key, value in args.items() if key not in _META}


def args_hash(tool_name: str, args: dict[str, Any]) -> str:
    """Canonical hash of the tool plus its business arguments."""
    # JSON ממוין: אותו תוכן תמיד נותן אותו hash
    canonical = json.dumps(
        {"tool": tool_name, "args": business_args(args)},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class ApprovalStore(Protocol):
    """Where an approval row and its audit line are stored."""

    def issue(self, row: Approval) -> None:
        """Store a new approval."""

    def consume(self, approval_id: str, tool_name: str, args_hash: str) -> str | None:
        """Consume one approval. Return a reason when it cannot be used."""

    def audit(self, event: AuditEvent) -> None:
        """Append one redacted audit row."""


@dataclass
class MemoryApprovalStore:
    """In-memory stand-in for unit tests. Production uses Postgres."""

    rows: dict[str, Approval] = field(default_factory=dict)
    used: set[str] = field(default_factory=set)
    events: list[AuditEvent] = field(default_factory=list)

    def issue(self, row: Approval) -> None:
        """Store the row. A repeated id is ignored."""
        self.rows.setdefault(row.approval_id, row)

    def consume(self, approval_id: str, tool_name: str, digest: str) -> str | None:
        """Apply the same checks as the SQL update, without a database."""
        row = self.rows.get(approval_id)
        if row is None:
            return "approval not found"
        if approval_id in self.used:
            return "approval already used"
        if row.decision not in ("approve", "edit"):
            return "approval decision is not approve or edit"
        if row.expires_at <= datetime.now(UTC):
            return "approval expired"
        if row.tool_name != tool_name or row.args_hash != digest:
            return "arguments do not match the approval"
        self.used.add(approval_id)
        return None

    def audit(self, event: AuditEvent) -> None:
        """Keep the event on the store so a test can read it."""
        self.events.append(event)


class PostgresApprovalStore:
    """Approvals and audit rows in the pilot database."""

    def issue(self, row: Approval) -> None:
        """Insert the decision. The URL is not logged."""
        with connection() as conn:
            insert_approval(conn, row)

    def consume(self, approval_id: str, tool_name: str, digest: str) -> str | None:
        """Atomic single use: the update matches only a still-unused row."""
        with connection() as conn:
            return consume_approval(conn, approval_id, tool_name, digest)

    def audit(self, event: AuditEvent) -> None:
        """Append the row. ``detail`` is already redacted by the caller."""
        with connection() as conn:
            append_audit(conn, event)


def issue_approval(
    tool_name: str,
    args: dict[str, Any],
    *,
    thread_id: str = "local",
    decision: str = "approve",
    ttl_seconds: int | None = None,
    secret: str | None = None,
    store: ApprovalStore | None = None,
    settings: Settings | None = None,
) -> str:
    """Sign one approval and store it. The return value is the token, not the secret."""
    chosen_settings = settings or get_settings()
    signing = secret if secret is not None else _secret(chosen_settings)
    ttl = chosen_settings.approval_ttl_seconds if ttl_seconds is None else ttl_seconds
    approval_id = str(uuid.uuid4())
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
    expires_unix = int(expires_at.timestamp())
    digest = args_hash(tool_name, args)
    token = _token(approval_id, expires_unix, digest, signing)
    chosen = store or PostgresApprovalStore()
    chosen.issue(
        Approval(
            approval_id=approval_id,
            thread_id=thread_id,
            tool_name=tool_name,
            args_hash=digest,
            decision=decision,
            expires_at=expires_at,
        )
    )
    return token


def verify_and_consume_approval(
    approval_id: str,
    tool_name: str,
    args: dict[str, Any],
    *,
    run_id: str | None = None,
    thread_id: str | None = None,
    secret: str | None = None,
    store: ApprovalStore | None = None,
    settings: Settings | None = None,
) -> str:
    """Check the token and consume it. Refusal raises ``ToolError`` and writes an audit row."""
    chosen_settings = settings or get_settings()
    signing = secret if secret is not None else _secret(chosen_settings)
    chosen = store or PostgresApprovalStore()
    parsed, reason = _parse(approval_id, tool_name, args, signing)
    if reason is not None or parsed is None:
        _refuse(chosen, tool_name, args, None, reason or "malformed approval_id", run_id, thread_id)
        raise ToolError(f"refused: {reason or 'malformed approval_id'}")
    token_id, _expires, _digest = parsed
    consume_reason = chosen.consume(token_id, tool_name, args_hash(tool_name, args))
    if consume_reason is not None:
        _refuse(chosen, tool_name, args, token_id, consume_reason, run_id, thread_id)
        raise ToolError(f"refused: {consume_reason}")
    return token_id


def _parse(
    token: str,
    tool_name: str,
    args: dict[str, Any],
    secret: str,
) -> tuple[tuple[str, int, str] | None, str | None]:
    """Return the token parts, or a refusal reason. The signature check is constant-time."""
    try:
        approval_id, expires_s, signature = token.rsplit(".", 2)
        expires = int(expires_s)
        uuid.UUID(approval_id)
    except ValueError:
        return None, "malformed approval_id"
    digest = args_hash(tool_name, args)
    expected = _signature(approval_id, expires, digest, secret)
    if not hmac.compare_digest(signature, expected):
        return None, "signature mismatch (forged or arguments changed)"
    if time_now() > expires:
        return None, "approval expired"
    return (approval_id, expires, digest), None


def time_now() -> int:
    """Unix time. Tests can monkeypatch this."""
    return int(datetime.now(UTC).timestamp())


def _token(approval_id: str, expires: int, digest: str, secret: str) -> str:
    """Build ``id.expiry.signature``."""
    return f"{approval_id}.{expires}.{_signature(approval_id, expires, digest, secret)}"


def _signature(approval_id: str, expires: int, digest: str, secret: str) -> str:
    """HMAC of the id, the expiry, and the argument hash."""
    payload = f"{approval_id}.{expires}.{digest}".encode()
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def _secret(settings: Settings) -> str:
    """Read the signing secret. A missing secret cannot approve anything."""
    if settings.approval_secret is None:
        raise ToolError("refused: approval is not configured")
    return settings.approval_secret.get_secret_value()


def _refuse(
    store: ApprovalStore,
    tool_name: str,
    args: dict[str, Any],
    approval_id: str | None,
    reason: str,
    run_id: str | None,
    thread_id: str | None,
) -> None:
    """Audit a refused write. The detail is passed through PII redaction."""
    store.audit(
        AuditEvent(
            tool_name=tool_name,
            outcome="refused",
            detail=_detail(reason, args),
            run_id=run_id,
            thread_id=thread_id,
            approval_id=approval_id,
        )
    )


def audit_write(
    store: ApprovalStore,
    *,
    tool_name: str,
    outcome: str,
    args: dict[str, Any],
    approval_id: str | None,
    run_id: str | None,
    thread_id: str | None,
    reason: str,
) -> None:
    """Audit an executed, duplicate, or failed write."""
    store.audit(
        AuditEvent(
            tool_name=tool_name,
            outcome=outcome,
            detail=_detail(reason, args),
            run_id=run_id,
            thread_id=thread_id,
            approval_id=approval_id,
        )
    )


def _detail(reason: str, args: dict[str, Any]) -> dict[str, object]:
    """A short reason plus redacted arguments. The signing secret is not included."""
    blob = json.dumps(business_args(args), ensure_ascii=False, default=str)
    return {"reason": reason, "args": redact_pii(blob)}
