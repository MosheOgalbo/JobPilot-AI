"""Startup checks that collect every configuration problem, not just the first.

Error severity refuses to start. Warning and info are printed and do not.
Secret values are never included in the text.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import SecretStr, ValidationError

from app.errors import ConfigurationError
from app.settings import LOCAL_ONLY_DB_PASSWORD, Settings

# הערך שמופיע ב-CI. הוא לא סוד אמיתי, ואסור להשתמש בו כש-APP_ENV=prod.
CI_APPROVAL_SECRET = "ci-only-secret-not-for-prod"
_MIN_APPROVAL_SECRET_LEN = 32
_KNOWN_PROVIDERS = frozenset({"openai", "anthropic", "offline"})
_KEY_BY_PROVIDER = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
_NLP_PROVIDERS = frozenset({"melingo", "dictabert", "stanza", "rules"})
_SEARCH_PROVIDERS = frozenset({"exa", "tavily"})
_DB_SCHEMES = frozenset({"postgresql+psycopg", "postgresql", "postgres"})


@dataclass(frozen=True)
class ConfigProblem:
    """One startup finding. ``variable`` is the env name, never a secret value."""

    variable: str
    severity: Literal["error", "warning", "info"]
    problem: str
    how_to_fix: str


def validate_settings_at_startup(settings: Settings) -> list[ConfigProblem]:
    """Return every problem found in ``settings``."""
    # אוספים הכל ואז מציגים טבלה אחת, כדי שלא יתקנו כשל אחד ויגלו את הבא
    problems: list[ConfigProblem] = []
    problems.extend(_check_primary_model(settings))
    problems.extend(_check_named_model(settings, settings.light_model_name, "LIGHT_MODEL_NAME", required=False))
    problems.extend(_check_fallbacks(settings))
    problems.extend(_check_embedding(settings))
    problems.extend(_check_langsmith(settings))
    problems.extend(_check_approval_secret(settings))
    problems.extend(_check_api_key(settings))
    problems.extend(_check_database(settings))
    problems.extend(_check_jobs_source(settings))
    problems.extend(_check_gmail(settings))
    problems.extend(_check_hebrew_nlp(settings))
    problems.extend(_check_search_providers(settings))
    problems.extend(_check_cors(settings))
    return problems


def require_valid_settings(settings: Settings) -> None:
    """Refuse to start when any problem is an error."""
    # אזהרות ומידע לא עוצרים; רק error
    problems = validate_settings_at_startup(settings)
    if any(item.severity == "error" for item in problems):
        raise ConfigurationError(format_problem_table(problems))


def format_problem_table(problems: list[ConfigProblem]) -> str:
    """Render findings as a text table. Returns ``config ok`` when there are none."""
    if not problems:
        return "config ok"
    headers = ("variable", "severity", "problem", "how to fix")
    rows = [(item.variable, item.severity, item.problem, item.how_to_fix) for item in problems]
    widths = [max(len(headers[i]), *(len(row[i]) for row in rows)) for i in range(4)]

    def line(cols: tuple[str, ...]) -> str:
        # יישור לעמודות בלי להדפיס ערכים
        return "  ".join(col.ljust(widths[index]) for index, col in enumerate(cols))

    divider = tuple("-" * width for width in widths)
    body = [line(headers), line(divider)]
    body.extend(line(row) for row in rows)
    return "\n".join(body)


def format_validation_error(exc: ValidationError) -> str:
    """Render a Pydantic settings error without echoing the rejected input."""
    # ה-input עלול להיות סוד, ולכן מדפיסים רק את השם ואת סוג השגיאה
    lines = ["variable  problem  how to fix"]
    for err in exc.errors():
        variable = ".".join(str(part) for part in err["loc"]).upper()
        lines.append(f"{variable}  {err['type']}  {err['msg']}")
    return "\n".join(lines)


def _problem(
    variable: str,
    severity: Literal["error", "warning", "info"],
    problem: str,
    how_to_fix: str,
) -> ConfigProblem:
    """Build one finding. Callers must not put secret values in the strings."""
    return ConfigProblem(variable=variable, severity=severity, problem=problem, how_to_fix=how_to_fix)


def _secret_text(secret: SecretStr | None) -> str:
    """Return the secret text for a local comparison. Do not log the result."""
    if secret is None:
        return ""
    return secret.get_secret_value().strip()


def _provider(model_name: str) -> str:
    """Return the provider prefix of a ``provider:model`` name."""
    # offline:demo הוא השם המלא של המודל המדומה, לא ספק בשם demo
    if model_name == "offline:demo" or model_name.startswith("offline:"):
        return "offline"
    if ":" not in model_name:
        return ""
    return model_name.split(":", 1)[0]


def _has_provider_key(settings: Settings, provider: str) -> bool:
    """True when that provider does not need a key, or the key is non-empty."""
    if provider == "openai":
        return bool(_secret_text(settings.openai_api_key))
    if provider == "anthropic":
        return bool(_secret_text(settings.anthropic_api_key))
    return True


def _check_primary_model(settings: Settings) -> list[ConfigProblem]:
    """Require a key when the primary model is not the offline stand-in."""
    name = settings.model_name.strip()
    # מצב לא מקוון לא פונה לרשת ולא צריך מפתח. בפרודקשן הוא לא תשובה אמיתית
    if name == "offline:demo" or name.startswith("offline:"):
        if settings.app_env == "prod":
            return [
                _problem(
                    "MODEL_NAME",
                    "error",
                    "offline stand-in is not allowed while APP_ENV=prod",
                    "Set MODEL_NAME to a real provider model and provide its key.",
                )
            ]
        return []
    return _model_key_problems(settings, name, "MODEL_NAME", when_missing="error")


def _model_key_problems(
    settings: Settings,
    model_name: str,
    variable: str,
    *,
    when_missing: Literal["error", "warning"],
) -> list[ConfigProblem]:
    """Report an unknown prefix, or a missing key at the given severity."""
    provider = _provider(model_name)
    if provider not in _KNOWN_PROVIDERS:
        return [
            _problem(
                variable,
                "error",
                f"unknown provider prefix in '{model_name}'",
                "Use offline:demo, openai:..., or anthropic:...",
            )
        ]
    if provider in _KEY_BY_PROVIDER and not _has_provider_key(settings, provider):
        return [
            _problem(
                _KEY_BY_PROVIDER[provider],
                when_missing,
                f"{variable} uses {provider} but the provider key is empty",
                "Set the key, or use MODEL_NAME=offline:demo and clear paid fallbacks.",
            )
        ]
    return []


def _check_named_model(
    settings: Settings,
    model_name: str,
    variable: str,
    *,
    required: bool,
) -> list[ConfigProblem]:
    """Check an optional model name. Empty means 'use the primary'."""
    name = model_name.strip()
    if not name:
        return []
    # מודל קל בלי מפתח הוא אזהרה: ריצה לא-מקוונת של המודל הראשי עדיין מותרת
    severity: Literal["error", "warning"] = "error" if required else "warning"
    return _model_key_problems(settings, name, variable, when_missing=severity)


def _check_fallbacks(settings: Settings) -> list[ConfigProblem]:
    """Warn when a fallback is enabled but its provider key is missing."""
    if not settings.fallback_enabled:
        return []
    problems: list[ConfigProblem] = []
    for name in settings.fallback_model_names:
        provider = _provider(name)
        if provider not in _KNOWN_PROVIDERS:
            problems.append(
                _problem(
                    "FALLBACK_MODEL_NAMES",
                    "error",
                    f"unknown provider prefix in '{name}'",
                    "Use openai:, anthropic:, or offline:demo.",
                )
            )
            continue
        if provider in _KEY_BY_PROVIDER and not _has_provider_key(settings, provider):
            problems.append(
                _problem(
                    _KEY_BY_PROVIDER[provider],
                    "warning",
                    f"fallback '{name}' has no provider key",
                    "Set the key or remove that name from FALLBACK_MODEL_NAMES.",
                )
            )
    return problems


def _check_embedding(settings: Settings) -> list[ConfigProblem]:
    """Require an embedding key only when the primary model is a paid one."""
    name = settings.embedding_model.strip()
    # בפרודקשן הטמעת hash אינה מודל. היא לא מחליפה embeddings אמיתיים
    if settings.app_env == "prod" and (name == "offline:demo" or name.startswith("offline:")):
        return [
            _problem(
                "EMBEDDING_MODEL",
                "error",
                "offline stand-in is not allowed while APP_ENV=prod",
                "Set EMBEDDING_MODEL to a real provider model and provide its key.",
            )
        ]
    # במצב offline:demo ההטמעות המקומיות לא קוראות לספק
    if settings.model_name.strip() == "offline:demo":
        return []
    return _model_key_problems(settings, settings.embedding_model, "EMBEDDING_MODEL", when_missing="error")


def _check_langsmith(settings: Settings) -> list[ConfigProblem]:
    """Tracing that is turned on without a key cannot start."""
    if settings.langsmith_tracing and not _secret_text(settings.langsmith_api_key):
        return [
            _problem(
                "LANGSMITH_API_KEY",
                "error",
                "LANGSMITH_TRACING is true but the key is empty",
                "Set the key, or set LANGSMITH_TRACING=false.",
            )
        ]
    return []


def published_approval_secrets(example_path: Path | None = None) -> frozenset[str]:
    """Example secrets that are forbidden when ``APP_ENV=prod``.

    The returned strings are for equality checks only. Do not log them.
    """
    # מתחילים בערך המפורסם ב-CI, ומוסיפים ערך לא-ריק מ-.env.example אם יש
    found = {CI_APPROVAL_SECRET}
    path = example_path or Path(__file__).resolve().parents[1] / ".env.example"
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("APPROVAL_SECRET="):
            value = line.split("=", 1)[1].strip()
            if value:
                found.add(value)
    return frozenset(found)


def _check_approval_secret(settings: Settings) -> list[ConfigProblem]:
    """Require a long unique approval secret. Prod rejects published examples."""
    raw = _secret_text(settings.approval_secret)
    problems: list[ConfigProblem] = []
    if not raw:
        problems.append(
            _problem(
                "APPROVAL_SECRET",
                "error",
                "empty",
                "Generate one with secrets.token_urlsafe(32) and set APPROVAL_SECRET to it.",
            )
        )
    elif len(raw) < _MIN_APPROVAL_SECRET_LEN:
        problems.append(
            _problem(
                "APPROVAL_SECRET",
                "error",
                f"shorter than {_MIN_APPROVAL_SECRET_LEN} characters",
                "Generate a new value with secrets.token_urlsafe(32).",
            )
        )
    if settings.app_env == "prod" and raw in published_approval_secrets():
        problems.append(
            _problem(
                "APPROVAL_SECRET",
                "error",
                "equals a published example value while APP_ENV=prod",
                "Generate a unique secret. Do not reuse the example or the CI value.",
            )
        )
    return problems


def _check_api_key(settings: Settings) -> list[ConfigProblem]:
    """Prod refuses to start without a shared API key. Dev may listen on 0.0.0.0 for Docker."""
    host = settings.api_host.strip().lower()
    # 0.0.0.0 הוא האזנה בתוך הקונטיינר. הפורט ב-compose מפורסם רק אל 127.0.0.1
    local = host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
    if settings.app_env != "prod" and local:
        return []
    if _secret_text(settings.api_key):
        return []
    where = "APP_ENV=prod" if settings.app_env == "prod" else f"API_HOST is {settings.api_host}"
    return [
        _problem(
            "API_KEY",
            "error",
            f"empty while {where}",
            "Set API_KEY and send it as the x-jobpilot-key header.",
        )
    ]


def _check_database(settings: Settings) -> list[ConfigProblem]:
    """Reject an empty or unparseable database URL. Do not echo the URL."""
    url = settings.database_url.strip()
    if not url:
        return [
            _problem(
                "DATABASE_URL",
                "error",
                "empty",
                "Set postgresql+psycopg://user:password@127.0.0.1:15432/jobpilot",
            )
        ]
    parsed = urlparse(url)
    if parsed.scheme not in _DB_SCHEMES or not parsed.hostname or not parsed.path.strip("/"):
        return [
            _problem(
                "DATABASE_URL",
                "error",
                "unparseable",
                "Use postgresql+psycopg://user:password@host:port/dbname",
            )
        ]
    problems: list[ConfigProblem] = []
    if settings.app_env == "prod" and _uses_local_db_password(settings, url):
        problems.append(
            _problem(
                "POSTGRES_PASSWORD",
                "error",
                "equals the published local password while APP_ENV=prod",
                "Set a unique POSTGRES_PASSWORD and the same value inside DATABASE_URL.",
            )
        )
    return problems


def _uses_local_db_password(settings: Settings, url: str) -> bool:
    """True when prod is still on the password shipped in the example files."""
    # ההשוואה מקומית. הערך לא נכנס לטקסט השגיאה
    if _secret_text(settings.postgres_password) == LOCAL_ONLY_DB_PASSWORD:
        return True
    return LOCAL_ONLY_DB_PASSWORD in url


def _check_jobs_source(settings: Settings) -> list[ConfigProblem]:
    """Prod does not serve the bundled fixtures as if they were a live board."""
    if settings.app_env == "prod" and settings.jobs_source == "fixtures":
        return [
            _problem(
                "JOBS_SOURCE",
                "error",
                "fixtures are not allowed while APP_ENV=prod",
                "Set JOBS_SOURCE=greenhouse.",
            )
        ]
    return []


def _check_gmail(settings: Settings) -> list[ConfigProblem]:
    """A live Gmail mode needs the OAuth client file on disk."""
    # קובץ מקומי הוא המצב הבטוח (טיוטה, בלי שליחה). בפרודקשן זה עדיין לא Gmail
    if settings.gmail_mode != "gmail_api":
        if settings.app_env == "prod":
            return [
                _problem(
                    "GMAIL_MODE",
                    "warning",
                    "local_file stores a draft on disk and does not create a Gmail draft",
                    "Set GMAIL_MODE=gmail_api and provide GMAIL_CREDENTIALS_PATH to use Gmail.",
                )
            ]
        return []
    if Path(settings.gmail_credentials_path).is_file():
        return []
    return [
        _problem(
            "GMAIL_CREDENTIALS_PATH",
            "error",
            "GMAIL_MODE=gmail_api but the credentials file is missing",
            "Add the OAuth client file, or set GMAIL_MODE=local_file.",
        )
    ]


def _check_hebrew_nlp(settings: Settings) -> list[ConfigProblem]:
    """Reject unknown NLP names. Melingo without a contract is skipped, not fatal."""
    problems: list[ConfigProblem] = []
    for name in settings.hebrew_nlp_providers:
        if name not in _NLP_PROVIDERS:
            problems.append(
                _problem(
                    "HEBREW_NLP_PROVIDERS",
                    "error",
                    f"unknown provider '{name}'",
                    "Use melingo, dictabert, stanza, or rules.",
                )
            )
    if "melingo" in settings.hebrew_nlp_providers and not settings.hebrew_nlp_allow_commercial:
        problems.append(
            _problem(
                "HEBREW_NLP_PROVIDERS",
                "info",
                "melingo will be skipped because HEBREW_NLP_ALLOW_COMMERCIAL is false",
                "Turn the flag on only with a contract, or remove melingo from the list.",
            )
        )
    return problems


def _check_search_providers(settings: Settings) -> list[ConfigProblem]:
    """Search order is Exa then Tavily. Any other name is an error."""
    problems: list[ConfigProblem] = []
    for name in settings.search_provider_order:
        if name not in _SEARCH_PROVIDERS:
            problems.append(
                _problem(
                    "SEARCH_PROVIDER_ORDER",
                    "error",
                    f"unknown provider '{name}'",
                    "Use exa and tavily. Exa is primary; Tavily is the backup.",
                )
            )
    return problems


def _check_cors(settings: Settings) -> list[ConfigProblem]:
    """A wildcard origin is rejected. The list is not an open proxy."""
    if "*" in settings.cors_origins:
        return [
            _problem(
                "CORS_ORIGINS",
                "error",
                "wildcard origin is not allowed",
                "List explicit origins such as http://127.0.0.1:8000.",
            )
        ]
    return []
