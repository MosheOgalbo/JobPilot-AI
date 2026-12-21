"""Use cases for one conversation. This module does not know about HTTP."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from sqlalchemy import text

from app.db.audit import list_audit
from app.db.inbox import delete_proposals, list_proposals
from app.db.memory import (
    MemoryFact,
    MemoryPort,
    MemoryTurn,
    clip,
    delete_memory,
    facts_from_state,
    split_memory_line,
)
from app.db.schema import apply_schema
from app.db.session import connection
from app.db.tracker import ALLOWED_STATUSES, delete_applications, list_applications, update_application_status
from app.db.usage import UsagePort, delete_usage, resolve_profile_id
from app.errors import (
    ApplicationNotFoundError,
    ApprovalPendingError,
    InvalidDecisionsError,
    InvalidStatusError,
    MemoryNotFoundError,
    NoPendingApprovalError,
    ThreadNotFoundError,
)
from app.graph.builder import build_graph
from app.graph.conversation import decision_for_card, is_constraint, wants_keep_list
from app.graph.deps import GraphDeps, WritePort
from app.graph.limits import begin_request, end_request
from app.graph.session_lookup import clip_for_reply, repeated_answer
from app.graph.smalltalk import attachment_name, is_attachment_only, is_smalltalk
from app.i18n.catalog import Lang, t
from app.llm.factory import create_agent_models
from app.llm.provider import telemetry_counters
from app.mcp.approval_token import PostgresApprovalStore
from app.mcp.client import LoadedTools
from app.observability.run_recorder import JsonlRunSink, RunRecord
from app.rag.documents import latest_upload_excerpt, store_client_document
from app.rag.ingest import ensure_jobs_index
from app.rag.retriever import search_evidence
from app.rag.retriever import search_jobs as retrieve_jobs
from app.rag.store import delete_documents
from app.settings import Settings
from app.thread_locks import ThreadLockMap
from app.tools.greenhouse import list_all_openings
from app.tools.links import validate_links
from app.tools.web_search import web_search

logger = logging.getLogger("jobpilot.service")

AuditReader = Callable[[], list[dict[str, object]]]
ProfileWiper = Callable[[], dict[str, int]]
DocumentStore = Callable[[str, bytes], dict[str, object]]
ApplicationReader = Callable[[], list[dict[str, object]]]
ApplicationUpdater = Callable[[str, str], dict[str, object] | None]
ProposalReader = Callable[[str], list[dict[str, object]]]


@dataclass(frozen=True)
class ReadyReport:
    """Startup checks. None of them call a paid model."""

    database: bool
    checkpointer: bool
    mcp: bool
    model_config: bool

    @property
    def ok(self) -> bool:
        """True only when every check passed."""
        return self.database and self.checkpointer and self.mcp and self.model_config

    def as_dict(self) -> dict[str, bool]:
        """Booleans only. No URLs and no secrets."""
        return {
            "database": self.database,
            "checkpointer": self.checkpointer,
            "mcp": self.mcp,
            "model_config": self.model_config,
        }


def model_configured(settings: Settings) -> bool:
    """True when the named model can be built later. This does not build it."""
    # offline לא צריך מפתח. ספק בתשלום צריך מפתח קיים, בלי לקרוא לו
    name = settings.model_name.strip()
    if not name:
        return False
    # בפרודקשן מודל מדומה לא נחשב מוכן, גם בלי קריאה אליו
    if name == "offline:demo" or name.startswith("offline:"):
        return settings.app_env != "prod"
    provider = name.split(":", 1)[0] if ":" in name else ""
    secret = settings.openai_api_key if provider == "openai" else settings.anthropic_api_key
    if provider not in {"openai", "anthropic"} or secret is None:
        return False
    return bool(secret.get_secret_value().strip())


def database_reachable(settings: Settings) -> bool:
    """One cheap query. A failure is False, and the URL is not logged."""
    try:
        with connection(settings.database_url) as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


def probe_ready(settings: Settings, *, database: bool, checkpointer: bool, mcp: bool) -> ReadyReport:
    """Combine the flags. ``model_config`` is a local check."""
    return ReadyReport(
        database=database,
        checkpointer=checkpointer,
        mcp=mcp,
        model_config=model_configured(settings),
    )


def runtime_deps(settings: Settings, loaded: LoadedTools) -> GraphDeps:
    """Ports for the live graph. WRITE calls go through the open MCP session."""
    secret = ""
    if settings.approval_secret is not None:
        secret = settings.approval_secret.get_secret_value()

    def jobs() -> list[dict[str, Any]]:
        # הרשימה מגיעה מהכלים המקומיים שהשרת MCP עוטף. הצומת עצמו סינכרוני
        return [dict(item) for item in list_all_openings(settings)]

    def evidence(query: str) -> list[dict[str, Any]]:
        found = search_evidence(query, settings)
        return [
            {"evidence_id": hit.evidence_id, "score": hit.score, "text": hit.text, "source": hit.source}
            for hit in found.hits
        ]

    def indexed_jobs(query: str) -> list[dict[str, Any]]:
        # האינדקס קודם. כשל בשליפה לא חוסם את Tavily
        try:
            ensure_jobs_index(settings)
            found = retrieve_jobs(query, settings)
        except Exception as exc:
            logger.warning("job retrieval failed type=%s", type(exc).__name__)
            return []
        return [
            {
                "evidence_id": hit.evidence_id,
                "score": hit.score,
                "text": hit.text,
                "source": hit.source,
                "section": hit.section,
                "company": hit.company,
            }
            for hit in found.hits
        ]

    def search(query: str) -> dict[str, Any]:
        # אחרי ה-RAG רק Tavily. Exa נשאר לסדר הספקים כשלא מבקשים ספק אחד
        return dict(web_search(query, settings, providers=["tavily"]))

    def links(urls: list[str]) -> dict[str, list[str]]:
        return validate_links(urls, timeout=settings.link_check_timeout_seconds)

    writes = {tool.name: WritePort(tool.name, tool.ainvoke) for tool in loaded.write}
    agents = create_agent_models(settings)
    return GraphDeps(
        settings=settings,
        light=agents["supervisor"],
        main=agents["writer"],
        agents=agents,
        list_jobs=jobs,
        search_evidence=evidence,
        search_jobs=indexed_jobs,
        web_search=search,
        validate_links=links,
        writes=writes,
        store=PostgresApprovalStore(),
        approval_secret=secret,
    )


def build_runtime_graph(settings: Settings, loaded: LoadedTools, checkpointer: Any) -> Any:
    """Compile the graph while the checkpointer and the MCP session are open."""
    return build_graph(runtime_deps(settings, loaded), checkpointer=checkpointer)


class JobPilotService:
    """Chat, resume, and read a thread. Callers pass decisions, not HTTP."""

    def __init__(
        self,
        graph: Any,
        *,
        settings: Settings,
        audit_rows: AuditReader | None = None,
        wipe_profile: ProfileWiper | None = None,
        store_document: DocumentStore | None = None,
        ready: ReadyReport | None = None,
        memory: MemoryPort | None = None,
        usage: UsagePort | None = None,
        list_apps: ApplicationReader | None = None,
        update_app: ApplicationUpdater | None = None,
        list_inbox: ProposalReader | None = None,
    ) -> None:
        """Keep the compiled graph. Tests pass readers so Postgres stays closed."""
        self.graph = graph
        self.settings = settings
        self._memory = memory
        self._usage = usage
        self.ready = ready or ReadyReport(
            database=False,
            checkpointer=True,
            mcp=False,
            model_config=model_configured(settings),
        )
        self._audit_rows = audit_rows or (lambda: _read_audit(settings))
        self._wipe_profile = wipe_profile or (lambda: _wipe(settings))
        self._store_document = store_document or (lambda name, raw: store_client_document(settings, name, raw))
        self._list_apps = list_apps or (lambda: _read_applications(settings))
        self._update_app = update_app or (lambda job_id, status: _update_application(settings, job_id, status))
        self._list_inbox = list_inbox or (lambda profile_id: _read_proposals(settings, profile_id))
        # משפט שלא בחר משרה נשמר עד שהמשתמש מאשר חיפוש חדש
        self._select_hints: dict[str, str] = {}
        # בקשה שנייה לאותו thread_id מחכה. שיחות שונות לא חוסמות זו את זו
        self._locks = ThreadLockMap()

    async def prepare_chat(self, thread_id: str | None) -> str:
        """Issue a new thread, or refuse when the existing one is paused."""
        if thread_id is None:
            return uuid.uuid4().hex
        async with self._locks.hold(thread_id):
            snapshot = await self._require(thread_id)
            if snapshot.interrupts:
                raise ApprovalPendingError(thread_id)
            return thread_id

    async def spoken_resume(self, thread_id: str | None, message: str) -> dict[str, Any] | None:
        """A chat line that answers the open card. None means the card still blocks a new run."""
        if not thread_id or not message.strip():
            return None
        async with self._locks.hold(thread_id):
            try:
                snapshot = await self._require(thread_id)
            except ThreadNotFoundError:
                return None
            if not snapshot.interrupts:
                return None
            raw = _interrupt_value(snapshot.interrupts)
            decision = decision_for_card(message, raw)
            if decision is not None:
                hint = self._select_hints.pop(thread_id, "")
                # חיפוש חדש משתמש במשפט שנשמר, לא במילים «חיפוש חדש»
                if decision.get("refine") and hint:
                    decision = {**decision, "search": hint}
                return decision
            # כרטיס בחירה נשאר פתוח. השרת ישאל אם להשאיר או לחפש מחדש
            if raw.get("type") == "select_job":
                if not wants_keep_list(message):
                    self._select_hints[thread_id] = message
                return {"type": "reshow"}
            return None

    async def release_paused(self, thread_id: str) -> None:
        """Close a stale card so the same thread can search again. No reply is shown."""
        async with self._locks.hold(thread_id):
            await self.graph.ainvoke(Command(resume={"type": "cancel", "refine": True}), _config(thread_id))

    async def reshow_select(
        self,
        thread_id: str,
        *,
        lang: Lang,
        run_id: str,
        message: str,
    ) -> AsyncIterator[dict[str, Any]]:
        """Show the open job list again. The checkpoint stays paused."""
        chosen = run_id or uuid.uuid4().hex
        async with self._locks.hold(thread_id):
            snapshot = await self._require(thread_id)
        raw = _interrupt_value(snapshot.interrupts) if snapshot.interrupts else {"type": "select_job"}
        public = public_interrupt(raw, thread_id, chosen)
        hint = (self._select_hints.get(thread_id) or "").strip()
        # השאלה מוצגת על הכרטיס. הרשימה עצמה לא נמחקת
        if hint and not wants_keep_list(hint):
            public["question"] = t("status.keep_or_search_for", lang, text=clip_for_reply(hint))
        else:
            public["question"] = t("status.keep_or_search", lang)
        yield _event("start", {"thread_id": thread_id, "run_id": chosen}, chosen, thread_id)
        yield _event("interrupt", public, chosen, thread_id)

    async def prepare_resume(self, thread_id: str, decision: dict[str, Any]) -> None:
        """Refuse a resume that does not match the card that is waiting."""
        async with self._locks.hold(thread_id):
            snapshot = await self._require(thread_id)
            if not snapshot.interrupts:
                raise NoPendingApprovalError(thread_id)
            raw = _interrupt_value(snapshot.interrupts)
            allowed = _allowed(raw)
            if decision.get("type") not in allowed:
                raise InvalidDecisionsError(thread_id)

    async def stream(
        self,
        payload: Any,
        thread_id: str,
        *,
        lang: Lang,
        run_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield domain events. The API turns them into SSE."""
        chosen = run_id or uuid.uuid4().hex
        nodes: list[str] = []
        paused: str | None = None
        error_name: str | None = None
        before = telemetry_counters()
        request_clock = begin_request()
        async with self._locks.hold(thread_id):
            try:
                yield _event("start", {"thread_id": thread_id, "run_id": chosen}, chosen, thread_id)
                # ברכה לא מפעילה מודל ולא כלי. שומרים את התשובה כדי שהשיחה תמשיך
                local = _local_reply(_message_of(payload), lang, self.settings)
                if isinstance(payload, dict) and local:
                    await _store_reply(self.graph, thread_id, payload, local)
                    yield _event("done", {"answer": local}, chosen, thread_id)
                    return
                # אותה שאלה בשיחה הזו חוזרת בלי מודל. כרטיס פתוח מוצג שוב
                saved = await _session_reply(self.graph, thread_id, _message_of(payload), lang)
                if isinstance(payload, dict) and saved:
                    yield _event("step", {"node": "session", "label": t("step.session", lang)}, chosen, thread_id)
                    if "interrupt" in saved:
                        public = public_interrupt(saved["interrupt"], thread_id, chosen)
                        paused = str(public.get("type") or "")
                        yield _event("interrupt", public, chosen, thread_id)
                        return
                    await _store_reply(self.graph, thread_id, payload, str(saved.get("answer") or ""))
                    yield _event("done", {"answer": str(saved.get("answer") or "")}, chosen, thread_id)
                    return
                interrupted = False
                try:
                    async for item in self.graph.astream(
                        payload, _config(thread_id), stream_mode=["updates", "custom"]
                    ):
                        mode, update = _stream_part(item)
                        if mode == "custom":
                            if isinstance(update, dict) and update.get("type") == "step":
                                node_name = str(update.get("node") or "")
                                nodes.append(node_name)
                                yield _event(
                                    "step",
                                    {"node": node_name, "label": _step_label(node_name, lang)},
                                    chosen,
                                    thread_id,
                                )
                                continue
                            # משרות שהגיעו לפני שהחיפוש השני נגמר. הציון מגיע אחר כך בכרטיס
                            if isinstance(update, dict) and update.get("type") == "jobs":
                                yield _event(
                                    "jobs", {"jobs": update.get("jobs") or [], "preview": True}, chosen, thread_id
                                )
                            continue
                        if not isinstance(update, dict):
                            continue
                        for node, value in update.items():
                            if node == "__interrupt__":
                                raw = _interrupt_value(value)
                                public = public_interrupt(raw, thread_id, chosen)
                                paused = str(public.get("type") or "")
                                yield _event("interrupt", public, chosen, thread_id)
                                interrupted = True
                                break
                            nodes.append(node)
                            yield _event(
                                "step",
                                {"node": node, "label": _step_label(node, lang)},
                                chosen,
                                thread_id,
                            )
                            for evidence_id in _evidence_ids(value):
                                yield _event("citation", {"evidence_id": evidence_id}, chosen, thread_id)
                            answer = _answer_of(value)
                            if answer:
                                yield _event("token", {"text": answer}, chosen, thread_id)
                        if interrupted:
                            break
                except Exception as exc:
                    # רק שם הסוג. גוף ההודעה וכתובת בסיס לא נכתבים
                    error_name = type(exc).__name__
                    logger.warning("stream failed type=%s", error_name)
                    yield _event(
                        "error",
                        {"code": "internal_error", "message": t("error.internal", lang)},
                        chosen,
                        thread_id,
                    )
                    return
                snapshot = await self.graph.aget_state(_config(thread_id))
                # לפעמים העצירה נשמרת בצ'קפוינט בלי אירוע updates. בודקים גם שם
                if not interrupted and snapshot.interrupts:
                    raw = _interrupt_value(snapshot.interrupts)
                    public = public_interrupt(raw, thread_id, chosen)
                    paused = str(public.get("type") or "")
                    yield _event("interrupt", public, chosen, thread_id)
                    return
                if interrupted:
                    return
                answer = str((snapshot.values or {}).get("answer") or "")
                yield _event("done", {"answer": answer}, chosen, thread_id)
            finally:
                end_request(request_clock)
                await self._write_run(chosen, thread_id, nodes, paused, error_name, before, payload)
                await self._remember(thread_id, payload)
                await self._account(thread_id)

    async def _write_run(
        self,
        run_id: str,
        thread_id: str,
        nodes: list[str],
        paused: str | None,
        error_name: str | None,
        before: dict[str, int],
        payload: Any,
    ) -> None:
        """Append one JSONL line when recording is on. Failures stay in the log type only."""
        if not self.settings.record_runs:
            return
        values: dict[str, Any] = {}
        try:
            snapshot = await self.graph.aget_state(_config(thread_id))
            values = dict(snapshot.values or {})
        except Exception as exc:
            error_name = error_name or type(exc).__name__
        after = telemetry_counters()
        raw_intent = values.get("intent")
        intent = raw_intent if isinstance(raw_intent, dict) else {}
        raw_nlp = values.get("nlp_results")
        nlp = raw_nlp if isinstance(raw_nlp, list) else []
        provider = ""
        if nlp and isinstance(nlp[0], dict):
            provider = str(nlp[0].get("provider") or "")
        record = RunRecord(
            run_id=run_id,
            thread_id=thread_id,
            prompt_version=self.settings.prompt_version,
            model_requested=self.settings.model_name,
        )
        try:
            JsonlRunSink(Path(self.settings.runs_dir))(
                record.finish(
                    message=_message_of(payload),
                    intent=str(intent.get("intent") or ""),
                    confidence=intent.get("confidence"),
                    nodes=nodes,
                    hitl=paused,
                    nlp_provider=provider,
                    critic=values.get("critic_report") or {},
                    approvals=values.get("approvals") or [],
                    cost_usd=float(values.get("cost_usd") or 0),
                    model_calls=after["model_calls"] - before["model_calls"],
                    fallback_events=after["fallbacks"] - before["fallbacks"],
                    error=error_name,
                )
            )
        except Exception as exc:
            logger.warning("run record failed type=%s", type(exc).__name__)

    async def _remember(self, thread_id: str, payload: Any) -> None:
        """Save the session note and the structured facts. A failure stays in the log."""
        if self._memory is None:
            return
        try:
            snapshot = await self.graph.aget_state(_config(thread_id))
        except Exception as exc:
            logger.warning("memory snapshot failed type=%s", type(exc).__name__)
            return
        values = dict(snapshot.values or {})
        if not values:
            return
        profile_id = str(values.get("profile_id") or self.settings.profile_id)
        user_text = _message_of(payload)
        answer = str(values.get("answer") or "")
        facts = facts_from_state(profile_id, thread_id, values)
        # אילוץ חיפוש נשמר כהעדפה, כדי שהתור הבא לא יבקש אותו שוב
        if is_constraint(user_text):
            facts.append(
                MemoryFact(
                    profile_id,
                    "search_constraint",
                    "preference",
                    clip(user_text),
                    thread_id,
                    domain="search",
                )
            )
        if not user_text and not answer and not facts:
            return
        self._memory.remember_turn(
            MemoryTurn(
                thread_id=thread_id,
                profile_id=profile_id,
                user_text=user_text,
                answer=answer,
                facts=facts,
            )
        )

    async def _account(self, thread_id: str) -> None:
        """Add this turn's new cost to the user who owns the thread."""
        if self._usage is None:
            return
        try:
            snapshot = await self.graph.aget_state(_config(thread_id))
        except Exception as exc:
            logger.warning("usage snapshot failed type=%s", type(exc).__name__)
            return
        values = dict(snapshot.values or {})
        if not values:
            return
        profile_id = str(values.get("profile_id") or self.settings.profile_id)
        # הסכום במצב הוא כל השיחה. הפנקס מוסיף רק את מה שעוד לא חויב
        self._usage.add(
            profile_id,
            thread_id,
            float(values.get("cost_usd") or 0),
            int(values.get("model_calls") or 0),
        )

    def chat_payload(
        self,
        message: str,
        thread_id: str,
        run_id: str,
        lang: Lang,
        profile_id: str | None = None,
    ) -> dict[str, Any]:
        """The graph input for a new user message, plus memory when a store is attached."""
        profile_id = resolve_profile_id(profile_id, self.settings.profile_id)
        payload: dict[str, Any] = {
            "messages": [HumanMessage(content=message)],
            "language": lang,
            "thread_id": thread_id,
            "run_id": run_id,
            "profile_id": profile_id,
        }
        if self._memory is None:
            return payload
        # תקציר השיחה והעובדות נטענים לפני המודל. כישלון קריאה משאיר את הצ'קפוינט
        recalled = self._memory.recall(thread_id, profile_id)
        if recalled.session_summary:
            payload["session_summary"] = recalled.session_summary
        if recalled.lines:
            payload["user_memory"] = recalled.lines
        return payload

    def resume_payload(self, decision: dict[str, Any], message: str = "") -> Command:
        """Continue the same thread with the card decision.

        The spoken line is not written into state before resume: the paused node
        runs again up to ``interrupt()``, and a new user line would look like the
        original request.
        """
        del message
        return Command(resume=decision)

    async def state(self, thread_id: str) -> dict[str, Any]:
        """Where the thread stands. Reading does not call a model."""
        async with self._locks.hold(thread_id):
            return await self._state_locked(thread_id)

    async def _state_locked(self, thread_id: str) -> dict[str, Any]:
        """Read one thread while the caller already holds its lock."""
        snapshot = await self._require(thread_id)
        values = snapshot.values or {}
        pending = None
        status = "completed"
        if snapshot.interrupts:
            raw = _interrupt_value(snapshot.interrupts)
            pending = public_interrupt(raw, thread_id, str(values.get("run_id") or ""))
            status = "clarification_required" if raw.get("type") == "clarify" else "approval_required"
        elif values.get("errors"):
            status = "error"
        summary = ""
        remembered: list[str] = []
        if self._memory is not None:
            profile_id = str(values.get("profile_id") or self.settings.profile_id)
            recalled = self._memory.recall(thread_id, profile_id)
            summary = recalled.session_summary
            remembered = recalled.lines
        return {
            "thread_id": thread_id,
            "status": status,
            "pending": pending,
            "messages": _public_messages(values),
            "answer": str(values.get("answer") or ""),
            "session_summary": summary,
            "user_memory": remembered,
        }

    def memory_view(self, profile_id: str | None = None) -> dict[str, object]:
        """Long-term lines for one user. An empty store returns no items."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        if self._memory is None:
            return {"profile_id": chosen, "items": [], "facts": [], "conflicts": []}
        recalled = self._memory.recall("", chosen)
        rows = getattr(self._memory, "fact_rows", None)
        conflicts = getattr(self._memory, "conflict_rows", None)
        facts = rows(chosen) if callable(rows) else []
        open_conflicts = conflicts(chosen) if callable(conflicts) else []
        items = [split_line(line) for line in recalled.lines]
        return {
            "profile_id": chosen,
            "items": items,
            "facts": facts,
            "conflicts": open_conflicts,
        }

    def edit_memory(self, memory_key: str, content: str, profile_id: str | None = None) -> dict[str, object]:
        """Replace one remembered item. The graph write path is unchanged."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        editor = getattr(self._memory, "edit_fact", None)
        if self._memory is None or not callable(editor) or not editor(chosen, memory_key, content):
            raise MemoryNotFoundError()
        return {"memory_key": memory_key, "content": content}

    def delete_memory_item(self, memory_key: str, profile_id: str | None = None) -> dict[str, object]:
        """Remove one remembered item."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        remover = getattr(self._memory, "remove_fact", None)
        if self._memory is None or not callable(remover) or not remover(chosen, memory_key):
            raise MemoryNotFoundError()
        return {"memory_key": memory_key, "deleted": True}

    def settle_memory_conflict(self, memory_key: str, accept: bool, profile_id: str | None = None) -> dict[str, object]:
        """Keep the old fact or accept the new one."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        settler = getattr(self._memory, "settle_conflict", None)
        if self._memory is None or not callable(settler) or not settler(chosen, memory_key, accept):
            raise MemoryNotFoundError()
        return {"memory_key": memory_key, "accepted": accept}

    def threads_view(self, profile_id: str | None = None) -> dict[str, object]:
        """Saved chats for one profile. A store without a list returns none."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        lister = getattr(self._memory, "list_threads", None)
        if self._memory is None or lister is None:
            return {"profile_id": chosen, "threads": []}
        return {"profile_id": chosen, "threads": lister(chosen)}

    async def threads_with_pending(self, profile_id: str | None = None) -> dict[str, object]:
        """Saved chats plus a pending card type when the thread is waiting."""
        view = self.threads_view(profile_id)
        threads = []
        listed = view.get("threads")
        rows = listed if isinstance(listed, list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            item = dict(row)
            item["pending"] = await self._pending_type(str(item.get("thread_id") or ""))
            threads.append(item)
        return {"profile_id": view.get("profile_id"), "threads": threads}

    async def inbox_view(self, profile_id: str | None = None) -> dict[str, object]:
        """Paused cards, stale applications, and routine proposals. This does not call a model."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        waiting: list[dict[str, object]] = []
        listed = self.threads_view(chosen).get("threads")
        rows = listed if isinstance(listed, list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            thread_id = str(row.get("thread_id") or "")
            pending = await self._pending_card(thread_id)
            if pending is None:
                continue
            waiting.append(
                {
                    "thread_id": thread_id,
                    "title": str(row.get("title") or ""),
                    "pending": pending,
                }
            )
        stale = _stale_applications(self.applications_view().get("applications") or [])
        proposals = self._proposal_rows(chosen)
        return {
            "profile_id": chosen,
            "waiting": waiting,
            "stale_applications": stale,
            "proposals": proposals,
        }

    def _proposal_rows(self, profile_id: str) -> list[dict[str, object]]:
        """Routine cards for this profile. A database miss returns none."""
        try:
            return self._list_inbox(profile_id)
        except Exception as exc:
            logger.warning("inbox read failed type=%s", type(exc).__name__)
            return []

    async def _pending_type(self, thread_id: str) -> str:
        """The interrupt type, or an empty string."""
        card = await self._pending_card(thread_id)
        if not card:
            return ""
        return str(card.get("type") or "")

    async def _pending_card(self, thread_id: str) -> dict[str, Any] | None:
        """The public card for a paused thread. A missing checkpoint is not an error here."""
        if not thread_id:
            return None
        try:
            snapshot = await self.graph.aget_state(_config(thread_id))
        except Exception:
            return None
        if not snapshot.interrupts:
            return None
        raw = _interrupt_value(snapshot.interrupts)
        values = snapshot.values or {}
        return public_interrupt(raw, thread_id, str(values.get("run_id") or ""))

    def usage_view(self, profile_id: str | None = None) -> dict[str, object]:
        """Cost, model calls, and finished runs for one user."""
        chosen = resolve_profile_id(profile_id, self.settings.profile_id)
        if self._usage is None:
            return {"profile_id": chosen, "cost_usd": 0.0, "model_calls": 0, "run_count": 0}
        totals = self._usage.read(chosen)
        return {
            "profile_id": totals.profile_id,
            "cost_usd": totals.cost_usd,
            "model_calls": totals.model_calls,
            "run_count": totals.run_count,
        }

    def audit(self) -> list[dict[str, object]]:
        """Recent write outcomes. The reader is injected in tests."""
        return self._audit_rows()

    def applications_view(self) -> dict[str, object]:
        """Tracked applications. A database miss returns an empty list."""
        try:
            rows = self._list_apps()
        except Exception as exc:
            logger.warning("tracker read failed type=%s", type(exc).__name__)
            rows = []
        return {"applications": rows}

    def update_application(self, job_id: str, status: str) -> dict[str, object]:
        """Change one tracker status. Creation stays on the approved write path."""
        if status not in ALLOWED_STATUSES:
            raise InvalidStatusError()
        try:
            row = self._update_app(job_id, status)
        except ValueError as exc:
            raise InvalidStatusError() from exc
        except Exception as exc:
            logger.warning("tracker update failed type=%s", type(exc).__name__)
            raise ApplicationNotFoundError() from None
        if row is None:
            raise ApplicationNotFoundError()
        return row

    def wipe(self) -> dict[str, int]:
        """Delete the profile bank and the tracker rows."""
        return self._wipe_profile()

    def store_document(self, filename: str, raw: bytes) -> dict[str, object]:
        """Save a client document and refresh evidence. The bytes stay data."""
        return self._store_document(filename, raw)

    async def _require(self, thread_id: str) -> Any:
        """The checkpoint, or an error when this id was never used."""
        snapshot = await self.graph.aget_state(_config(thread_id))
        if not _thread_exists(snapshot):
            raise ThreadNotFoundError(thread_id)
        return snapshot


def public_interrupt(raw: dict[str, Any], thread_id: str, run_id: str) -> dict[str, Any]:
    """The card the UI renders. Web pages are not added as experience."""
    actions: list[dict[str, Any]] = []
    writes = raw.get("writes")
    if isinstance(writes, list):
        for item in writes:
            if not isinstance(item, dict):
                continue
            actions.append(
                {
                    "tool": item.get("tool"),
                    "preview": str(item.get("label") or item.get("tool") or ""),
                    "args": item.get("args") if isinstance(item.get("args"), dict) else {},
                }
            )
    elif raw.get("tool"):
        actions.append(
            {
                "tool": raw.get("tool"),
                "preview": str(raw.get("tool")),
                "args": raw.get("args") if isinstance(raw.get("args"), dict) else {},
            }
        )
    card: dict[str, Any] = {
        "type": raw.get("type"),
        "thread_id": thread_id,
        "run_id": run_id,
        "actions": actions,
        "allowed_decisions": _allowed(raw),
    }
    if raw.get("type") == "select_job":
        card["jobs"] = raw.get("jobs") or []
        if raw.get("question"):
            card["question"] = raw.get("question")
    if raw.get("type") == "clarify":
        card["question"] = raw.get("question")
    if raw.get("type") == "escalate":
        card["issues"] = raw.get("issues") or []
    return card


_STALE_DAYS = 7
_STALE_STATUSES = frozenset({"shortlisted", "draft_created", "applied_manually"})


def split_line(line: str) -> str:
    """The UI line without the domain prefix."""
    _domain, bare = split_memory_line(line)
    return bare or line


def _stale_applications(rows: object) -> list[dict[str, object]]:
    """Tracker rows that have not moved for a week and still need a follow-up."""
    if not isinstance(rows, list):
        return []
    stale: list[dict[str, object]] = []
    cutoff = datetime.now(UTC) - timedelta(days=_STALE_DAYS)
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("status") or "") not in _STALE_STATUSES:
            continue
        stamp = _parse_stamp(str(row.get("updated_at") or ""))
        if stamp is None or stamp > cutoff:
            continue
        stale.append(dict(row))
    return stale


def _parse_stamp(value: str) -> datetime | None:
    """An ISO timestamp, or None when the row has no usable time."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _config(thread_id: str) -> dict[str, Any]:
    """LangGraph looks up the checkpoint by this id."""
    return {"configurable": {"thread_id": thread_id}}


def _local_reply(text: str, lang: Lang, settings: Settings | None = None) -> str:
    """A ready answer for a greeting or a file note. An empty string means the graph should run."""
    if is_smalltalk(text):
        return t("chat.greeting", lang)
    # קובץ בלי בקשה לא מסווג ולא פותח חיפוש. הציטוט מראה מה באמת נקרא
    if is_attachment_only(text):
        name = attachment_name(text) or t("chat.document", lang)
        answer = t("chat.attached", lang, name=name)
        if settings is not None:
            _stored, excerpt = latest_upload_excerpt(settings)
            if excerpt:
                answer = f"{answer} {t('chat.file_facts', lang, excerpt=clip_for_reply(excerpt, 240))}"
        return answer
    return ""


async def _store_reply(graph: Any, thread_id: str, payload: dict[str, Any], answer: str) -> None:
    """Keep the local answer on the thread so the next message can continue."""
    saved = list(payload.get("messages") or [])
    saved.append(AIMessage(content=answer))
    update: dict[str, Any] = {"messages": saved, "answer": answer}
    # ברכה מקומית עדיין שומרת שפה, כדי שהזיכרון ידע באיזו שפה להמשיך
    if payload.get("language") in {"he", "en"}:
        update["language"] = payload["language"]
    if payload.get("profile_id"):
        update["profile_id"] = str(payload["profile_id"])
    await graph.aupdate_state(_config(thread_id), update, as_node="respond")


async def _session_reply(graph: Any, thread_id: str, text: str, lang: Lang) -> dict[str, Any] | None:
    """An answer or open card from this thread. A stray line is answered here."""
    if not text.strip():
        return None
    try:
        snapshot = await graph.aget_state(_config(thread_id))
    except Exception as exc:
        logger.warning("session lookup failed type=%s", type(exc).__name__)
        return None
    values = dict(getattr(snapshot, "values", None) or {})
    messages = list(values.get("messages") or [])
    if snapshot.interrupts and messages and _same_question(text, _last_human(messages)):
        return {"interrupt": _interrupt_value(snapshot.interrupts)}
    answer = repeated_answer(messages, text)
    if answer:
        return {"answer": answer}
    # שורה שאינה ברכה מגיעה לסופרוויזור. הוא בוחר chat או משימה
    return None


def _last_human(messages: list[object]) -> str:
    """The latest user line in this thread."""
    for message in reversed(messages):
        if getattr(message, "type", "") == "human":
            return _content(message)
    return ""


def _content(message: object) -> str:
    """Text of one stored message."""
    content = getattr(message, "content", "")
    return content.strip() if isinstance(content, str) else ""


def _same_question(left: str, right: str) -> bool:
    """True when both lines are the same request."""
    from app.graph.session_lookup import normalize_question

    folded = normalize_question(left)
    return len(folded) >= 8 and folded == normalize_question(right)


def _message_of(payload: Any) -> str:
    """The user text, when this turn has one. A resume stores no message body."""
    if not isinstance(payload, dict):
        return ""
    messages = payload.get("messages") or []
    if not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    return content if isinstance(content, str) else ""


def _event(name: str, data: dict[str, Any], run_id: str, thread_id: str) -> dict[str, Any]:
    """One domain event. ``run_id`` is always present."""
    body = {"run_id": run_id, "thread_id": thread_id, **data}
    return {"event": name, "data": body}


def _step_label(node: str, lang: Lang) -> str:
    """Translated node name. An unknown node keeps its identifier."""
    key = f"step.{node}"
    try:
        return t(key, lang)
    except KeyError:
        return node


def _stream_part(item: Any) -> tuple[str, Any]:
    """Split a mixed stream chunk into its mode and payload."""
    if isinstance(item, tuple) and len(item) == 2 and item[0] in {"updates", "custom"}:
        return str(item[0]), item[1]
    if isinstance(item, tuple) and len(item) == 3 and item[1] in {"updates", "custom"}:
        return str(item[1]), item[2]
    return "updates", item


def _interrupt_value(value: Any) -> dict[str, Any]:
    """The dict the node passed to interrupt()."""
    item = value[0] if isinstance(value, (list, tuple)) and value else value
    raw = getattr(item, "value", item)
    if isinstance(raw, dict):
        return raw
    return {"type": "interrupt"}


def _allowed(raw: dict[str, Any]) -> list[str]:
    """Decisions the card accepts. Clarify has a single answer."""
    listed = raw.get("allowed_decisions")
    if isinstance(listed, list) and listed:
        return [str(item) for item in listed]
    options = raw.get("options")
    if isinstance(options, list) and options:
        return [str(item) for item in options]
    if raw.get("type") == "clarify":
        return ["answer"]
    return []


def _evidence_ids(value: Any) -> list[str]:
    """Ids already stored on this update. A URL is not an id."""
    found: list[str] = []
    if isinstance(value, dict):
        cited = value.get("evidence_ids")
        if isinstance(cited, list):
            found.extend(str(item) for item in cited if item and not str(item).startswith("http"))
        for item in value.values():
            found.extend(_evidence_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_evidence_ids(item))
    return found


def _answer_of(value: Any) -> str:
    """The user-facing sentence on a node update, when it has one."""
    if isinstance(value, dict) and isinstance(value.get("answer"), str):
        return value["answer"]
    return ""


def _public_messages(values: dict[str, Any]) -> list[dict[str, str]]:
    """Human and assistant text only."""
    listed: list[dict[str, str]] = []
    for message in values.get("messages") or []:
        role = getattr(message, "type", "")
        if role == "human":
            name = "user"
        elif role == "ai":
            name = "assistant"
        else:
            continue
        content = message.content
        listed.append({"role": name, "content": content if isinstance(content, str) else str(content)})
    return listed


def _thread_exists(snapshot: Any) -> bool:
    """A checkpoint was written for this id."""
    if getattr(snapshot, "created_at", None):
        return True
    return bool(getattr(snapshot, "values", None))


def _read_audit(settings: Settings) -> list[dict[str, object]]:
    """Live audit rows. Tests replace this callable."""
    with connection(settings.database_url) as conn:
        return list_audit(conn)


def _read_applications(settings: Settings) -> list[dict[str, object]]:
    """Live tracker rows. Tests replace this callable."""
    with connection(settings.database_url) as conn:
        apply_schema(conn)
        return list_applications(conn)


def _read_proposals(settings: Settings, profile_id: str) -> list[dict[str, object]]:
    """Live inbox proposals. Tests replace this callable."""
    with connection(settings.database_url) as conn:
        apply_schema(conn)
        return list_proposals(conn, profile_id)


def _update_application(settings: Settings, job_id: str, status: str) -> dict[str, object] | None:
    """Live status change. Tests replace this callable."""
    with connection(settings.database_url) as conn:
        apply_schema(conn)
        return update_application_status(conn, job_id, status)


def _wipe(settings: Settings) -> dict[str, int]:
    """Drop profile chunks, tracker rows, and stored memory. Job postings stay."""
    chroma_deleted = delete_documents(settings)
    with connection(settings.database_url) as conn:
        apply_schema(conn)
        tracker_deleted = delete_applications(conn)
        delete_proposals(conn)
        removed = delete_memory(conn)
        removed.update(delete_usage(conn))
    return {"chroma_deleted": chroma_deleted, "tracker_deleted": tracker_deleted, **removed}
