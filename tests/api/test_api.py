"""API contract. The graph is scripted, so these tests need no key and no network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.main import create_app
from app.db.usage import MemoryUsage
from app.graph.builder import build_graph
from app.rag.ingest import index_profile
from app.rag.store import delete_documents
from app.service import JobPilotService, ReadyReport
from app.settings import Settings
from tests.graph.support import critic, deps_for, draft, fit, intent, settings

_ROOT = Path(__file__).resolve().parents[2]


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    """SSE frames a browser would see. Comment keep-alives are ignored."""
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if not line or line.startswith(":"):
                continue
            if ": " not in line:
                continue
            key, value = line.split(": ", 1)
            fields[key] = value
        if "data" in fields:
            events.append((fields.get("event", "message"), json.loads(fields["data"])))
    return events


def _client(
    rate: int = 20,
    ready: ReadyReport | None = None,
    api_key: str | None = None,
    store_document: Any = None,
):
    """One app around a scripted apply graph."""
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    graph = build_graph(ports)
    extra: dict[str, Any] = {}
    if api_key is not None:
        extra["api_key"] = SecretStr(api_key)
    chosen = settings(rate_limit_per_minute=rate, **extra)
    wiped = {"calls": 0}

    def wipe() -> dict[str, int]:
        wiped["calls"] += 1
        return {"chroma_deleted": 2, "tracker_deleted": 1}

    service = JobPilotService(
        graph,
        settings=chosen,
        audit_rows=lambda: [
            {
                "tool_name": "gmail_create_draft",
                "outcome": "refused",
                "thread_id": "t-1",
                "ts": "2026-01-01T00:00:00+00:00",
            }
        ],
        wipe_profile=wipe,
        store_document=store_document,
        ready=ready or ReadyReport(database=True, checkpointer=True, mcp=True, model_config=True),
        list_apps=lambda: [],
        list_inbox=lambda _profile_id: [],
    )
    app = create_app(service=service, settings=chosen)
    return TestClient(app), writers, wiped


def test_tracker_status_can_be_listed_and_updated() -> None:
    """The UI can read applications and move one to interview. No model is called."""
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    graph = build_graph(ports)
    rows = [{"job_id": "1001", "company": "Northwind", "title": "Backend engineer", "status": "draft_created"}]

    def update(job_id: str, status: str) -> dict[str, object] | None:
        for row in rows:
            if row["job_id"] == job_id:
                row["status"] = status
                return dict(row)
        return None

    service = JobPilotService(
        graph,
        settings=settings(),
        list_apps=lambda: [dict(row) for row in rows],
        update_app=update,
        ready=ReadyReport(database=True, checkpointer=True, mcp=True, model_config=True),
    )
    client = TestClient(create_app(service=service, settings=settings()))
    with client:
        listed = client.get("/api/applications")
        changed = client.patch("/api/applications/1001", json={"status": "interview"})
        missing = client.patch("/api/applications/nope", json={"status": "offer"})
        bad = client.patch("/api/applications/1001", json={"status": "sent"})
    assert listed.status_code == 200
    assert listed.json()["applications"][0]["job_id"] == "1001"
    assert changed.status_code == 200
    assert changed.json()["status"] == "interview"
    assert missing.status_code == 404
    assert bad.status_code == 422
    assert writers["gmail_create_draft"].calls == []


def test_thread_list_names_the_caller_and_starts_empty() -> None:
    """The list is the caller's profile. A fresh app has no saved chats."""
    client, _writers, _wiped = _client()
    with client:
        listed = client.get("/api/threads", headers={"x-jobpilot-user": "user-a"})
        inbox = client.get("/api/inbox", headers={"x-jobpilot-user": "user-a"})
    assert listed.status_code == 200
    assert listed.json() == {"profile_id": "user-a", "threads": []}
    assert inbox.status_code == 200
    assert inbox.json()["waiting"] == []
    assert inbox.json()["stale_applications"] == []
    assert inbox.json()["proposals"] == []


def test_health_ready_and_security_headers() -> None:
    """Liveness is cheap. Readiness is the injected report. Headers are always set."""
    client, _writers, _wiped = _client()
    with client:
        health = client.get("/health")
        ready = client.get("/ready")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert health.headers["x-content-type-options"] == "nosniff"
    assert ready.status_code == 200
    assert ready.json()["checks"]["model_config"] is True


def test_ready_does_not_call_a_model(monkeypatch: Any) -> None:
    """A down database is 503, and building a model is not part of the check."""

    def forbid(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("ready called a model")

    monkeypatch.setattr("app.llm.factory.create_model", forbid)
    client, _writers, _wiped = _client(ready=ReadyReport(False, True, True, True))
    with client:
        ready = client.get("/ready", headers={"accept-language": "en"})
    assert ready.status_code == 503
    assert ready.json()["code"] == "not_ready"
    assert "not ready" in ready.json()["message"].lower()


def test_chat_interrupts_then_resume_writes_once() -> None:
    """SSE order, 409 while paused, then one approved write."""
    client, writers, _wiped = _client()
    with client:
        first = client.post("/api/chat", json={"message": "Find a backend job", "lang": "en"})
        frames = parse_sse(first.text)
        names = [name for name, _data in frames]
        assert first.status_code == 200
        assert "step" in names
        assert names.index("step") < names.index("interrupt")
        assert "done" not in names
        interrupt = next(data for name, data in frames if name == "interrupt")
        assert interrupt["type"] == "select_job"
        assert interrupt["run_id"]
        thread_id = interrupt["thread_id"]
        selected = client.post(
            f"/api/threads/{thread_id}/resume",
            json={"decision": {"type": "select", "job_id": "1001"}},
        )
        card = next(data for name, data in parse_sse(selected.text) if name == "interrupt")
        assert card["type"] == "approve_draft"
        assert [item["tool"] for item in card["actions"]] == ["gmail_create_draft", "tracker_upsert"]
        assert writers["gmail_create_draft"].calls == []
        state = client.get(f"/api/threads/{thread_id}")
        assert state.json()["status"] == "approval_required"
        # כרטיס אישור לא נענה במשפט חופשי. «another» על כרטיס בחירה כן מתחיל חיפוש מחדש
        blocked = client.post("/api/chat", json={"message": "what now", "thread_id": thread_id, "lang": "en"})
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "approval_pending"
        assert "event-stream" not in blocked.headers.get("content-type", "")
        finished = client.post(f"/api/threads/{thread_id}/resume", json={"decision": {"type": "approve"}})
        done_frames = parse_sse(finished.text)
        done_names = [name for name, _data in done_frames]
        assert "citation" in done_names
        assert "done" in done_names
        assert any(data.get("evidence_id") == "ev-1" for name, data in done_frames if name == "citation")
        assert len(writers["gmail_create_draft"].calls) == 1


def test_a_spoken_first_job_selects_and_approval_still_does_not_send() -> None:
    """'the first one' answers the card. 'approve the draft' writes once and does not send."""
    client, writers, _wiped = _client()
    with client:
        first = client.post("/api/chat", json={"message": "Find a backend job", "lang": "en"})
        interrupt = next(data for name, data in parse_sse(first.text) if name == "interrupt")
        thread_id = interrupt["thread_id"]
        spoken = client.post(
            "/api/chat",
            json={"message": "the first one", "thread_id": thread_id, "lang": "en"},
        )
        assert spoken.status_code == 200
        card = next(data for name, data in parse_sse(spoken.text) if name == "interrupt")
        assert card["type"] == "approve_draft"
        assert writers["gmail_create_draft"].calls == []
        finished = client.post(
            "/api/chat",
            json={"message": "approve the draft", "thread_id": thread_id, "lang": "en"},
        )
        done = next(data for name, data in parse_sse(finished.text) if name == "done")
        assert "not sent" in done["answer"].lower()
        assert len(writers["gmail_create_draft"].calls) == 1
        assert all("send" not in tool for tool in writers)


def test_a_stray_line_keeps_the_open_job_list() -> None:
    """A line that is not a pick asks whether to keep the list. The card stays open."""
    client, _writers, _wiped = _client()
    with client:
        first = client.post("/api/chat", json={"message": "Find a backend job", "lang": "en"})
        interrupt = next(data for name, data in parse_sse(first.text) if name == "interrupt")
        thread_id = interrupt["thread_id"]
        stray = client.post(
            "/api/chat",
            json={"message": "another", "thread_id": thread_id, "lang": "en"},
        )
        frames = parse_sse(stray.text)
        card = next(data for name, data in frames if name == "interrupt")
        assert stray.status_code == 200
        assert card["type"] == "select_job"
        assert "keep the current list" in str(card.get("question") or "").lower()
        state = client.get(f"/api/threads/{thread_id}")
        assert state.json()["pending"]["type"] == "select_job"


def test_errors_follow_the_request_language() -> None:
    """The code stays English. The sentence follows Accept-Language."""
    client, _writers, _wiped = _client()
    with client:
        hebrew = client.get("/api/threads/missing", headers={"accept-language": "he"})
        english = client.get("/api/threads/missing", headers={"accept-language": "en"})
        invalid = client.post("/api/chat", json={}, headers={"accept-language": "he"})
    assert hebrew.status_code == 404
    assert hebrew.json()["code"] == "thread_not_found"
    assert "לא נמצאה" in hebrew.json()["message"]
    assert english.json()["message"] != hebrew.json()["message"]
    assert "not found" in english.json()["message"].lower()
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_request"
    assert "התשובה" in invalid.json()["message"] or "לא" in invalid.json()["message"]


def test_each_user_has_a_separate_usage_total() -> None:
    """Each caller is billed for their own runs. Another id stays at zero."""
    # כל קריאת מודל מתוסרטת צורכת שתי תשובות. שלוש שיחות צריכות שלושה זוגות.
    ports, _writers = deps_for(
        intent("apply"),
        fit(),
        intent("apply"),
        fit(),
        intent("apply"),
        fit(),
        cost_per_call=0.02,
    )
    graph = build_graph(ports)
    chosen = settings()
    service = JobPilotService(
        graph,
        settings=chosen,
        usage=MemoryUsage(),
        audit_rows=lambda: [],
        wipe_profile=lambda: {"chroma_deleted": 0, "tracker_deleted": 0},
        ready=ReadyReport(database=True, checkpointer=True, mcp=True, model_config=True),
    )
    client = TestClient(create_app(service=service, settings=chosen))
    with client:
        first = client.post("/api/chat", json={"message": "Find a backend job", "user_id": "user-a"})
        other = client.post("/api/chat", json={"message": "Find a backend job", "user_id": "user-b"})
        again = client.post("/api/chat", json={"message": "Find a backend job", "user_id": "user-a"})
        usage_a = client.get("/api/usage", headers={"x-jobpilot-user": "user-a"})
        usage_b = client.get("/api/usage", headers={"x-jobpilot-user": "user-b"})
        usage_c = client.get("/api/usage", headers={"x-jobpilot-user": "user-c"})
    assert first.status_code == 200
    assert other.status_code == 200
    assert again.status_code == 200
    assert usage_a.json() == {"profile_id": "user-a", "cost_usd": 0.04, "model_calls": 2, "run_count": 2}
    assert usage_b.json() == {"profile_id": "user-b", "cost_usd": 0.02, "model_calls": 1, "run_count": 1}
    assert usage_c.json()["run_count"] == 0
    assert usage_c.json()["cost_usd"] == 0.0


def test_rate_limit_ignores_a_client_supplied_user_id() -> None:
    """A new user_id does not mint a new bucket. The connection address is the key."""
    client, _writers, _wiped = _client(rate=1)
    with client:
        own = client.post("/api/chat", json={"message": "Find a backend job", "user_id": "user-a"})
        blocked = client.post("/api/chat", json={"message": "Find a backend job", "user_id": "user-a"})
        other = client.post("/api/chat", json={"message": "Find a backend job", "user_id": "user-b"})
    assert own.status_code == 200
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert other.status_code == 429


def test_rate_limit_uses_the_bucket() -> None:
    """The third chat in the same minute is 429. The body is the error table, not a stream."""
    client, _writers, _wiped = _client(rate=2)
    with client:
        first = client.post("/api/chat", json={"message": "Find a backend job"})
        second = client.post("/api/chat", json={"message": "Find a backend job"})
        third = client.post("/api/chat", json={"message": "Find a backend job"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.json()["code"] == "rate_limited"


def test_a_greeting_answers_without_starting_a_flow() -> None:
    """Hi is answered from the catalog. No supervisor step and no tool run."""
    client, writers, _wiped = _client()
    with client:
        response = client.post("/api/chat", json={"message": "היי", "lang": "he"})
    events = parse_sse(response.text)
    names = [name for name, _data in events]
    assert "step" not in names
    assert "interrupt" not in names
    assert events[-1][0] == "done"
    assert "שלום" in events[-1][1]["answer"]
    assert writers["gmail_create_draft"].calls == []
    with client:
        follow = client.post(
            "/api/chat",
            json={"message": "מצא משרה", "lang": "he", "thread_id": events[0][1]["thread_id"]},
        )
    assert follow.status_code == 200
    assert "step" in [name for name, _data in parse_sse(follow.text)]


def test_a_document_may_exceed_the_chat_body_cap() -> None:
    """Chat stays small. A PDF upload is allowed past that cap and reaches the store."""
    seen: dict[str, int] = {}

    def store(name: str, raw: bytes) -> dict[str, object]:
        seen["size"] = len(raw)
        return {"filename": name, "changed": 1}

    client, _writers, _wiped = _client(store_document=store)
    payload = b"%PDF-1.4\n" + (b"x" * (70 * 1024))
    with client:
        response = client.post(
            "/api/profile/documents",
            files={"file": ("role.pdf", payload, "application/pdf")},
        )
    assert response.status_code == 200
    assert seen["size"] > 64 * 1024


def test_oversized_body_is_rejected() -> None:
    """The size check happens before the route, in English when asked."""
    client, _writers, _wiped = _client()
    with client:
        response = client.post(
            "/api/chat",
            content=b"x" * (64 * 1024 + 1),
            headers={"content-type": "application/json", "accept-language": "en"},
        )
    assert response.status_code == 413
    assert response.json()["code"] == "request_too_large"
    assert "too large" in response.json()["message"].lower()
    assert response.headers["x-content-type-options"] == "nosniff"


def test_api_key_locks_private_routes_and_ignores_the_client_user() -> None:
    """A configured key is required. Health stays open. The client cannot pick another profile."""
    from starlette.requests import Request

    from app.api.deps import request_profile

    key = "api-test-key-not-a-secret-value"
    client, _writers, _wiped = _client(api_key=key)
    locked = settings(api_key=SecretStr(key))
    scope = {"type": "http", "headers": [(b"x-jobpilot-user", b"someone-else")], "method": "GET", "path": "/"}
    assert request_profile(Request(scope), locked, "someone-else") == locked.profile_id
    with client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/access").json() == {"required": True}
        assert client.get("/api/audit").status_code == 401
        assert client.get("/api/audit").json()["code"] == "unauthorized"
        opened = client.get("/api/audit", headers={"x-jobpilot-key": key})
    assert opened.status_code == 200


def test_audit_and_profile_wipe_are_explicit() -> None:
    """Audit is readable. Wipe runs only when the client asks."""
    client, _writers, wiped = _client()
    with client:
        rows = client.get("/api/audit")
        deleted = client.delete("/api/profile/data")
    assert rows.status_code == 200
    assert rows.json()["rows"][0]["tool_name"] == "gmail_create_draft"
    assert "detail" not in rows.json()["rows"][0]
    assert deleted.json() == {"chroma_deleted": 2, "tracker_deleted": 1}
    assert wiped["calls"] == 1


def test_profile_document_upload_is_an_explicit_user_action() -> None:
    """A client file is stored only when the user uploads it. A bad type is refused."""
    from app.errors import DocumentRejectedError

    seen: dict[str, bytes] = {}

    def store(name: str, raw: bytes) -> dict[str, object]:
        seen["name"] = raw
        return {"filename": name, "changed": 1}

    client, _writers, _wiped = _client(store_document=store)
    with client:
        saved = client.post(
            "/api/profile/documents",
            files={"file": ("note.md", b"# Role\n\nBuilt APIs.", "text/markdown")},
        )
    assert saved.status_code == 200
    assert saved.json()["filename"] == "note.md"
    assert b"Built APIs" in seen["name"]

    def reject(_name: str, _raw: bytes) -> dict[str, object]:
        raise DocumentRejectedError

    rejected_client, _writers, _wiped = _client(store_document=reject)
    with rejected_client:
        rejected = rejected_client.post(
            "/api/profile/documents",
            files={"file": ("photo.png", b"not-text", "image/png")},
        )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "document"


def test_home_page_is_hebrew_rtl() -> None:
    """The static page starts in Hebrew and names a Hebrew-capable font."""
    client, _writers, _wiped = _client()
    with client:
        page = client.get("/")
        script = client.get("/static/app.js")
    assert page.status_code == 200
    assert 'lang="he"' in page.text
    assert 'dir="rtl"' in page.text
    assert "Heebo" in page.text
    assert "aria-live" in page.text
    assert script.status_code == 200


def test_chunked_body_over_the_cap_is_rejected() -> None:
    """A body without Content-Length is still capped. The route never sees the overflow."""
    import asyncio

    client, _writers, _wiped = _client()
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        step = int(getattr(receive, "step", 0))
        receive.step = step + 1  # type: ignore[attr-defined]
        if step == 0:
            return {"type": "http.request", "body": b"x" * 40_000, "more_body": True}
        if step == 1:
            return {"type": "http.request", "body": b"y" * 30_000, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/chat",
        "raw_path": b"/api/chat",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json"), (b"accept-language", b"en")],
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8000),
    }
    asyncio.run(client.app(scope, receive, send))
    assert sent[0]["status"] == 413
    assert b"request_too_large" in sent[1]["body"]


def test_unhandled_error_keeps_security_and_cors_headers() -> None:
    """A 500 still carries the security headers and CORS, and hides the exception text."""
    client, _writers, _wiped = _client()

    @client.app.get("/boom-for-test")
    def boom() -> None:
        raise RuntimeError("secret detail from the test")

    with client:
        response = client.get("/boom-for-test", headers={"origin": "http://127.0.0.1:3000"})
    assert response.status_code == 500
    assert response.json()["code"] == "internal"
    assert "secret detail" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" in response.headers
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"


def test_every_private_route_rejects_a_missing_key() -> None:
    """Auth is on the router. A route under /api that is not public returns 401 without the key."""
    key = "api-test-key-not-a-secret-value"
    client, _writers, _wiped = _client(api_key=key)
    public = {"/health", "/ready", "/api/access", "/api/messages/{lang}", "/"}
    with client:
        for route in client.app.routes:
            path = getattr(route, "path", "")
            methods = getattr(route, "methods", None) or set()
            if not path.startswith("/api") or path in public:
                continue
            for method in methods:
                if method in {"HEAD", "OPTIONS"}:
                    continue
                url = path.replace("{thread_id}", "t1").replace("{lang}", "he")
                kwargs: dict[str, Any] = {}
                if "documents" in path:
                    kwargs["files"] = {"file": ("note.md", b"hello", "text/markdown")}
                elif method == "POST" and "resume" in path:
                    kwargs["json"] = {"decision": {"type": "cancel"}}
                elif method == "POST":
                    kwargs["json"] = {"message": "hello"}
                response = client.request(method, url, **kwargs)
                assert response.status_code == 401, (method, path, response.status_code)


def test_buckets_stay_bounded() -> None:
    """Random keys cannot grow the limiter without a ceiling."""
    from app.api.rate_limit import TokenBucketLimiter

    limiter = TokenBucketLimiter(20, max_buckets=3)
    for index in range(10):
        assert limiter.allow(f"ip:{index}") is True
    assert limiter.bucket_count() <= 3


def test_delete_documents_removes_profile_chunks(tmp_path: Path) -> None:
    """The privacy helper clears the evidence collection and leaves it empty."""
    chosen = Settings(
        _env_file=None,
        embedding_model="offline:demo",
        chroma_persist_dir=str(tmp_path / "chroma"),
        chroma_collection="wipe-test",
        profile_dir=str(_ROOT / "data" / "profile"),
        hebrew_nlp_providers=["rules"],
    )  # type: ignore[arg-type]
    index_profile(chosen)
    assert delete_documents(chosen) > 0
    assert delete_documents(chosen) == 0
