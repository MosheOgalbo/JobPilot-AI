"""The critic's verdict. A failed report stops the draft from being offered as approved."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CriticReport(BaseModel):
    """What the critic found. Unsupported claims are listed, not rewritten into facts."""

    passed: bool
    # אישור המשתמש אינו בדיקת ראיות. רק צומת ההסלמה בקוד מדליק את הדגל
    user_accepted: bool = False
    issues: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
