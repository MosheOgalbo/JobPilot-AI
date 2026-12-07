"""Signed, expiring, single-use approval tokens bound to the exact tool arguments.

Issued by the graph's approval node AFTER the user clicks approve; verified by the MCP server
before any WRITE tool acts. Standard-library only (hmac + hashlib).

Sources: Python docs https://docs.python.org/3/library/hmac.html ; idea from the design doc §12
("WRITE tools require an approval_id created only in the HITL node") and course app/tools.py (idempotency).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid
from typing import Any

# סוד לחתימה; בפרויקט: APPROVAL_SECRET מתוך .env (לפחות 32 תווים)
DEMO_SECRET = "demo-secret-change-me-32-chars-minimum!!"


def _secret() -> bytes:
    """Read the signing secret from the environment (demo default for the examples only)."""
    # קוראים את הסוד ממשתנה סביבה, עם ברירת מחדל לדמו בלבד
    return os.environ.get("APPROVAL_SECRET", DEMO_SECRET).encode()


def args_hash(tool: str, args: dict[str, Any]) -> str:
    """Canonical hash of tool name + arguments (sorted JSON) - an edit changes the hash."""
    # JSON ממוין כדי שאותם ארגומנטים יתנו תמיד אותו hash
    canonical = json.dumps({"tool": tool, "args": args}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def issue_approval(tool: str, args: dict[str, Any], ttl_seconds: int = 300) -> str:
    """Create `id.expiry.signature` for exactly this tool call."""
    # מזהה ייחודי לאישור (מאפשר שימוש חד-פעמי)
    approval_id = uuid.uuid4().hex
    # זמן תפוגה
    expires = int(time.time()) + ttl_seconds
    # חותמים על מזהה + תפוגה + hash הארגומנטים
    payload = f"{approval_id}.{expires}.{args_hash(tool, args)}"
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{approval_id}.{expires}.{sig}"


def verify_approval(token: str, tool: str, args: dict[str, Any], used: set[str]) -> str | None:
    """Return None if valid (and mark it used), else a short reason. Constant-time signature check."""
    try:
        # מפרקים את הטוקן לשלושה חלקים
        approval_id, expires_s, sig = token.split(".")
        expires = int(expires_s)
    except ValueError:
        return "malformed approval_id"
    # מחשבים מחדש את החתימה הצפויה עבור הארגומנטים שהגיעו בפועל
    expected = hmac.new(
        _secret(), f"{approval_id}.{expires}.{args_hash(tool, args)}".encode(), hashlib.sha256
    ).hexdigest()
    # השוואה בזמן קבוע; חתימה שגויה = זיוף או ארגומנטים ששונו
    if not hmac.compare_digest(sig, expected):
        return "signature mismatch (forged or arguments changed)"
    # פג תוקף
    if time.time() > expires:
        return "approval expired"
    # כבר נוצל (שימוש חד-פעמי)
    if approval_id in used:
        return "approval already used"
    # מסמנים כמנוצל; בפרויקט: UPDATE ... WHERE used_at IS NULL בטבלת approvals
    used.add(approval_id)
    return None
