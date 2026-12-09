"""Local drafts, and a Gmail draft when that mode is configured. Nothing is sent."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Literal

from app.settings import Settings
from app.tools.faults import next_fault

Outcome = Literal["executed", "duplicate", "failed"]


@dataclass(frozen=True)
class DraftResult:
    """What a draft write did. ``confirm_timeout`` means the file exists but confirmation did not."""

    outcome: Outcome
    message: str
    confirm_timeout: bool = False


def write_key(tool_name: str, *parts: str) -> str:
    """Stable key for one write. The same parts never create a second draft."""
    # אותו תוכן תמיד נותן אותו מפתח, בלי תלות בסדר הריצה
    digest = hashlib.sha256(f"{tool_name}|{'|'.join(parts)}".encode()).hexdigest()
    return digest


def save_gmail_draft(
    *,
    subject: str,
    body: str,
    settings: Settings,
    to: str = "",
) -> DraftResult:
    """Create one draft file, or say it already exists. Gmail auth failure falls back to the file."""
    key = write_key("gmail_create_draft", subject, body, to)
    return _save(
        tool_name="gmail_create_draft",
        key=key,
        payload={"subject": subject, "body": body, "to": to},
        settings=settings,
        gmail=True,
    )


def save_outreach_draft(
    *,
    body: str,
    source: str,
    settings: Settings,
    channel: str = "email",
) -> DraftResult:
    """Store an outreach draft on disk. The same text is not written twice."""
    key = write_key("outreach_save_draft", body, source, channel)
    return _save(
        tool_name="outreach_save_draft",
        key=key,
        payload={"body": body, "source": source, "channel": channel},
        settings=settings,
        gmail=False,
    )


def _save(
    *,
    tool_name: str,
    key: str,
    payload: dict[str, str],
    settings: Settings,
    gmail: bool,
) -> DraftResult:
    """Write the JSON file once. A planned timeout after the write leaves the file in place."""
    path = Path(settings.drafts_dir) / f"{key}.json"
    if path.is_file():
        return DraftResult("duplicate", "already done")
    fault = next_fault(tool_name)
    if fault == "timeout":
        raise TimeoutError(f"{tool_name} did not answer in time")
    if fault == "unavailable":
        return DraftResult("failed", f"{tool_name} failed")
    path.parent.mkdir(parents=True, exist_ok=True)
    where = "local"
    gmail_unavailable = False
    if gmail and settings.gmail_mode == "gmail_api":
        try:
            _gmail_api_draft(settings, payload)
            where = "gmail"
        except (OSError, ImportError, RuntimeError, ValueError):
            # הספרייה או ההרשאות חסרות. הקובץ נשמר, וההודעה לא מעמידה פנים שנוצרה טיוטת Gmail
            where = "local"
            gmail_unavailable = True
    path.write_text(json.dumps({"tool": tool_name, **payload}, ensure_ascii=False), encoding="utf-8")
    if gmail_unavailable:
        message = "draft saved locally; Gmail API was not used"
    else:
        message = f"draft created ({where}, not sent)"
    if fault == "timeout_after_write":
        return DraftResult("executed", message, confirm_timeout=True)
    return DraftResult("executed", message)


def _gmail_api_draft(settings: Settings, payload: dict[str, str]) -> None:
    """Create a Gmail draft through drafts.create."""
    # בלי קובץ הרשאות אין מה לנסות מול Gmail
    credentials_path = Path(settings.gmail_credentials_path)
    token_path = Path(settings.gmail_token_path)
    if not credentials_path.is_file() or not token_path.is_file():
        raise OSError("gmail credentials are missing")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    credentials = Credentials.from_authorized_user_file(str(token_path))
    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    message = EmailMessage()
    message["Subject"] = payload.get("subject", "")
    if payload.get("to"):
        message["To"] = payload["to"]
    message.set_content(payload.get("body", ""))
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    service.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
