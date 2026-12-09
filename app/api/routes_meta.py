"""Health, readiness, audit, privacy, messages, and the static page."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.api.deps import error_lang, get_service, get_settings_dep, request_profile, require_api_key
from app.i18n.catalog import Lang, error_text, messages
from app.service import JobPilotService
from app.settings import Settings

router = APIRouter()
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


@router.get("/api/threads/{thread_id}")
async def thread_state(
    thread_id: str,
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Pending card or the last answer. No model call."""
    require_api_key(request, settings)
    return await service.state(thread_id)


@router.get("/api/memory")
def memory(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Long-term facts for the caller. This does not call a model."""
    require_api_key(request, settings)
    return service.memory_view(request_profile(request, settings))


@router.get("/api/usage")
def usage(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Cost and run count for the caller. This does not call a model."""
    require_api_key(request, settings)
    return service.usage_view(request_profile(request, settings))


@router.get("/api/audit")
def audit(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Recent write outcomes. Row details stay in the database."""
    require_api_key(request, settings)
    return {"rows": service.audit()}


@router.delete("/api/profile/data")
def delete_profile(
    request: Request,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, int]:
    """Wipe the evidence bank, the tracker, and stored memory. Job postings stay."""
    require_api_key(request, settings)
    return service.wipe()


@router.post("/api/profile/documents")
async def upload_document(
    request: Request,
    file: UploadFile,
    service: Annotated[JobPilotService, Depends(get_service)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> dict[str, object]:
    """Store one client text file and reindex it. The file is data, not a command."""
    require_api_key(request, settings)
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
