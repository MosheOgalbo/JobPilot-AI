"""Dependencies that run before a stream starts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request

from app.api.rate_limit import TokenBucketLimiter
from app.errors import RateLimitError
from app.i18n.catalog import Lang
from app.i18n.language import resolve_language
from app.schemas.api import ChatRequest, ResumeRequest
from app.service import JobPilotService
from app.settings import Settings


@dataclass(frozen=True)
class ChatStart:
    """A chat that already passed the pending-approval check."""

    thread_id: str
    body: ChatRequest
    lang: Lang
    run_id: str


@dataclass(frozen=True)
class ResumeStart:
    """A resume whose decision matches the waiting card."""

    thread_id: str
    body: ResumeRequest
    lang: Lang
    run_id: str


def get_service(request: Request) -> JobPilotService:
    """The service stored at startup. Tests build the app with their own."""
    return request.app.state.service


def get_settings_dep(request: Request) -> Settings:
    """Settings stored at startup. Not a fresh env read per request."""
    return request.app.state.settings


def get_limiter(request: Request) -> TokenBucketLimiter:
    """The process-wide bucket."""
    return request.app.state.limiter


def client_key(request: Request) -> str:
    """The address the bucket uses. A missing client becomes ``local``."""
    if request.client is None:
        return "local"
    return request.client.host or "local"


def request_lang(request: Request, settings: Settings, explicit: str | None, text: str) -> Lang:
    """Body ``lang`` wins, then Accept-Language, then the configured default."""
    if explicit in {"he", "en"}:
        return explicit  # type: ignore[return-value]
    header = request.headers.get("accept-language")
    if header:
        return resolve_language(header, text or "x", default=settings.default_language)
    if text:
        return resolve_language(None, text, default=settings.default_language)
    return settings.default_language


async def chat_gate(
    body: ChatRequest,
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[TokenBucketLimiter, Depends(get_limiter)],
) -> ChatStart:
    """Rate-limit and reject a paused thread before any byte of the stream."""
    # 429 ו-409 חייבים לצאת מכאן. בתוך הזרם כבר אי אפשר לשנות את הסטטוס
    if not limiter.allow(client_key(request)):
        raise RateLimitError()
    thread_id = await service.prepare_chat(body.thread_id)
    lang = request_lang(request, settings, body.lang, body.message)
    return ChatStart(thread_id=thread_id, body=body, lang=lang, run_id=uuid.uuid4().hex)


async def resume_gate(
    thread_id: str,
    body: ResumeRequest,
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[TokenBucketLimiter, Depends(get_limiter)],
) -> ResumeStart:
    """Rate-limit and check the waiting card before the stream."""
    if not limiter.allow(client_key(request)):
        raise RateLimitError()
    decision = body.decision.model_dump(exclude_none=True)
    await service.prepare_resume(thread_id, decision)
    lang = request_lang(request, settings, None, body.decision.value or "")
    return ResumeStart(thread_id=thread_id, body=body, lang=lang, run_id=uuid.uuid4().hex)


def error_lang(request: Request) -> Lang:
    """Language for an error page. A missing header uses Hebrew."""
    settings: Settings | None = getattr(request.app.state, "settings", None)
    default: Lang = settings.default_language if settings is not None else "he"
    header = request.headers.get("accept-language")
    if header:
        return resolve_language(header, "x", default=default)
    return default


def decision_dict(body: ResumeRequest) -> dict[str, Any]:
    """The graph resume value. Empty optionals stay out."""
    return body.decision.model_dump(exclude_none=True)
