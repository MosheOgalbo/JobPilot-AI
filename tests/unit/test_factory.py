"""Factory, offline model, embeddings, and the cost table. No network."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.errors import ConfigurationError
from app.llm.embeddings import OfflineHashEmbeddings, create_embeddings
from app.llm.factory import AGENT_MODELS, create_agent_models, create_model, create_model_by_name
from app.llm.offline_model import OfflineDemoModel
from app.llm.pricing import estimate_cost_usd
from app.settings import Settings

_ROOT = Path(__file__).resolve().parents[2]
_SECRET = "sk-supersecretvalue123"


def _settings(**overrides: object) -> Settings:
    """Settings that ignore the project ``.env`` and any real key."""
    values: dict[str, object] = {
        "model_name": "offline:demo",
        "light_model_name": "",
        "fallback_model_names": [],
        "fallback_enabled": True,
        "embedding_model": "offline:demo",
        "openai_api_key": None,
        "anthropic_api_key": None,
        "langsmith_tracing": False,
    }
    values.update(overrides)
    return Settings(**values, _env_file=None)


def test_offline_model_is_deterministic_and_labelled() -> None:
    """The stand-in echoes the user text and says it is not AI."""
    model = create_model(_settings(), "main")
    assert isinstance(model, OfflineDemoModel)
    assert model.bind_tools([]) is model
    first = model.invoke("שלום")
    second = model.invoke("שלום")
    assert first.content == second.content
    assert "not AI" in str(first.content)
    assert "שלום" in str(first.content)


def test_light_role_uses_its_own_name() -> None:
    """A light name is a separate offline model. An empty one falls back to main."""
    light = create_model(_settings(light_model_name="offline:demo"), "light")
    assert isinstance(light, OfflineDemoModel)
    main = create_model(_settings(light_model_name=""), "light")
    assert isinstance(main, OfflineDemoModel)


def test_unknown_provider_fails_before_a_client_is_built() -> None:
    """A prefix we do not know is a configuration error, and the key stays out of it."""
    settings = _settings(model_name="nope:model", openai_api_key=SecretStr(_SECRET))
    with pytest.raises(ConfigurationError, match="Unknown model provider") as caught:
        create_model(settings, "main")
    assert _SECRET not in str(caught.value)


def test_missing_openai_key_fails_before_the_network() -> None:
    """An OpenAI name without a key never reaches ``init_chat_model``."""
    settings = _settings(model_name="openai:gpt-5-nano", openai_api_key=None)
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY") as caught:
        create_model_by_name(settings, "openai:gpt-5-nano")
    assert _SECRET not in str(caught.value)


def test_keyed_model_is_built_with_sdk_retries_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """The factory passes the key, the timeout, and ``max_retries=0``."""
    captured: dict[str, object] = {}

    def fake_init(name: str, **kwargs: object) -> OfflineDemoModel:
        captured["name"] = name
        captured["kwargs"] = kwargs
        return OfflineDemoModel()

    monkeypatch.setattr("langchain.chat_models.init_chat_model", fake_init)
    settings = _settings(
        model_name="openai:gpt-5-nano",
        openai_api_key=SecretStr(_SECRET),
        model_timeout_seconds=12,
        reasoning_effort="low",
    )
    create_model(settings, "main")
    assert captured["name"] == "openai:gpt-5-nano"
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["max_retries"] == 0
    assert kwargs["timeout"] == 12
    assert kwargs["api_key"] == _SECRET
    assert kwargs["reasoning_effort"] == "low"


def test_gpt6_names_receive_reasoning_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    """gpt-6 accepts the same reasoning argument the factory already sends to gpt-5."""
    captured: dict[str, object] = {}

    def fake_init(name: str, **kwargs: object) -> OfflineDemoModel:
        captured["name"] = name
        captured["kwargs"] = kwargs
        return OfflineDemoModel()

    monkeypatch.setattr("langchain.chat_models.init_chat_model", fake_init)
    settings = _settings(
        model_name="openai:gpt-6.1-terra",
        light_model_name="openai:gpt-6-luna",
        openai_api_key=SecretStr(_SECRET),
        reasoning_effort="low",
    )
    create_model(settings, "main")
    create_model(settings, "light")
    assert captured["name"] == "openai:gpt-6-luna"
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["reasoning_effort"] == "low"


def test_agent_table_sets_effort_and_skips_temperature_while_reasoning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Luna can be deterministic. Terra keeps low effort and does not send temperature."""
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_init(name: str, **kwargs: object) -> OfflineDemoModel:
        calls.append((name, kwargs))
        return OfflineDemoModel()

    monkeypatch.setattr("langchain.chat_models.init_chat_model", fake_init)
    settings = _settings(
        model_name="openai:gpt-6.1-terra",
        openai_api_key=SecretStr(_SECRET),
        reasoning_effort="high",
    )
    built = create_agent_models(settings)
    assert set(built) == set(AGENT_MODELS)
    luna = [kwargs for name, kwargs in calls if name == "openai:gpt-6-luna"]
    terra = [kwargs for name, kwargs in calls if name == "openai:gpt-6.1-terra"]
    luna_specs = [spec for spec in AGENT_MODELS.values() if spec["model"] == "gpt-6-luna"]
    assert [item["reasoning_effort"] for item in luna] == [spec["reasoning_effort"] for spec in luna_specs]
    assert sum("temperature" in item for item in luna) == sum("temperature" in spec for spec in luna_specs)
    assert all(item["reasoning_effort"] == "low" for item in terra)
    assert all("temperature" not in item for item in terra)
    offline = create_agent_models(_settings())
    assert all(isinstance(model, OfflineDemoModel) for model in offline.values())


def test_reasoning_effort_is_not_sent_to_anthropic(monkeypatch: pytest.MonkeyPatch) -> None:
    """Anthropic does not accept the OpenAI reasoning argument."""
    captured: dict[str, object] = {}

    def fake_init(name: str, **kwargs: object) -> OfflineDemoModel:
        captured["kwargs"] = kwargs
        return OfflineDemoModel()

    monkeypatch.setattr("langchain.chat_models.init_chat_model", fake_init)
    settings = _settings(
        model_name="anthropic:claude-sonnet",
        anthropic_api_key=SecretStr("anthropic-test-key"),
        reasoning_effort="high",
    )
    create_model(settings, "main")
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert "reasoning_effort" not in kwargs


def test_offline_embeddings_are_deterministic() -> None:
    """The hash embedder does not change between calls and is not a provider client."""
    embedder = create_embeddings(_settings())
    assert isinstance(embedder, OfflineHashEmbeddings)
    first = embedder.embed_query("python")
    assert first == embedder.embed_query("python")
    assert first != embedder.embed_query("java")
    assert len(first) == 256


def test_cost_table_is_an_estimate_not_an_invoice() -> None:
    """Known models use the local table. An unknown name costs nothing."""
    assert estimate_cost_usd("offline:demo", 1000, 1000) == 0.0
    assert estimate_cost_usd("openai:gpt-5-mini", 1_000_000, 1_000_000) == pytest.approx(2.25)
    assert estimate_cost_usd("openai:gpt-6-luna", 1_000_000, 0) == pytest.approx(0.05)
    assert estimate_cost_usd("openai:gpt-6.1-terra", 0, 1_000_000) == pytest.approx(2.50)
    assert estimate_cost_usd("missing:model", 50, 50) == 0.0


def test_provider_sdks_are_imported_only_under_app_llm() -> None:
    """``init_chat_model`` and ``import openai`` stay inside ``app/llm``."""
    pattern = re.compile(r"init_chat_model|import openai")
    hits: list[str] = []
    for path in (_ROOT / "app").rglob("*.py"):
        relative = path.relative_to(_ROOT / "app")
        if "llm" in relative.parts:
            continue
        if pattern.search(path.read_text(encoding="utf-8")):
            hits.append(str(relative))
    assert hits == []
