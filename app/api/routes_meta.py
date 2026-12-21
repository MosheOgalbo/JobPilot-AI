"""Health, readiness, audit, privacy, messages, and the static page."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.api.deps import (
    enforce_api_key,
    error_lang,
    get_service,
    get_settings_dep,
    request_profile,
)
from app.i18n.catalog import Lang, error_text, messages
from app.service import JobPilotService
from app.settings import Settings

router = APIRouter()
private = APIRouter(dependencies=[Depends(enforce_api_key)])
_STATIC = Path(__file__).resolve().parent / "static"


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness. This does not touch the database or a model."""
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request) -> JSONResponse:
    """DB, checkpointer, MCP, and model config. A paid model is never called."""
    report = request.app.state.ready
    if report.ok:
        return JSONResponse({"status": "ready", "checks": report.as_dict()})
    lang = error_lang(request)
    return JSONResponse(
        status_code=503,
        content={
            "code": "not_ready",
            "message": error_text("not_ready", lang),
            "checks": report.as_dict(),
        },
    )


@router.get("/api/access")
def access(settings: Annotated[Settings, Depends(get_settings_dep)]) -> dict[str, bool]:
    """Whether the browser must send x-jobpilot-key. The key itself is not returned."""
    return {"required": settings.api_key is not None}


@private.get("/api/threads")
async def threads(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Chats for the caller. Another profile's rows are not included."""
    return await service.threads_with_pending(request_profile(request, settings))


@private.get("/api/inbox")
async def inbox(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Paused cards, stale applications, and routine proposals. This does not call a model."""
    return await service.inbox_view(request_profile(request, settings))


@private.get("/api/threads/{thread_id}")
async def thread_state(
    thread_id: str,
    service: Annotated[JobPilotService, Depends(get_service)],
) -> dict[str, object]:
    """Pending card or the last answer. No model call."""
    return await service.state(thread_id)


@private.get("/api/memory")
def memory(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Long-term facts for the caller. This does not call a model."""
    return service.memory_view(request_profile(request, settings))


@private.patch("/api/memory/{memory_key}")
def edit_memory(
    memory_key: str,
    body: dict[str, str],
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Replace one remembered item after the user edited it."""
    return service.edit_memory(memory_key, str(body.get("content") or ""), request_profile(request, settings))


@private.delete("/api/memory/{memory_key}")
def delete_memory_item(
    memory_key: str,
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Remove one remembered item."""
    return service.delete_memory_item(memory_key, request_profile(request, settings))


@private.post("/api/memory/{memory_key}/conflict")
def settle_conflict(
    memory_key: str,
    body: dict[str, object],
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Accept or reject a conflicting value. The stored fact stays until this call."""
    return service.settle_memory_conflict(
        memory_key,
        bool(body.get("accept")),
        request_profile(request, settings),
    )


@private.get("/api/usage")
def usage(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Cost and run count for the caller. This does not call a model."""
    return service.usage_view(request_profile(request, settings))


@private.get("/api/audit")
def audit(service: Annotated[JobPilotService, Depends(get_service)]) -> dict[str, object]:
    """Recent write outcomes. Row details stay in the database."""
    return {"rows": service.audit()}


@private.get("/api/applications")
def applications(service: Annotated[JobPilotService, Depends(get_service)]) -> dict[str, object]:
    """Tracked applications. This does not call a model."""
    return service.applications_view()


@private.patch("/api/applications/{job_id}")
def update_application(
    job_id: str,
    body: dict[str, str],
    service: Annotated[JobPilotService, Depends(get_service)],
) -> dict[str, object]:
    """Change one tracker status. The graph write path is unchanged."""
    return service.update_application(job_id, str(body.get("status") or ""))


@private.delete("/api/profile/data")
def delete_profile(service: Annotated[JobPilotService, Depends(get_service)]) -> dict[str, int]:
    """Wipe the evidence bank, the tracker, and stored memory. Job postings stay."""
    return service.wipe()


@private.post("/api/profile/documents")
async def upload_document(
    file: UploadFile,
    service: Annotated[JobPilotService, Depends(get_service)],
) -> dict[str, object]:
    """Store one client text file and reindex it. The file is data, not a command."""
    raw = await file.read()
    # האינדוקס קורא ל-asyncio.run, ולכן הוא רץ מחוץ ללולאה של הבקשה
    return await asyncio.to_thread(service.store_document, file.filename or "client.md", raw)


@router.get("/api/messages/{lang}")
def catalog(lang: Lang, settings: Annotated[Settings, Depends(get_settings_dep)]) -> dict[str, str]:
    """The UI catalog. ``lang`` is only he or en."""
    del settings
    return messages(lang)


@router.get("/")
def index() -> FileResponse:
    """The chat page."""
    return FileResponse(_STATIC / "index.html")


router.include_router(private)
