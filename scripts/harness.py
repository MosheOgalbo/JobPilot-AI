"""In-process apply flow for smoke and the demo. No network and no API key."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from pydantic import SecretStr

from app.db.audit import AuditEvent
from app.graph.builder import build_graph
from app.graph.deps import GraphDeps, WritePort
from app.llm.factory import create_model
from app.llm.offline_model import OfflineDemoModel
from app.llm.provider import call_structured
from app.mcp.approval_token import MemoryApprovalStore, audit_write, verify_and_consume_approval
from app.schemas.intent import Intent
from app.service import JobPilotService
from app.settings import Settings
from app.tools.gmail_drafts import save_gmail_draft
from app.tools.greenhouse import list_all_openings

_SECRET = "smoke-approval-secret-32-characters"


class DownModel(BaseChatModel):
    """A primary that always times out. Not AI. Used to show fallback."""

    name: str = "primary:down"

    @property
    def _llm_type(self) -> str:
        return "down"

    def bind_tools(self, tools: Any, **kwargs: Any) -> DownModel:
        """Structured output asks for this. There is nothing to bind."""
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Fail before any text is produced."""
        raise TimeoutError("primary down")


@dataclass
class Pilot:
    """One offline service plus the files and rows it is allowed to write."""

    service: JobPilotService
    settings: Settings
    store: MemoryApprovalStore
    tracker: list[dict[str, str]] = field(default_factory=list)

    def drafts(self) -> list[Path]:
        """Draft files on disk. Empty means nothing was written."""
        folder = Path(self.settings.drafts_dir)
        if not folder.exists():
            return []
        return sorted(folder.glob("*.json"))

    def executed(self) -> list[AuditEvent]:
        """Audit rows whose outcome is a completed write."""
        return [event for event in self.store.events if event.outcome == "executed"]


def build_pilot(root: Path) -> Pilot:
    """Fixtures, a local draft folder, and the offline model."""
    settings = Settings(
        _env_file=None,
        model_name="offline:demo",
        light_model_name="",
        embedding_model="offline:demo",
        fallback_enabled=True,
        fallback_model_names=[],
        model_max_retries=0,
        model_retry_initial_delay_seconds=0,
        hebrew_nlp_providers=["rules"],
        approval_secret=SecretStr(_SECRET),
        jobs_source="fixtures",
        gmail_mode="local_file",
        drafts_dir=str(root / "drafts"),
        runs_dir=str(root / "runs"),
        record_runs=True,
        chroma_persist_dir=str(root / "chroma"),
        langsmith_tracing=False,
    )
    store = MemoryApprovalStore()
    tracker: list[dict[str, str]] = []
    model = create_model(settings, "main")
    deps = GraphDeps(
        settings=settings,
        light=model,
        main=model,
        list_jobs=lambda: [dict(item) for item in list_all_openings(settings)],
        search_evidence=lambda _query: [
            {"evidence_id": "ev-smoke", "score": 0.9, "text": "fixture", "source": "fixture"}
        ],
        web_search=lambda _query: {"provider": "fixture", "results": [], "notice": "search unavailable"},
        validate_links=lambda urls: {"ok": [], "dropped": list(urls)},
        writes={
            "gmail_create_draft": WritePort("gmail_create_draft", _gmail(settings, store)),
            "tracker_upsert": WritePort("tracker_upsert", _tracker(settings, store, tracker)),
            "outreach_save_draft": WritePort("outreach_save_draft", _unused()),
        },
        store=store,
        approval_secret=_SECRET,
    )
    service = JobPilotService(build_graph(deps), settings=settings)
    return Pilot(service=service, settings=settings, store=store, tracker=tracker)


def turn(pilot: Pilot, payload: Any, thread_id: str, lang: str) -> list[dict[str, Any]]:
    """One chat or resume. The whole turn stays on a single event loop."""

    async def _go() -> list[dict[str, Any]]:
        return [
            item
            async for item in pilot.service.stream(payload, thread_id, lang=lang, run_id=uuid.uuid4().hex)  # type: ignore[arg-type]
        ]

    return asyncio.run(_go())


def interrupt_type(events: list[dict[str, Any]]) -> str:
    """The pause type, or an empty string when the turn finished."""
    for item in events:
        if item.get("event") == "interrupt":
            data = item.get("data")
            if isinstance(data, dict):
                return str(data.get("type") or "")
    return ""


def first_job(events: list[dict[str, Any]]) -> str:
    """The first job id on a select card."""
    for item in events:
        if item.get("event") != "interrupt":
            continue
        data = item.get("data")
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if isinstance(jobs, list) and jobs and isinstance(jobs[0], dict):
            return str(jobs[0].get("job_id") or "")
    return ""


def fallback_used(settings: Settings) -> bool:
    """True when a dead primary is replaced by the offline model."""
    sink: list[dict[str, Any]] = []
    call_structured(
        settings,
        "light",
        Intent,
        [{"role": "user", "content": "Find a backend job"}],
        primary=DownModel(),
        fallbacks=[OfflineDemoModel()],
        sink=sink,
    )
    return any(bool(event.get("fallback_used")) for event in sink)


def _gmail(settings: Settings, store: MemoryApprovalStore):
    async def ainvoke(args: dict[str, Any]) -> str:
        token = verify_and_consume_approval(
            str(args.get("approval_id") or ""),
            "gmail_create_draft",
            args,
            run_id=str(args.get("run_id") or "") or None,
            thread_id=str(args.get("thread_id") or "") or None,
            secret=_SECRET,
            store=store,
            settings=settings,
        )
        result = save_gmail_draft(
            subject=str(args.get("subject") or ""),
            body=str(args.get("body") or ""),
            to=str(args.get("to") or ""),
            settings=settings,
        )
        audit_write(
            store,
            tool_name="gmail_create_draft",
            outcome=result.outcome,
            args=args,
            approval_id=token,
            run_id=str(args.get("run_id") or "") or None,
            thread_id=str(args.get("thread_id") or "") or None,
            reason=result.message,
        )
        return result.message

    return ainvoke


def _tracker(settings: Settings, store: MemoryApprovalStore, rows: list[dict[str, str]]):
    async def ainvoke(args: dict[str, Any]) -> str:
        token = verify_and_consume_approval(
            str(args.get("approval_id") or ""),
            "tracker_upsert",
            args,
            run_id=str(args.get("run_id") or "") or None,
            thread_id=str(args.get("thread_id") or "") or None,
            secret=_SECRET,
            store=store,
            settings=settings,
        )
        rows.append(
            {
                "job_id": str(args.get("job_id") or ""),
                "company": str(args.get("company") or ""),
                "title": str(args.get("title") or ""),
                "status": str(args.get("status") or ""),
            }
        )
        audit_write(
            store,
            tool_name="tracker_upsert",
            outcome="executed",
            args=args,
            approval_id=token,
            run_id=str(args.get("run_id") or "") or None,
            thread_id=str(args.get("thread_id") or "") or None,
            reason="tracked",
        )
        return "tracked"

    return ainvoke


def _unused():
    async def ainvoke(args: dict[str, Any]) -> str:
        del args
        raise RuntimeError("outreach was not part of this run")

    return ainvoke
