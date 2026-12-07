"""HTTP bodies. ``code`` stays English. ``message`` is filled from i18n later."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    """One user message. ``lang`` wins over detection when the client sends it."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, min_length=1, max_length=100)
    lang: Literal["he", "en"] | None = None
    user_id: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class Decision(BaseModel):
    """What the user chose on a paused card. Extra fields are rejected."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["approve", "edit", "reject", "select", "cancel", "answer"]
    args: dict[str, object] | None = None
    value: str | None = Field(default=None, max_length=4000)
    job_id: str | None = Field(default=None, max_length=100)


class ResumeRequest(BaseModel):
    """Body of POST /api/threads/{id}/resume."""

    model_config = ConfigDict(extra="forbid")

    decision: Decision
    user_id: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class ErrorBody(BaseModel):
    """Every API error uses this shape. The code is stable. The message is translated."""

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    details: list[str] | None = None
