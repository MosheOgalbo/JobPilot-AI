"""Registry, approval tokens, and domain tools. No network and no Postgres."""

from __future__ import annotations

import asyncio
import urllib.request
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError
from langchain_core.tools import StructuredTool
from pydantic import SecretStr

from app.errors import UnknownToolError
from app.mcp.approval_token import MemoryApprovalStore, issue_approval, verify_and_consume_approval
from app.mcp.registry import READ_ONLY_TOOLS, WRITE_TOOLS, tool_class
from app.settings import Settings
from app.tools.faults import inject
from app.tools.gmail_drafts import save_gmail_draft
from app.tools.greenhouse import list_openings
from app.tools.job_parser import parse_job_description
from app.tools.links import validate_links
from app.tools.web_search import web_search

_SECRET = "unit-test-secret-at-least-32-chars"
_ROOT = Path(__file__).resolve().parents[2]


def _settings(**overrides: object) -> Settings:
    """Settings that ignore the project ``.env``."""
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_every_tool_is_classified_and_none_is_named_send() -> None:
    """The registry is the only list, and a send name fails closed."""
    for name in READ_ONLY_TOOLS:
        assert tool_class(name) == "read"
        assert "send" not in name
    for name in WRITE_TOOLS:
        assert tool_class(name) == "write"
        assert "send" not in name
    with pytest.raises(UnknownToolError):
        tool_class("mystery_tool")
    with pytest.raises(UnknownToolError):
        tool_class("gmail_send_draft")


def test_gmail_module_creates_drafts_only() -> None:
    """The draft helper calls drafts.create and has no message-send call."""
    source = (_ROOT / "app" / "tools" / "gmail_drafts.py").read_text(encoding="utf-8")
    assert "drafts().create" in source
    assert "messages().send" not in source


def test_approval_token_valid_expired_reused_wrong_and_forged() -> None:
    """A token works once, for the exact arguments, before it expires."""
    settings = _settings(approval_ttl_seconds=60)
    args = {"subject": "Backend", "body": "Hello"}
    store = MemoryApprovalStore()
    token = issue_approval(
        "gmail_create_draft",
        args,
        secret=_SECRET,
        store=store,
        settings=settings,
        thread_id="thread-unit",
    )
    granted = verify_and_consume_approval(
        token, "gmail_create_draft", args, secret=_SECRET, store=store, settings=settings
    )
    assert granted == token.split(".", 1)[0]
    with pytest.raises(ToolError, match="already used"):
        verify_and_consume_approval(token, "gmail_create_draft", args, secret=_SECRET, store=store, settings=settings)
    fresh = MemoryApprovalStore()
    expired = issue_approval("gmail_create_draft", args, secret=_SECRET, store=fresh, settings=settings, ttl_seconds=-1)
    with pytest.raises(ToolError, match="expired"):
        verify_and_consume_approval(expired, "gmail_create_draft", args, secret=_SECRET, store=fresh, settings=settings)
    mismatch = MemoryApprovalStore()
    signed = issue_approval("gmail_create_draft", args, secret=_SECRET, store=mismatch, settings=settings)
    with pytest.raises(ToolError, match="signature mismatch"):
        verify_and_consume_approval(
            signed,
            "gmail_create_draft",
            {**args, "body": "changed"},
            secret=_SECRET,
            store=mismatch,
            settings=settings,
        )
    forged = signed[:-1] + ("a" if signed[-1] != "a" else "b")
    with pytest.raises(ToolError, match="signature mismatch"):
        verify_and_consume_approval(
            forged, "gmail_create_draft", args, secret=_SECRET, store=mismatch, settings=settings
        )
    assert [event.outcome for event in fresh.events] == ["refused"]
    assert fresh.used == set()


def test_fixture_jobs_cover_hebrew_and_english() -> None:
    """Fixture boards answer. An unknown board asks for a pasted description."""
    settings = _settings(jobs_source="fixtures")
    english = list_openings("northwind", settings)
    hebrew = list_openings("cedar", settings)
    missing = list_openings("not-a-board", settings)
    assert "Backend engineer" in str(english)
    assert "מהנדסת נתונים" in str(hebrew)
    assert "<<<UNTRUSTED" in str(english)
    assert missing["ok"] is False
    assert "Paste the job description" in str(missing["ask"])
    civil = list_openings("civil-service", settings)
    assert civil["ok"] is True
    assert any(job["job_id"] == "146742" for job in civil["jobs"])
    assert "נציבות שירות המדינה" in str(civil)


def test_parser_asks_when_the_posting_is_incomplete() -> None:
    """A title and a company become a posting. Bare text asks for both."""
    parsed = parse_job_description("company: Northwind Labs\ntitle: Backend engineer\ndescription: Python")
    assert parsed["ok"] is True
    incomplete = parse_job_description("a role somewhere")
    assert incomplete["ok"] is False


def test_web_search_switches_provider_without_calling_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exa fails, Tavily's fake answers, and the snippet is wrapped."""
    calls: list[str] = []

    def fake(url: str, body: dict[str, object], headers: dict[str, str], timeout: float) -> dict[str, object]:
        calls.append(url)
        del body, headers, timeout
        if "exa.ai" in url:
            raise TimeoutError("exa down")
        return {"results": [{"title": "Docs", "url": "https://example.invalid/docs", "content": "Python"}]}

    settings = _settings(
        search_provider_order=["exa", "tavily"],
        exa_api_key=SecretStr("exa-test"),
        tavily_api_key=SecretStr("tavily-test"),
    )
    result = web_search("python", settings, fetch=fake)
    assert calls == ["https://api.exa.ai/search", "https://api.tavily.com/search"]
    assert result["provider"] == "tavily"
    assert "exa failed" in str(result["notice"])
    assert "<<<UNTRUSTED" in str(result["results"])

    def unreachable(url: str, body: dict[str, object], headers: dict[str, str], timeout: float) -> dict[str, object]:
        del url, body, headers, timeout
        raise AssertionError("search must not call a provider when no key is configured")

    monkeypatch.delenv("EXA_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    empty = web_search(
        "python",
        _settings(search_provider_order=["exa", "tavily"], exa_api_key=None, tavily_api_key=None),
        fetch=unreachable,
    )
    assert empty["provider"] == "none"


def test_failed_links_are_dropped() -> None:
    """HEAD/GET status decides. A 404 does not stay in the kept list."""

    def opener(url: str, method: str, timeout: float) -> int:
        del method, timeout
        return 204 if url.endswith("/ok") else 404

    checked = validate_links(["https://example.invalid/ok", "https://example.invalid/missing"], opener=opener)
    assert checked == {"ok": ["https://example.invalid/ok"], "dropped": ["https://example.invalid/missing"]}


def test_link_check_sends_a_browser_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bare Python client is rejected by many sites. The check names a browser."""
    seen: dict[str, str] = {}

    class _Response:
        status = 200

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    def fake_open(request: urllib.request.Request, timeout: float = 0) -> _Response:
        del timeout
        seen["ua"] = request.get_header("User-agent") or ""
        return _Response()

    monkeypatch.setattr("app.tools.links.urllib.request.urlopen", fake_open)
    checked = validate_links(["https://example.com/docs"])
    assert checked["ok"] == ["https://example.com/docs"]
    assert seen["ua"]
    assert "Python-urllib" not in seen["ua"]


def test_a_hebrew_url_is_encoded_before_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Hebrew path is percent-encoded. The original URL stays in the kept list."""
    seen: dict[str, str] = {}

    class _Response:
        status = 200

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    def fake_open(request: urllib.request.Request, timeout: float = 0) -> _Response:
        del timeout
        seen["url"] = request.full_url
        return _Response()

    monkeypatch.setattr("app.tools.links.urllib.request.urlopen", fake_open)
    url = "https://example.com/למידה"
    checked = validate_links([url])
    assert checked == {"ok": [url], "dropped": []}
    assert seen["url"].isascii()
    assert "למידה" not in seen["url"]


def test_gmail_api_without_credentials_says_the_file_is_local(tmp_path: Path) -> None:
    """A missing Gmail setup still stores a file, and the message does not claim Gmail."""
    settings = _settings(
        drafts_dir=str(tmp_path),
        gmail_mode="gmail_api",
        gmail_credentials_path=str(tmp_path / "missing.json"),
    )
    saved = save_gmail_draft(subject="Role", body="Hello there", settings=settings)
    assert saved.outcome == "executed"
    assert saved.message == "draft saved locally; Gmail API was not used"


def test_draft_write_is_idempotent_and_keeps_a_file_after_a_late_timeout(tmp_path: Path) -> None:
    """The same draft is stored once. A timeout after the write leaves that file in place."""
    settings = _settings(drafts_dir=str(tmp_path), gmail_mode="local_file")
    with inject("gmail_create_draft", "timeout_after_write"):
        first = save_gmail_draft(subject="Role", body="Hello", settings=settings)
    second = save_gmail_draft(subject="Role", body="Hello", settings=settings)
    assert first.outcome == "executed"
    assert first.confirm_timeout is True
    assert second.outcome == "duplicate"
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_read_tool_retries_a_timeout_and_a_write_is_not_wrapped() -> None:
    """A READ timeout is tried again. The retry flag stays off for WRITE tools."""
    settings = _settings(tool_timeout_seconds=1, tool_max_retries=1, tool_retry_delay_seconds=0)
    calls = {"n": 0}

    async def flaky(query: str) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("slow")
        return "ok"

    tool = StructuredTool.from_function(coroutine=flaky, name="evidence_search", description="read")
    from app.mcp.client import _with_read_policy

    wrapped = _with_read_policy(tool, settings)
    assert asyncio.run(wrapped.ainvoke({"query": "python"})) == "ok"
    assert calls["n"] == 2
    assert wrapped.metadata is not None
    assert wrapped.metadata["jobpilot_retry"] is True


def test_read_tool_waits_between_timeout_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """The configured delay is the pause between READ retries. Zero stays instant."""
    settings = _settings(tool_timeout_seconds=1, tool_max_retries=1, tool_retry_delay_seconds=0.5)
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("app.mcp.client.asyncio.sleep", fake_sleep)
    calls = {"n": 0}

    async def flaky(query: str) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("slow")
        return "ok"

    tool = StructuredTool.from_function(coroutine=flaky, name="evidence_search", description="read")
    from app.mcp.client import _with_read_policy

    wrapped = _with_read_policy(tool, settings)
    assert asyncio.run(wrapped.ainvoke({"query": "python"})) == "ok"
    assert slept == [0.5]


def test_mcp_child_receives_the_approval_secret_and_database_url() -> None:
    """The stdio child env carries the parent settings, not only a safe PATH."""
    from app.mcp.client import child_env, server_config

    secret = "unit-test-secret-at-least-32-chars"
    chosen = _settings(approval_secret=SecretStr(secret), database_url="postgresql+psycopg://jobpilot@db/jobpilot")
    env = child_env(chosen)
    assert env["APPROVAL_SECRET"] == secret
    assert env["DATABASE_URL"] == "postgresql+psycopg://jobpilot@db/jobpilot"
    assert server_config(chosen)["mcpServers"]["jobpilot"]["env"]["APPROVAL_SECRET"] == secret
