"""Chat and resume. Both stream, and both are checked before the first byte."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.api.deps import (
    ChatStart,
    ResumeStart,
    chat_gate,
    decision_dict,
    enforce_api_key,
    get_service,
    resume_gate,
)
from app.api.sse import as_sse
from app.service import JobPilotService

router = APIRouter(dependencies=[Depends(enforce_api_key)])


@router.post("/api/chat", response_class=EventSourceResponse)
async def chat(
    start: Annotated[ChatStart, Depends(chat_gate)],
    service: Annotated[JobPilotService, Depends(get_service)],
) -> AsyncIterator[ServerSentEvent]:
    """Start or continue a thread and stream its steps."""
    if start.reshow_select:
        events = service.reshow_select(
            start.thread_id,
            lang=start.lang,
            run_id=start.run_id,
            message=start.body.message,
        )
    elif start.resume_decision is not None:
        events = service.stream(
            service.resume_payload(start.resume_decision, start.body.message),
            start.thread_id,
            lang=start.lang,
            run_id=start.run_id,
        )
    else:
        spoken = start.search_text or start.body.message
        events = service.stream(
            service.chat_payload(spoken, start.thread_id, start.run_id, start.lang, start.profile_id),
            start.thread_id,
            lang=start.lang,
            run_id=start.run_id,
        )
    async for event in as_sse(events):
        yield event


@router.post("/api/threads/{thread_id}/resume", response_class=EventSourceResponse)
async def resume(
    start: Annotated[ResumeStart, Depends(resume_gate)],
    service: Annotated[JobPilotService, Depends(get_service)],
) -> AsyncIterator[ServerSentEvent]:
    """Continue a paused thread with the decision from the card."""
    payload = service.resume_payload(decision_dict(start.body))
    async for event in as_sse(service.stream(payload, start.thread_id, lang=start.lang, run_id=start.run_id)):
        yield event
