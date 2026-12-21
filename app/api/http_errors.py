"""Map application errors to HTTP. The client never sees the exception text."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.deps import error_lang
from app.errors import (
    ApplicationNotFoundError,
    ApprovalPendingError,
    ConfigurationError,
    DocumentRejectedError,
    InvalidDecisionsError,
    InvalidStatusError,
    JobPilotError,
    MemoryNotFoundError,
    NoPendingApprovalError,
    ProviderUnavailableError,
    RateLimitError,
    ThreadNotFoundError,
    UnauthorizedError,
)
from app.i18n.catalog import error_text

# סטטוס וקוד יציב. המשפט מתורגם לפי השפה של הבקשה
ERROR_STATUS: dict[type[JobPilotError], tuple[int, str]] = {
    ThreadNotFoundError: (404, "thread_not_found"),
    ApplicationNotFoundError: (404, "application_not_found"),
    InvalidStatusError: (422, "invalid_status"),
    MemoryNotFoundError: (404, "memory_not_found"),
    ApprovalPendingError: (409, "approval_pending"),
    NoPendingApprovalError: (409, "no_pending_approval"),
    InvalidDecisionsError: (409, "invalid_decisions"),
    ProviderUnavailableError: (503, "provider_unavailable"),
    ConfigurationError: (500, "configuration"),
    RateLimitError: (429, "rate_limited"),
    UnauthorizedError: (401, "unauthorized"),
    DocumentRejectedError: (422, "document"),
}


def error_body(code: str, message: str, *, details: list[str] | None = None) -> dict[str, object]:
    """The only error shape the API returns."""
    body: dict[str, object] = {"code": code, "message": message}
    if details:
        body["details"] = details
    return body


def register_error_handlers(app: FastAPI) -> None:
    """Install the table. Handlers do not read the exception string."""

    @app.exception_handler(JobPilotError)
    async def application_error(request: Request, exc: JobPilotError) -> JSONResponse:
        status, code = ERROR_STATUS.get(type(exc), (500, "internal"))
        # הטקסט מהקטלוג, לא מ-str(exc)
        return JSONResponse(
            content=error_body(code, error_text(code, error_lang(request))),
            status_code=status,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # מיקום וסוג בלבד. הערך שנשלח לא חוזר ללקוח
        details = [f"{list(item.get('loc') or [])}: {item.get('type')}" for item in exc.errors()]
        return JSONResponse(
            status_code=422,
            content=error_body("invalid_request", error_text("validation", error_lang(request)), details=details),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "internal" if exc.status_code >= 500 else "invalid_request"
        message = error_text("internal" if exc.status_code >= 500 else "validation", error_lang(request))
        response = JSONResponse(status_code=exc.status_code, content=error_body(code, message))
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # בלי traceback ללקוח
        return JSONResponse(
            status_code=500,
            content=error_body("internal", error_text("internal", error_lang(request))),
        )
