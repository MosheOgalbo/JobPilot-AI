"""Settings, startup checks, and the env doctor. No network and no API key."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.config_check import (
    CI_APPROVAL_SECRET,
    format_problem_table,
    require_valid_settings,
    validate_settings_at_startup,
)
from app.errors import ConfigurationError, JobPilotError
from app.settings import LOCAL_ONLY_DB_PASSWORD, Settings

_ROOT = Path(__file__).resolve().parents[2]
_LONG_SECRET = "a" * 43


def _settings(**overrides: object) -> Settings:
    """Build settings that ignore ``.env`` and start from the offline path."""
    base: dict[str, object] = {
        "model_name": "offline:demo",
        "approval_secret": SecretStr(_LONG_SECRET),
        "fallback_enabled": False,
        "fallback_model_names": [],
        "hebrew_nlp_providers": ["rules"],
        "light_model_name": "",
        "langsmith_tracing": False,
        "search_provider_order": ["exa", "tavily"],
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def _example_keys() -> set[str]:
    """Read assignment names from ``.env.example``, skipping comments."""
    names: set[str] = set()
    for line in (_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        names.add(stripped.split("=", 1)[0].strip())
    return names


def test_env_example_vars_match_settings_fields() -> None:
    """Every documented variable is a field, and every field is documented."""
    fields = {name.upper() for name in Settings.model_fields}
    assert _example_keys() == fields


def test_offline_mode_needs_no_key() -> None:
    """``offline:demo`` starts with a long secret and no provider key."""
    problems = validate_settings_at_startup(_settings())
    assert [item for item in problems if item.severity == "error"] == []


def test_missing_openai_key_is_an_error() -> None:
    """A paid primary model without its key is reported on that key's name."""
    problems = validate_settings_at_startup(_settings(model_name="openai:gpt-5-mini", openai_api_key=None))
    assert any(item.variable == "OPENAI_API_KEY" and item.severity == "error" for item in problems)


def test_openai_key_present_is_not_an_error() -> None:
    """The key check looks at the real secret, not only at the model name."""
    problems = validate_settings_at_startup(
        _settings(model_name="openai:gpt-5-mini", openai_api_key=SecretStr("sk-test-value-not-real"))
    )
    assert not any(item.variable == "OPENAI_API_KEY" and item.severity == "error" for item in problems)


def test_bad_timeout_is_rejected() -> None:
    """A non-positive timeout fails while the settings object is built."""
    with pytest.raises(ValidationError):
        _settings(model_timeout_seconds=0)


def test_unknown_enum_is_rejected() -> None:
    """An unknown environment name fails in the typed enum, not later."""
    with pytest.raises(ValidationError):
        _settings(app_env="staging")


def test_bad_list_item_is_reported() -> None:
    """An unknown Hebrew-NLP provider is an error, and the known names stay."""
    problems = validate_settings_at_startup(_settings(hebrew_nlp_providers="rules,not-a-provider"))
    assert any(item.variable == "HEBREW_NLP_PROVIDERS" and "not-a-provider" in item.problem for item in problems)


def test_comma_and_json_lists_parse() -> None:
    """Comma-separated env text and a JSON list both become ``list[str]``."""
    from_csv = _settings(fallback_model_names="openai:gpt-5-nano, anthropic:claude")
    from_json = _settings(fallback_model_names='["openai:gpt-5-nano"]')
    assert from_csv.fallback_model_names == ["openai:gpt-5-nano", "anthropic:claude"]
    assert from_json.fallback_model_names == ["openai:gpt-5-nano"]


def test_short_secret_is_an_error() -> None:
    """A secret shorter than 32 characters does not start the app."""
    problems = validate_settings_at_startup(_settings(approval_secret=SecretStr("too-short")))
    assert any(item.variable == "APPROVAL_SECRET" and item.severity == "error" for item in problems)


def test_prod_rejects_the_offline_stand_in() -> None:
    """Production does not start on the labelled stand-in, and readiness agrees."""
    from app.service import model_configured

    problems = validate_settings_at_startup(
        _settings(app_env="prod", api_key=SecretStr("k" * 32), approval_secret=SecretStr("x" * 32))
    )
    assert any(item.variable == "MODEL_NAME" and item.severity == "error" for item in problems)
    assert model_configured(_settings()) is True
    assert model_configured(_settings(app_env="prod")) is False
    paid = _settings(
        app_env="prod",
        model_name="openai:gpt-6.1-terra",
        openai_api_key=SecretStr("sk-test-value-not-real"),
    )
    assert model_configured(paid) is True


def test_prod_requires_an_api_key() -> None:
    """A public deploy without API_KEY is a startup error."""
    problems = validate_settings_at_startup(_settings(app_env="prod", approval_secret=SecretStr("x" * 32)))
    assert any(item.variable == "API_KEY" and item.severity == "error" for item in problems)


def test_docker_listen_address_starts_in_dev_without_a_key() -> None:
    """0.0.0.0 is the in-container listen address. A public address, and prod, still need a key."""
    docker = validate_settings_at_startup(_settings(api_host="0.0.0.0", approval_secret=SecretStr("x" * 32)))
    public = validate_settings_at_startup(_settings(api_host="203.0.113.10", approval_secret=SecretStr("x" * 32)))
    prod = validate_settings_at_startup(
        _settings(app_env="prod", api_host="0.0.0.0", approval_secret=SecretStr("x" * 32))
    )
    assert not any(item.variable == "API_KEY" for item in docker)
    assert any(item.variable == "API_KEY" and item.severity == "error" for item in public)
    assert any(item.variable == "API_KEY" and item.severity == "error" for item in prod)


def test_prod_rejects_published_example_secret() -> None:
    """The CI example is rejected in prod, and the value is not in the table."""
    problems = validate_settings_at_startup(_settings(app_env="prod", approval_secret=SecretStr(CI_APPROVAL_SECRET)))
    table = format_problem_table(problems)
    assert "published example value" in table
    assert "shorter than 32" in table
    assert CI_APPROVAL_SECRET not in table


def test_all_problems_are_reported_together() -> None:
    """One broken configuration returns every error, not only the first."""
    problems = validate_settings_at_startup(
        _settings(
            model_name="openai:gpt-5-mini",
            openai_api_key=None,
            approval_secret=SecretStr("short"),
            langsmith_tracing=True,
            langsmith_api_key=None,
            hebrew_nlp_providers=["melingo", "nope"],
            hebrew_nlp_allow_commercial=False,
            gmail_mode="gmail_api",
            gmail_credentials_path="/no/such/gmail.json",
            database_url="not-a-url",
            fallback_enabled=True,
            fallback_model_names=["anthropic:claude"],
            search_provider_order=["exa", "bing"],
        )
    )
    variables = {item.variable for item in problems}
    assert {
        "OPENAI_API_KEY",
        "APPROVAL_SECRET",
        "LANGSMITH_API_KEY",
        "HEBREW_NLP_PROVIDERS",
        "GMAIL_CREDENTIALS_PATH",
        "DATABASE_URL",
        "SEARCH_PROVIDER_ORDER",
    } <= variables
    assert sum(item.severity == "error" for item in problems) >= 6


def test_melingo_without_contract_is_info_not_fatal() -> None:
    """Melingo is skipped when the commercial flag is off. Startup still proceeds."""
    settings = _settings(hebrew_nlp_providers=["melingo", "rules"], hebrew_nlp_allow_commercial=False)
    problems = validate_settings_at_startup(settings)
    assert any(item.severity == "info" and item.variable == "HEBREW_NLP_PROVIDERS" for item in problems)
    require_valid_settings(settings)


def test_require_valid_settings_raises_without_http() -> None:
    """A bad secret refuses startup through ConfigurationError, which is not an HTTP type."""
    with pytest.raises(ConfigurationError) as caught:
        require_valid_settings(_settings(approval_secret=None))
    assert isinstance(caught.value, JobPilotError)
    assert "HTTP" not in type(caught.value).__name__


def test_settings_string_hides_secrets() -> None:
    """Printing settings must not reveal the approval secret or an API key."""
    secret = "s" * 40
    key = "sk-" + ("b" * 20)
    rendered = str(_settings(approval_secret=SecretStr(secret), openai_api_key=SecretStr(key)))
    assert secret not in rendered
    assert key not in rendered


def test_prod_rejects_stand_in_data_sources() -> None:
    """A paid model in prod still refuses hash embeddings, fixtures, and the published DB password."""
    problems = validate_settings_at_startup(
        _settings(
            app_env="prod",
            api_key=SecretStr("k" * 32),
            approval_secret=SecretStr("x" * 32),
            model_name="openai:gpt-6.1-terra",
            openai_api_key=SecretStr("sk-test-value-not-real"),
            embedding_model="offline:demo",
            jobs_source="fixtures",
            gmail_mode="local_file",
        )
    )
    errors = {item.variable for item in problems if item.severity == "error"}
    assert {"EMBEDDING_MODEL", "JOBS_SOURCE", "POSTGRES_PASSWORD"} <= errors
    assert any(item.variable == "GMAIL_MODE" and item.severity == "warning" for item in problems)
    assert LOCAL_ONLY_DB_PASSWORD not in format_problem_table(problems)


def test_fallback_missing_key_is_a_warning() -> None:
    """An enabled fallback without its key warns and does not block offline mode."""
    problems = validate_settings_at_startup(
        _settings(fallback_enabled=True, fallback_model_names=["openai:gpt-5-nano"], openai_api_key=None)
    )
    assert any(item.severity == "warning" and item.variable == "OPENAI_API_KEY" for item in problems)
    assert not any(item.severity == "error" for item in problems)


def _run_check_env(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run the doctor in a subprocess so it cannot see this process's cache."""
    return subprocess.run(
        [sys.executable, "-m", "scripts.check_env"],
        cwd=_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _clean_env(**extra: str) -> dict[str, str]:
    """Minimal environment: interpreter on PATH, plus the variables under test."""
    return {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", ""), **extra}


def test_check_env_cli_fails_on_empty_secret() -> None:
    """The CLI exits non-zero and names APPROVAL_SECRET when it is blank."""
    result = _run_check_env(
        _clean_env(
            MODEL_NAME="offline:demo",
            APPROVAL_SECRET="",
            FALLBACK_ENABLED="false",
            HEBREW_NLP_PROVIDERS="rules",
            LIGHT_MODEL_NAME="",
        )
    )
    assert result.returncode == 1
    assert "APPROVAL_SECRET" in result.stdout
    assert "empty" in result.stdout


def test_check_env_cli_passes_offline_with_generated_secret() -> None:
    """Offline mode plus a long secret is a clean pass."""
    result = _run_check_env(
        _clean_env(
            MODEL_NAME="offline:demo",
            APPROVAL_SECRET=_LONG_SECRET,
            FALLBACK_ENABLED="false",
            HEBREW_NLP_PROVIDERS="rules",
            LIGHT_MODEL_NAME="",
            EMBEDDING_MODEL="offline:demo",
        )
    )
    assert result.returncode == 0, result.stdout
    assert "config ok" in result.stdout
