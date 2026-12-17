"""Retry then fallback, with fake models. No key and no network."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.errors import ConfigurationError, ProviderUnavailableError
from app.llm.provider import (
    build_model_middleware,
    build_resilient_runnable,
    call_structured,
    invoke_checked,
    reset_telemetry,
    should_retry_model,
    translate_provider_error,
)
from app.settings import Settings
from tests.scripted_model import FailingChatModel, FakeProviderError, scripted, tool_call_message


class Answer(BaseModel):
    """Tiny schema for the structured-output path."""

    text: str


@pytest.fixture(autouse=True)
def _reset_counters() -> None:
    """Counters are process-wide. Each test starts from zero."""
    reset_telemetry()


def _settings(**overrides: object) -> Settings:
    """Fast settings: no pause between retries, and no project ``.env``."""
    values: dict[str, object] = {
        "model_name": "offline:demo",
        "light_model_name": "",
        "fallback_model_names": [],
        "fallback_enabled": True,
        "model_max_retries": 2,
        "model_retry_initial_delay_seconds": 0,
        "model_retry_backoff_factor": 2,
        "langsmith_tracing": False,
        "openai_api_key": None,
        "anthropic_api_key": None,
    }
    values.update(overrides)
    return Settings(**values, _env_file=None)


def _primary(
    status_code: int,
    *,
    fail_times: int = 10**6,
    reply: str = "primary ok",
    error_message: str = "fake provider error",
    error_code: str | None = None,
) -> FailingChatModel:
    """A primary double. Status 408 is a timeout; anything else is an HTTP-shaped error."""
    return FailingChatModel(
        messages=iter([AIMessage(content=reply)]),
        fail_times=fail_times,
        status_code=status_code,
        name="primary-fake",
        error_message=error_message,
        error_code=error_code,
    )


def _run_agent(
    settings: Settings,
    primary: FailingChatModel,
    fallback: Any,
    sink: list[dict[str, Any]],
) -> Any:
    """One user turn through the agent middleware stack."""
    agent = create_agent(
        model=primary,
        tools=[],
        middleware=build_model_middleware(
            settings,
            fallbacks=[fallback] if fallback is not None else [],
            primary_name="primary-fake",
            sink=sink,
        ),
    )
    return invoke_checked(agent, {"messages": [{"role": "user", "content": "hello"}]})


def _ok(sink: list[dict[str, Any]]) -> dict[str, Any]:
    """The successful telemetry event."""
    return next(event for event in sink if event["ok"])


def test_timeout_twice_then_primary_succeeds() -> None:
    """Two timeouts and a third call stay on the primary. Attempts is 3."""
    primary = _primary(408, fail_times=2)
    fallback = scripted("should not run")
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    result = _run_agent(_settings(), primary, fallback, sink)
    assert result["messages"][-1].content == "primary ok"
    assert primary.calls == 3
    assert fallback.calls == 0
    event = _ok(sink)
    assert event["attempts"] == 3
    assert event["fallback_used"] is False
    assert event["model_used"] == "primary-fake"


def test_rate_limit_retries_then_falls_back() -> None:
    """A 429 is retried ``MODEL_MAX_RETRIES`` times, then the fallback answers."""
    primary = _primary(429)
    fallback = scripted("from the fallback (not AI)")
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    settings = _settings(model_max_retries=2)
    result = _run_agent(settings, primary, fallback, sink)
    assert result["messages"][-1].content == "from the fallback (not AI)"
    assert primary.calls == settings.model_max_retries + 1
    assert fallback.calls == 1
    assert _ok(sink)["fallback_used"] is True


def test_unauthorized_is_not_retried_or_fell_back() -> None:
    """A 401 becomes ConfigurationError after a single primary call."""
    primary = _primary(401, error_message="sk-supersecretvalue123")
    fallback = scripted("should not run")
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    with pytest.raises(ConfigurationError, match="HTTP 401") as caught:
        _run_agent(_settings(), primary, fallback, sink)
    assert primary.calls == 1
    assert fallback.calls == 0
    assert "sk-supersecretvalue123" not in str(caught.value)
    assert all("sk-supersecretvalue123" not in str(event) for event in sink)


def test_both_models_down_raises_provider_unavailable() -> None:
    """When the fallback is down too, the caller gets ProviderUnavailableError."""
    primary = _primary(503)
    fallback = FailingChatModel(messages=iter([]), status_code=503, name="fallback-fake")
    sink: list[dict[str, Any]] = []
    with pytest.raises(ProviderUnavailableError):
        _run_agent(_settings(model_max_retries=2), primary, fallback, sink)
    assert primary.calls == 3
    assert fallback.calls == 3


def test_provider_does_not_import_the_private_fallback_sanitizer() -> None:
    """Fallback switches the model without LangChain's private helper."""
    source = Path(__file__).resolve().parents[2].joinpath("app/llm/provider.py").read_text(encoding="utf-8")
    assert "_sanitize_request_for_fallback" not in source


def test_fallback_disabled_does_not_call_the_other_model() -> None:
    """``FALLBACK_ENABLED=false`` keeps the request on the primary."""
    primary = _primary(429)
    fallback = scripted("should not run")
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    settings = _settings(fallback_enabled=False, model_max_retries=2)
    agent = create_agent(
        model=primary,
        tools=[],
        middleware=build_model_middleware(settings, fallbacks=[], primary_name="primary-fake", sink=sink),
    )
    with pytest.raises(ProviderUnavailableError):
        invoke_checked(agent, {"messages": [{"role": "user", "content": "hello"}]})
    assert primary.calls == 3
    assert fallback.calls == 0


def test_telemetry_records_model_used_and_fallback_reason(caplog: pytest.LogCaptureFixture) -> None:
    """The success event names the model that answered and why the primary was left."""
    primary = _primary(429)
    fallback = scripted("from the fallback (not AI)")
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    with caplog.at_level(logging.INFO, logger="jobpilot.llm"):
        _run_agent(_settings(), primary, fallback, sink)
    assert any(record.getMessage().startswith("model_fallback") for record in caplog.records)
    event = _ok(sink)
    assert event["model_used"] == "fallback-fake"
    assert event["model_requested"] == "primary-fake"
    assert event["fallback_reason"] == "FakeProviderError:429"
    assert "fake provider error" not in str(event["fallback_reason"])
    assert isinstance(event["latency_ms"], float)


def test_structured_runnable_falls_back_after_retries() -> None:
    """The same retry-then-fallback path works for a schema on a bare runnable."""
    primary = _primary(429)
    fallback = scripted(tool_call_message("Answer", text="from fallback"))
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    settings = _settings(model_max_retries=2)
    runnable = build_resilient_runnable(settings, "main", Answer, primary=primary, fallbacks=[fallback], sink=sink)
    parsed = invoke_checked(runnable, "hello")
    assert isinstance(parsed, Answer)
    assert parsed.text == "from fallback"
    assert primary.calls == 3
    assert fallback.calls == 1
    assert _ok(sink)["fallback_used"] is True
    assert _ok(sink)["model_used"] == "fallback-fake"


def test_insufficient_quota_is_configuration_and_not_retried() -> None:
    """A 429 with code ``insufficient_quota`` fails fast."""
    error = FakeProviderError(429, code="insufficient_quota")
    assert should_retry_model(error) is False
    translated = translate_provider_error(error)
    assert isinstance(translated, ConfigurationError)
    primary = _primary(429, error_code="insufficient_quota")
    fallback = scripted("should not run")
    fallback.name = "fallback-fake"
    sink: list[dict[str, Any]] = []
    with pytest.raises(ConfigurationError, match="no credit"):
        _run_agent(_settings(), primary, fallback, sink)
    assert primary.calls == 1
    assert fallback.calls == 0


def test_structured_repairs_then_returns_the_schema() -> None:
    """Two bad replies are sent back. The third reply fills the schema."""
    model = scripted("nope", "still nope", tool_call_message("Answer", text="repaired"))
    model.name = "primary-fake"
    parsed = call_structured(_settings(fallback_enabled=False), "main", Answer, "hello", primary=model, fallbacks=[])
    assert parsed.text == "repaired"
    assert model.calls == 3


def test_structured_repair_budget_returns_an_empty_object() -> None:
    """After two repairs the result is an empty string, not another model call."""
    model = scripted("nope", "nope", "nope", "would be a fourth call")
    model.name = "primary-fake"
    parsed = call_structured(
        _settings(fallback_enabled=False),
        "main",
        Answer,
        "hello",
        max_repairs=9,
        primary=model,
        fallbacks=[],
    )
    assert parsed.text == ""
    assert model.calls == 3
