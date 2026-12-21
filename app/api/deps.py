"""Dependencies that run before a stream starts."""

from __future__ import annotations

import hmac
import uuid
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request

from app.api.rate_limit import TokenBucketLimiter
from app.errors import RateLimitError, UnauthorizedError
from app.i18n.catalog import Lang
from app.i18n.language import resolve_language
from app.schemas.api import ChatRequest, ResumeRequest
from app.service import JobPilotService, resolve_profile_id
from app.settings import Settings


@dataclass(frozen=True)
class ChatStart:
    """A chat that already passed the pending-approval check."""

    thread_id: str
    body: ChatRequest
    lang: Lang
    run_id: str
    profile_id: str
    resume_decision: dict[str, Any] | None = None
    reshow_select: bool = False
    search_text: str = ""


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


def rate_limit_key(settings: Settings, address: str) -> str:
    """One bucket for the authenticated profile. Without a key, the address is the bucket."""
    # מזהה שהלקוח שולח בגוף לא פותח דלי חדש. בלי זה כל בקשה עוקפת את התקרה
    if settings.api_key is not None:
        return "principal:" + settings.profile_id
    host = address.strip() or "local"
    return "ip:" + host


def bucket_key(request: Request, settings: Settings) -> str:
    """The HTTP bucket. The client address is taken from the connection, not the body."""
    return rate_limit_key(settings, client_key(request))


def enforce_api_key(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> None:
    """Router dependency so a new private route cannot forget the key."""
    require_api_key(request, settings)


def require_api_key(request: Request, settings: Settings) -> None:
    """When API_KEY is set, every private route must send the same value."""
    if settings.api_key is None:
        return
    expected = settings.api_key.get_secret_value()
    got = request.headers.get("x-jobpilot-key") or ""
    # השוואה באורך קבוע. מפתח חסר או שונה נדחה בלי לגלות את הערך
    if not expected or not hmac.compare_digest(got.encode(), expected.encode()):
        raise UnauthorizedError()


def request_profile(request: Request, settings: Settings, explicit: str | None = None) -> str:
    """Body id, then the header, then the single configured user."""
    # כשהשרת נעול במפתח יש משתמש אחד. המזהה שהלקוח שולח לא בוחר פרופיל
    if settings.api_key is not None:
        return settings.profile_id
    raw = explicit if explicit else request.headers.get("x-jobpilot-user")
    return resolve_profile_id(raw, settings.profile_id)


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
    require_api_key(request, settings)
    profile_id = request_profile(request, settings, body.user_id)
    if not limiter.allow(bucket_key(request, settings)):
        raise RateLimitError()
    paused_id = body.thread_id or ""
    spoken = await service.spoken_resume(paused_id, body.message) if paused_id else None
    resume_decision = None
    reshow_select = False
    search_text = ""
    if spoken is not None and spoken.get("type") == "reshow":
        # הרשימה נשארת. הזרם רק מציג שוב את הכרטיס עם שאלת ההבהרה
        thread_id = paused_id
        reshow_select = True
    elif spoken is not None and spoken.get("refine"):
        # הכרטיס הישן נסגר כאן. הזרם עצמו הוא החיפוש עם האילוץ החדש
        await service.release_paused(paused_id)
        thread_id = paused_id
        search_text = str(spoken.get("search") or "")
    elif spoken is not None:
        thread_id = paused_id
        resume_decision = {key: value for key, value in spoken.items() if key not in {"refine", "search"}}
    else:
        thread_id = await service.prepare_chat(body.thread_id)
    lang = request_lang(request, settings, body.lang, body.message)
    return ChatStart(
        thread_id=thread_id,
        body=body,
        lang=lang,
        run_id=uuid.uuid4().hex,
        profile_id=profile_id,
        resume_decision=resume_decision,
        reshow_select=reshow_select,
        search_text=search_text,
    )


async def resume_gate(
    thread_id: str,
    body: ResumeRequest,
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[TokenBucketLimiter, Depends(get_limiter)],
) -> ResumeStart:
    """Rate-limit and check the waiting card before the stream."""
    require_api_key(request, settings)
    if not limiter.allow(bucket_key(request, settings)):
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
