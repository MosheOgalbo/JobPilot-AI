"""FastAPI application. Routes stay thin; the service owns the conversation."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.http_errors import error_body, register_error_handlers
from app.api.live_socket import attach_live_socket
from app.api.rate_limit import TokenBucketLimiter
from app.api.routes_chat import router as chat_router
from app.api.routes_meta import _STATIC
from app.api.routes_meta import router as meta_router
from app.config_check import require_valid_settings
from app.db.memory import PostgresMemory
from app.db.usage import PostgresUsage
from app.graph.checkpointer import open_checkpointer
from app.i18n.catalog import Lang, error_text
from app.mcp.client import open_mcp
from app.service import JobPilotService, build_runtime_graph, database_reachable, probe_ready
from app.settings import Settings, get_settings

logger = logging.getLogger("jobpilot.api")

# 64KiB מכסה הודעת צ'אט. מסמך מצורף מקבל תקרה נפרדת
_MAX_BODY = 64 * 1024
_MAX_DOCUMENT = 8 * 1024 * 1024
_DOCUMENT_PATH = "/api/profile/documents"
_CSP = (
    "default-src 'self'; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data:; connect-src 'self'"
)
_SECURITY = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"content-security-policy", _CSP.encode()),
)


def create_app(
    *,
    service: JobPilotService | None = None,
    settings: Settings | None = None,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    """Build the app. Tests pass a service so startup does not open MCP or Postgres."""
    # בלי שירות מוזרק קוראים את הסביבה פעם אחת, כולל רשימת CORS
    active = settings if settings is not None else (service.settings if service is not None else get_settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # בדיקות מזריקות שירות. שרת אמיתי בודק תצורה, צ'קפוינט, ו-MCP
        if service is not None:
            app.state.service = service
            app.state.settings = active
            app.state.ready = service.ready
            app.state.limiter = TokenBucketLimiter(active.rate_limit_per_minute, clock)
            yield
            return
        require_valid_settings(active)
        async with open_checkpointer(active.checkpoint_db_path) as saver, open_mcp(active) as loaded:
            graph = build_runtime_graph(active, loaded, saver)
            live = JobPilotService(
                graph,
                settings=active,
                memory=PostgresMemory(active.database_url),
                usage=PostgresUsage(active.database_url),
                ready=probe_ready(
                    active,
                    database=database_reachable(active),
                    checkpointer=True,
                    mcp=bool(loaded.read or loaded.write),
                ),
            )
            app.state.service = live
            app.state.settings = active
            app.state.ready = live.ready
            app.state.limiter = TokenBucketLimiter(active.rate_limit_per_minute, clock)
            yield

    app = FastAPI(title="JobPilot", version="1.0", lifespan=lifespan)
    register_error_handlers(app)
    app.add_middleware(_Guard)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(active.cors_origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )
    app.include_router(meta_router)
    app.include_router(chat_router)
    app.mount("/static", StaticFiles(directory=_STATIC), name="static")
    return app


class _Guard:
    """Reject an oversized body, counted from the stream, and add security headers."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        method = str(scope.get("method") or "GET").upper()
        headers = {name.lower(): value for name, value in scope.get("headers") or []}
        raw_length = headers.get(b"content-length")
        # Content-Length חוסך קריאה. בלי הכותרת, או כשהמספר קטן מהגוף, סופרים בתים
        if raw_length and _too_large(raw_length, path):
            await _reject_large(scope, send)
            return
        incoming = receive
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            body, too_large = await _read_limited(receive, _cap(path))
            if too_large:
                await _reject_large(scope, send)
                return
            incoming = _replay(receive, body)
        started = False

        async def send_with(message: dict[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                merged = list(message.get("headers") or [])
                merged.extend(_SECURITY)
                message = {**message, "headers": merged}
            await send(message)

        try:
            await self.app(scope, incoming, send_with)
        except Exception as exc:
            # תשובה שכבר התחילה לא מוחלפת. אחרת 500 יוצא בלי הכותרות שלנו
            if started:
                raise
            logger.error("unhandled %s", type(exc).__name__)
            await _reject_internal(scope, send)


def _cap(path: str) -> int:
    """Document uploads are larger than a chat message."""
    return _MAX_DOCUMENT if path == _DOCUMENT_PATH else _MAX_BODY


async def _read_limited(receive: Any, cap: int) -> tuple[bytes, bool]:
    """Read the request body up to ``cap``. The second value is true when it overflowed."""
    chunks: list[bytes] = []
    total = 0
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return b"".join(chunks), False
        piece = message.get("body") or b""
        total += len(piece)
        if total > cap:
            return b"", True
        chunks.append(piece)
        if not message.get("more_body", False):
            return b"".join(chunks), False


def _replay(receive: Any, body: bytes) -> Any:
    """Give the app one body message, then any later disconnect."""
    sent = False

    async def inner() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return inner


def _too_large(raw_length: bytes, path: str) -> bool:
    """True when Content-Length is over the cap for this path. A bad number is not oversized."""
    cap = _cap(path)
    try:
        return int(raw_length) > cap
    except ValueError:
        return False


async def _reject_large(scope: dict[str, Any], send: Any) -> None:
    """413 before the route runs. The message is Hebrew unless the header asks for English."""
    lang: Lang = "en" if _wants_english(scope) else "he"
    payload = error_body("request_too_large", error_text("request_too_large", lang))
    body = json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                *_SECURITY,
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _reject_internal(scope: dict[str, Any], send: Any) -> None:
    """500 with the same headers as a normal response. The exception text stays out."""
    lang: Lang = "en" if _wants_english(scope) else "he"
    payload = error_body("internal", error_text("internal", lang))
    body = json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 500,
            "headers": [
                (b"content-type", b"application/json"),
                *_SECURITY,
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _wants_english(scope: dict[str, Any]) -> bool:
    """Look at Accept-Language only. The body is not read."""
    for name, value in scope.get("headers") or []:
        if name.lower() == b"accept-language" and value.lower().startswith(b"en"):
            return True
    return False


def create_asgi() -> Any:
    """FastAPI plus the Socket.IO chat server. Tests keep using :func:`create_app`."""
    import socketio

    fastapi_app = create_app()
    server = attach_live_socket(fastapi_app)
    return socketio.ASGIApp(server, other_asgi_app=fastapi_app)


app = create_asgi()
