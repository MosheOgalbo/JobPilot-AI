"""Live chat over Socket.IO. The same service still owns the graph."""

from __future__ import annotations

import hmac
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI
from pydantic import SecretStr, ValidationError

from app.api.deps import rate_limit_key
from app.api.http_errors import ERROR_STATUS
from app.api.rate_limit import TokenBucketLimiter
from app.errors import JobPilotError, UnauthorizedError
from app.i18n.catalog import Lang, error_text
from app.i18n.language import resolve_language
from app.schemas.api import ChatRequest, ResumeRequest
from app.service import JobPilotService, resolve_profile_id
from app.settings import Settings


def attach_live_socket(fastapi_app: FastAPI) -> Any:
    """Register chat and resume on a Socket.IO server that wraps this app."""
    import socketio

    settings = _settings_of(fastapi_app)
    hosts: dict[str, str] = {}
    fastapi_app.state.socket_hosts = hosts
    server = socketio.AsyncServer(
        async_mode="asgi",
        cors_allowed_origins=list(settings.cors_origins) or ["http://127.0.0.1:3000"],
        logger=False,
        engineio_logger=False,
    )

    @server.on("connect")
    async def connect(sid: str, environ: dict[str, Any]) -> None:
        # הכתובת נשמרת ל-rate limit. מזהה מהלקוח לא נכנס לכאן
        hosts[sid] = _client_host(environ)

    @server.on("disconnect")
    async def disconnect(sid: str) -> None:
        hosts.pop(sid, None)

    @server.on("chat")
    async def chat(sid: str, data: dict[str, Any] | None = None) -> None:
        await handle_chat(server, fastapi_app, sid, data or {})

    @server.on("resume")
    async def resume(sid: str, data: dict[str, Any] | None = None) -> None:
        await handle_resume(server, fastapi_app, sid, data or {})

    return server


async def handle_chat(server: Any, fastapi_app: Any, sid: str, data: dict[str, Any]) -> None:
    """One user line. Events are pushed as the graph produces them."""
    service, settings, limiter = _runtime(fastapi_app)
    try:
        key = str(data.get("api_key") or "")
        body = ChatRequest.model_validate(_without_key(data))
    except ValidationError:
        await _emit_code(server, sid, "validation", "he")
        return
    lang = _lang(settings, body.lang, body.message)
    if not _key_ok(settings, key):
        await _emit_code(server, sid, "unauthorized", lang)
        return
    profile = _profile(settings, body.user_id)
    if not limiter.allow(rate_limit_key(settings, _socket_address(fastapi_app, sid))):
        await _emit_code(server, sid, "rate_limited", lang)
        return
    run_id = uuid.uuid4().hex
    try:
        thread_id, payload = await _chat_payload(service, body, lang, profile, run_id)
    except JobPilotError as exc:
        await _emit_error(server, sid, exc, lang)
        return
    # רשימת משרות פתוחה מוצגת שוב בלי להריץ את הגרף מחדש
    if isinstance(payload, dict) and payload.get("reshow"):
        await _relay(
            server,
            sid,
            service.reshow_select(thread_id, lang=lang, run_id=run_id, message=body.message),
        )
        return
    await _relay(server, sid, service.stream(payload, thread_id, lang=lang, run_id=run_id))


async def handle_resume(server: Any, fastapi_app: Any, sid: str, data: dict[str, Any]) -> None:
    """Continue a paused card. The decision is checked before the graph runs."""
    service, settings, limiter = _runtime(fastapi_app)
    thread_id = str(data.get("thread_id") or "")
    try:
        presented = str(data.get("api_key") or "")
        fields = {name: value for name, value in data.items() if name not in {"api_key", "thread_id", "lang"}}
        body = ResumeRequest.model_validate(fields)
    except ValidationError:
        await _emit_code(server, sid, "validation", "he")
        return
    lang = _lang(settings, None, body.decision.value or "")
    if not _key_ok(settings, presented):
        await _emit_code(server, sid, "unauthorized", lang)
        return
    if not limiter.allow(rate_limit_key(settings, _socket_address(fastapi_app, sid))):
        await _emit_code(server, sid, "rate_limited", lang)
        return
    decision = body.decision.model_dump(exclude_none=True)
    try:
        await service.prepare_resume(thread_id, decision)
    except JobPilotError as exc:
        await _emit_error(server, sid, exc, lang)
        return
    run_id = uuid.uuid4().hex
    payload = service.resume_payload(decision)
    await _relay(server, sid, service.stream(payload, thread_id, lang=lang, run_id=run_id))


async def _chat_payload(
    service: JobPilotService,
    body: ChatRequest,
    lang: Lang,
    profile: str,
    run_id: str,
) -> tuple[str, Any]:
    """New search, a spoken answer, or a refine that closes the open card."""
    paused = body.thread_id or ""
    spoken = await service.spoken_resume(paused, body.message) if paused else None
    if spoken is not None and spoken.get("type") == "reshow":
        return paused, {"reshow": True}
    if spoken is not None and spoken.get("refine"):
        await service.release_paused(paused)
        search = str(spoken.get("search") or body.message)
        return paused, service.chat_payload(search, paused, run_id, lang, profile)
    if spoken is not None:
        decision = {key: value for key, value in spoken.items() if key not in {"refine", "search"}}
        return paused, service.resume_payload(decision, body.message)
    thread_id = await service.prepare_chat(body.thread_id)
    return thread_id, service.chat_payload(body.message, thread_id, run_id, lang, profile)


async def _relay(server: Any, sid: str, events: AsyncIterator[dict[str, Any]]) -> None:
    """Push each domain event on its own Socket.IO name."""
    async for item in events:
        name = str(item.get("event") or "message")
        await server.emit(name, item.get("data") or {}, to=sid)


def _runtime(fastapi_app: Any) -> tuple[JobPilotService, Settings, TokenBucketLimiter]:
    """The objects startup stored on the FastAPI app."""
    return fastapi_app.state.service, fastapi_app.state.settings, fastapi_app.state.limiter


def _settings_of(fastapi_app: FastAPI) -> Settings:
    """CORS list at import time. The live object arrives later, in the lifespan."""
    stored = getattr(fastapi_app.state, "settings", None)
    if isinstance(stored, Settings):
        return stored
    from app.settings import get_settings

    return get_settings()


def _without_key(data: dict[str, Any]) -> dict[str, Any]:
    """The schema rejects unknown fields. The key is checked beside the body."""
    return {key: value for key, value in data.items() if key != "api_key"}


def _key_ok(settings: Settings, presented: str) -> bool:
    """True when no key is configured, or the presented value matches."""
    secret: SecretStr | None = settings.api_key
    if secret is None:
        return True
    expected = secret.get_secret_value()
    if not expected or not presented:
        return False
    return hmac.compare_digest(presented.encode(), expected.encode())


def _socket_address(fastapi_app: Any, sid: str) -> str:
    """The address recorded at connect. A direct test call has none and shares ``local``."""
    hosts = getattr(fastapi_app.state, "socket_hosts", None)
    if isinstance(hosts, dict):
        found = hosts.get(sid)
        if isinstance(found, str) and found.strip():
            return found
    return "local"


def _client_host(environ: dict[str, Any]) -> str:
    """The peer from the ASGI scope. A missing client does not become a free bucket."""
    client = environ.get("client")
    if isinstance(client, tuple | list) and client and client[0]:
        return str(client[0])
    return "local"


def _profile(settings: Settings, user_id: str | None) -> str:
    """A locked server has one profile. Otherwise the caller id is used."""
    if settings.api_key is not None:
        return settings.profile_id
    return resolve_profile_id(user_id, settings.profile_id)


def _lang(settings: Settings, explicit: str | None, text: str) -> Lang:
    """The client language wins. Otherwise the message is detected."""
    if explicit in {"he", "en"}:
        return explicit  # type: ignore[return-value]
    return resolve_language(None, text or "x", default=settings.default_language)


async def _emit_error(server: Any, sid: str, exc: JobPilotError, lang: Lang) -> None:
    """The catalog sentence. The exception text stays on the server."""
    _status, code = ERROR_STATUS.get(type(exc), (500, "internal"))
    if isinstance(exc, UnauthorizedError):
        code = "unauthorized"
    await _emit_code(server, sid, code, lang)


async def _emit_code(server: Any, sid: str, code: str, lang: Lang) -> None:
    """One error event. The code is stable and the sentence is translated."""
    await server.emit("error", {"code": code, "message": error_text(code, lang)}, to=sid)
