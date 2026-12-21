"""Typed configuration from the environment and an optional project ``.env``.

Every variable in ``.env.example`` is a field here, and every field is one of
those variables. An exported variable overrides the file. Secrets use
``SecretStr`` so they stay hidden in ``str(settings)`` and in logs.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# הסיסמה שב-compose וב-.env.example. בפרודקשן היא נדחית
LOCAL_ONLY_DB_PASSWORD = "change-me-local-only"


def find_env_file() -> Path:
    """Return the project ``.env`` path, whether or not the file exists yet."""
    # הקובץ הזה יושב ב-app/, וה-.env יושב בשורש הפרויקט
    return Path(__file__).resolve().parents[1] / ".env"


def _split_list(value: object) -> list[str]:
    """Parse a comma-separated string or a JSON list into stripped items."""
    # רשימה שהגיעה מבדיקה או מ-JSON שכבר פוענח
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    # אין ערך: רשימה ריקה, לא שגיאה
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    # pydantic-settings יודע גם JSON; הקובץ לדוגמה משתמש בפסיקים
    if text.startswith("["):
        parsed = json.loads(text)
        if not isinstance(parsed, list):
            raise ValueError("expected a JSON list")
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [part.strip() for part in text.split(",") if part.strip()]


def _blank_secret(value: object) -> SecretStr | None:
    """Treat a blank secret as missing."""
    # SecretStr שכבר נבנה: בודקים את התוכן, לא את המעטפת
    if isinstance(value, SecretStr):
        raw = value.get_secret_value()
    elif value is None:
        return None
    else:
        raw = str(value)
    if raw.strip() == "":
        return None
    if isinstance(value, SecretStr):
        return value
    return SecretStr(raw)


def _empty_text_to_none(value: object) -> object:
    """Map a blank string to None for optional enums."""
    # מחרוזת ריקה משמעה "ברירת המחדל של המודל"
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


# רשימה משורת env: לא מפענחים אוטומטית כ-JSON לפני הולידטור שלנו
CsvList = Annotated[list[str], NoDecode, BeforeValidator(_split_list)]
OptionalSecret = Annotated[SecretStr | None, BeforeValidator(_blank_secret)]
OptionalEffort = Annotated[Literal["low", "medium", "high"] | None, BeforeValidator(_empty_text_to_none)]


class Settings(BaseSettings):
    """Process configuration. Build it through :func:`get_settings` in the app."""

    model_config = SettingsConfigDict(
        env_file=find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ברירות המחדל בקוד בטוחות לריצה בלי מפתח. מי שמעתיק את .env.example מקבל מודל OpenAI.
    app_name: str = "JobPilot"
    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["console", "json"] = "console"
    default_language: Literal["he", "en"] = "he"
    prompt_version: str = "v1"

    openai_api_key: OptionalSecret = None
    anthropic_api_key: OptionalSecret = None

    model_name: str = "offline:demo"
    light_model_name: str = ""
    fallback_model_names: CsvList = Field(default_factory=list)
    fallback_enabled: bool = True
    embedding_model: str = "offline:demo"
    reasoning_effort: OptionalEffort = "low"

    model_timeout_seconds: float = Field(default=60.0, gt=0, allow_inf_nan=False)
    model_max_retries: int = Field(default=2, ge=0)
    model_retry_initial_delay_seconds: float = Field(default=0.5, ge=0, allow_inf_nan=False)
    model_retry_backoff_factor: float = Field(default=2.0, gt=0, allow_inf_nan=False)
    max_model_calls: int = Field(default=12, gt=0)
    # נשמרות לכותב ולמבקר, כולל שני תיקונים. דירוג המשרות לא אוכל אותן
    draft_call_reserve: int = Field(default=6, ge=0)
    request_deadline_seconds: float = Field(default=120.0, gt=0, allow_inf_nan=False)
    max_cost_per_run_usd: float = Field(default=0.10, ge=0, allow_inf_nan=False)

    tool_timeout_seconds: float = Field(default=10.0, gt=0, allow_inf_nan=False)
    tool_max_retries: int = Field(default=2, ge=0)
    tool_retry_delay_seconds: float = Field(default=0.5, ge=0, allow_inf_nan=False)

    intent_confidence_threshold: float = Field(default=0.7, ge=0, le=1, allow_inf_nan=False)
    max_rewrites: int = Field(default=2, ge=0)
    # בודק הסגירה רץ על התשובה המוכנה. כיבוי משאיר את החיבור כמו שהוא
    answer_review_enabled: bool = True
    # שיחת chat בלי מסלול ובלי כלים לא עוברת בודק, אלא אם הדגל הזה דלוק
    answer_review_plain_chat: bool = False
    # כמה פעמים מותר להחזיר תשובה חלשה. 1 הוא תיקון אחד, ואז עוצרים
    max_answer_reviews: int = Field(default=1, ge=0)

    langsmith_tracing: bool = False
    langsmith_api_key: OptionalSecret = None
    langsmith_project: str = "jobpilot-dev"
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_dataset_prefix: str = "jobpilot"

    postgres_db: str = "jobpilot"
    postgres_user: str = "jobpilot"
    postgres_password: SecretStr = SecretStr(LOCAL_ONLY_DB_PASSWORD)
    postgres_host_port: int = Field(default=15432, gt=0, le=65535)
    database_url: str = "postgresql+psycopg://jobpilot:" + LOCAL_ONLY_DB_PASSWORD + "@127.0.0.1:15432/jobpilot"
    checkpoint_db_path: str = "./data/runtime/checkpoints.sqlite"

    chroma_persist_dir: str = "./data/runtime/chroma"
    chroma_collection: str = "evidence_bank"
    rag_k: int = Field(default=4, gt=0)
    rag_similarity_threshold: float = Field(default=0.35, ge=0, le=1, allow_inf_nan=False)
    rag_chunk_tokens: int = Field(default=500, gt=0)
    rag_chunk_overlap: int = Field(default=50, ge=0)
    profile_dir: str = "./data/profile"
    profile_id: str = Field(default="local-user", min_length=1, max_length=80)

    mcp_transport: Literal["stdio"] = "stdio"
    mcp_server_command: str = "{python}"
    mcp_server_args: str = "-m app.mcp.server"
    approval_secret: OptionalSecret = None
    approval_ttl_seconds: int = Field(default=300, gt=0)

    jobs_source: Literal["greenhouse", "fixtures"] = "fixtures"
    greenhouse_board_tokens: CsvList = Field(default_factory=lambda: ["jfrog", "riskified", "taboola", "similarweb"])
    search_provider_order: CsvList = Field(default_factory=lambda: ["exa", "tavily"])
    exa_api_key: OptionalSecret = None
    tavily_api_key: OptionalSecret = None
    link_check_timeout_seconds: float = Field(default=5.0, gt=0, allow_inf_nan=False)

    gmail_mode: Literal["local_file", "gmail_api"] = "local_file"
    drafts_dir: str = "./data/runtime/drafts"
    gmail_credentials_path: str = "./secrets/gmail_credentials.json"
    gmail_token_path: str = "./secrets/gmail_token.json"

    hebrew_nlp_providers: CsvList = Field(default_factory=lambda: ["rules"])
    melingo_api_url: str = ""
    melingo_api_key: OptionalSecret = None
    hebrew_nlp_allow_commercial: bool = False
    hebrew_nlp_timeout_seconds: float = Field(default=8.0, gt=0, allow_inf_nan=False)
    dictabert_model: str = "dicta-il/dictabert-tiny-joint"

    api_key: OptionalSecret = None
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, gt=0, le=65535)
    cors_origins: CsvList = Field(
        default_factory=lambda: [
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://127.0.0.1:3000",
            "http://localhost:3000",
        ]
    )
    rate_limit_per_minute: int = Field(default=20, gt=0)

    record_runs: bool = True
    runs_dir: str = "./data/runtime/runs"

    # כבוי כברירת מחדל כדי שבדיקות והדגמה לא יריצו סריקה מאחורי הגב
    routines_enabled: bool = False
    routines_stale_days: int = Field(default=7, gt=0)

    @model_validator(mode="after")
    def _chunk_overlap_fits(self) -> Self:
        """Reject an overlap that is as large as the chunk itself."""
        # חפיפה בגודל החתיכה (או יותר) מוחקת את הגבול בין חתיכות
        if self.rag_chunk_overlap >= self.rag_chunk_tokens:
            raise ValueError("RAG_CHUNK_OVERLAP must be smaller than RAG_CHUNK_TOKENS")
        return self


@lru_cache
def get_settings() -> Settings:
    """Read configuration once per process. Tests call ``cache_clear()``."""
    # קריאה אחת לתהליך; אחרי שינוי .env צריך להפעיל מחדש
    return Settings()
