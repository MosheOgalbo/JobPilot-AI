"""Socket.IO chat handler. No network: a fake emitter stands in for the server."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr

from app.api.live_socket import handle_chat
from app.api.rate_limit import TokenBucketLimiter
from app.errors import ApprovalPendingError
from app.settings import Settings

_SECRET = "a" * 43


def _settings(**overrides: object) -> Settings:
    """Offline settings. The env file is not read."""
    base: dict[str, object] = {
        "model_name": "offline:demo",
        "approval_secret": SecretStr(_SECRET),
        "fallback_enabled": False,
        "fallback_model_names": [],
        "hebrew_nlp_providers": ["rules"],
        "light_model_name": "",
        "langsmith_tracing": False,
        "search_provider_order": ["exa", "tavily"],
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


class _Bus:
    """Records emits. The real server pushes these to one browser tab."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def emit(self, name: str, data: dict[str, Any], to: str | None = None) -> None:
        """Keep the event name and payload."""
        self.events.append((name, data))


class _Service:
    """A graph stand-in that yields the same event names the page already handles."""

    def __init__(self) -> None:
        self.started = 0

    async def spoken_resume(self, thread_id: str, message: str) -> None:
        """No open card."""
        return None

    async def prepare_chat(self, thread_id: str | None) -> str:
        """A fresh thread id."""
        return thread_id or "thread-1"

    def chat_payload(self, message: str, thread_id: str, run_id: str, lang: str, profile_id: str) -> dict[str, str]:
        """The handler only forwards this object into stream."""
        return {"thread_id": thread_id, "run_id": run_id, "lang": lang, "profile_id": profile_id}

    async def stream(self, payload: dict[str, str], thread_id: str, *, lang: str, run_id: str) -> Any:
        """First the job preview, then the pause."""
        self.started += 1
        yield {"event": "jobs", "data": {"jobs": [{"job_id": "dev101", "origin": "rag"}], "preview": True}}
        yield {"event": "interrupt", "data": {"type": "select_job", "thread_id": thread_id}}


class _App:
    """The bits the handler reads off the FastAPI app."""

    def __init__(self, service: _Service, settings: Settings, limiter: TokenBucketLimiter) -> None:
        self.state = type("State", (), {})()
        self.state.service = service
        self.state.settings = settings
        self.state.limiter = limiter


@pytest.mark.asyncio
async def test_socket_chat_relays_jobs_then_the_pause() -> None:
    """A chat event becomes the same jobs and interrupt names the page listens for."""
    service = _Service()
    app = _App(service, _settings(), TokenBucketLimiter(20))
    bus = _Bus()
    await handle_chat(bus, app, "sid-1", {"message": "חפש משרות", "lang": "he", "user_id": "user-1"})
    assert service.started == 1
    assert [name for name, _data in bus.events] == ["jobs", "interrupt"]
    assert bus.events[0][1]["jobs"][0]["origin"] == "rag"


@pytest.mark.asyncio
async def test_socket_chat_rejects_a_wrong_key_before_the_graph() -> None:
    """A locked server does not start a run for a bad key."""
    service = _Service()
    app = _App(service, _settings(api_key=SecretStr("expected-key")), TokenBucketLimiter(20))
    bus = _Bus()
    await handle_chat(bus, app, "sid-1", {"message": "חפש", "lang": "he", "api_key": "nope"})
    assert service.started == 0
    assert bus.events[0][0] == "error"
    assert bus.events[0][1]["code"] == "unauthorized"


@pytest.mark.asyncio
async def test_socket_chat_reports_a_pending_card_without_the_exception_text() -> None:
    """The catalog sentence is what the browser sees."""
    service = _Service()

    async def prepare_chat(thread_id: str | None) -> str:
        raise ApprovalPendingError("internal detail")

    service.prepare_chat = prepare_chat  # type: ignore[method-assign]
    app = _App(service, _settings(), TokenBucketLimiter(20))
    bus = _Bus()
    await handle_chat(bus, app, "sid-1", {"message": "עוד", "lang": "he"})
    assert bus.events[0][1]["code"] == "approval_pending"
    assert "internal detail" not in bus.events[0][1]["message"]
