"""The only module that knows model providers.

Every other module asks :func:`create_model` or :func:`create_model_by_name`.
``init_chat_model`` is imported inside those functions so a node file cannot
pick a provider by accident. SDK retries stay at 0; :mod:`app.llm.provider`
owns the visible retries.
"""

from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel

from app.errors import ConfigurationError
from app.llm.offline_model import OfflineDemoModel
from app.settings import Settings

# ספקים שהמפעל יודע לבקש עבורם מפתח. ספק אחר נעצר לפני רשת.
_KEYED_PROVIDERS = {"openai", "anthropic"}
# ערך פנימי: בלי העברה מפורשת נשארת ההגדרה הגלובלית
_USE_SETTINGS = object()


class AgentModelSpec(TypedDict):
    """One agent's model. Temperature is sent only when reasoning is off."""

    model: str
    reasoning_effort: Literal["none", "low", "medium", "high"]
    temperature: NotRequired[float]


# הטבלה היא מקור האמת לשיחה חיה. offline:demo במודל הראשי מחליף את כולה.
# luna בלי reasoning: סיווג, דירוג הרשימה, וביקורת ראשונה. terra רק לטיוטה ולביקורת שנכשלה.
AGENT_MODELS: dict[str, AgentModelSpec] = {
    "supervisor": {"model": "gpt-6-luna", "reasoning_effort": "none", "temperature": 0},
    "chat": {"model": "gpt-6-luna", "reasoning_effort": "none", "temperature": 0.3},
    "fit_analyst": {"model": "gpt-6-luna", "reasoning_effort": "none", "temperature": 0},
    "skills_planner": {"model": "gpt-6-luna", "reasoning_effort": "none"},
    "critic": {"model": "gpt-6-luna", "reasoning_effort": "none", "temperature": 0},
    "writer": {"model": "gpt-6.1-terra", "reasoning_effort": "low"},
    "outreach_writer": {"model": "gpt-6.1-terra", "reasoning_effort": "low"},
    "critic_deep": {"model": "gpt-6.1-terra", "reasoning_effort": "low"},
    "review": {"model": "gpt-6-luna", "reasoning_effort": "none", "temperature": 0},
    "rework": {"model": "gpt-6-luna", "reasoning_effort": "none", "temperature": 0.2},
}


def create_model(settings: Settings, role: Literal["main", "light"] = "main") -> BaseChatModel:
    """Build the main model, or the light one when that role has its own name."""
    # תפקיד קל בלי שם נופל למודל הראשי
    if role == "light" and settings.light_model_name.strip():
        name = settings.light_model_name.strip()
    else:
        name = settings.model_name.strip()
    return create_model_by_name(settings, name)


def create_agent_models(settings: Settings) -> dict[str, BaseChatModel]:
    """Build one model per agent. ``offline:demo`` replaces every row in the table."""
    # בדיקות ודמו לא פותחים לקוח, גם כשהטבלה מצביעה על מודל אמיתי
    offline = _is_offline(settings.model_name)
    built: dict[str, BaseChatModel] = {}
    for agent, spec in AGENT_MODELS.items():
        if offline:
            built[agent] = create_model_by_name(settings, "offline:demo")
            continue
        built[agent] = create_model_by_name(
            settings,
            f"openai:{spec['model']}",
            reasoning_effort=spec["reasoning_effort"],
            temperature=spec.get("temperature"),
        )
    return built


def is_light_agent(agent: str) -> bool:
    """True for the luna rows and for the legacy ``light`` role used by tests."""
    spec = AGENT_MODELS.get(agent)
    if spec is None:
        return agent == "light"
    return spec["model"] == "gpt-6-luna"


def create_model_by_name(
    settings: Settings,
    name: str,
    *,
    reasoning_effort: Any = _USE_SETTINGS,
    temperature: float | None = None,
) -> BaseChatModel:
    """Build one named model. ``offline:`` never touches the network."""
    # שם ריק הוא תצורה שבורה, לא בקשה לספק
    cleaned = name.strip()
    if not cleaned:
        raise ConfigurationError("Model name is empty.")
    # כל שם offline הוא אותו מחליף דטרמיניסטי, מסומן לא-AI
    if cleaned == "offline:demo" or cleaned.startswith("offline:"):
        model = OfflineDemoModel()
        model.name = cleaned if cleaned == "offline:demo" else "offline:demo"
        return model
    provider = _provider_of(cleaned)
    # ספק לא מוכר נעצר כאן, לפני init_chat_model
    if provider not in _KEYED_PROVIDERS:
        raise ConfigurationError(f"Unknown model provider '{provider}'.")
    # המפתח נשלף כאן ורק כאן. חסר מפתח = שגיאת תצורה, בלי קריאת רשת
    api_key = resolve_api_key(settings, cleaned)
    kwargs: dict[str, Any] = {
        "timeout": settings.model_timeout_seconds,
        "max_retries": 0,
        "api_key": api_key,
    }
    # reasoning_effort קיים אצל gpt-5 ו-gpt-6. אצל ספק אחר הארגומנט מפיל את הקריאה
    effort = settings.reasoning_effort if reasoning_effort is _USE_SETTINGS else reasoning_effort
    if _accepts_reasoning(cleaned) and effort:
        kwargs["reasoning_effort"] = effort
    # gpt-6 דוחה טמפרטורה כשהמאמץ אינו none. השדה בטבלה נשאר, אבל לא נשלח
    if temperature is not None and effort in (None, "none"):
        kwargs["temperature"] = temperature
    # הייבוא נשאר בתוך הפונקציה כדי שאף מודול אחר לא ייבא ספק דרך הקובץ הזה בטעות
    from langchain.chat_models import init_chat_model

    return init_chat_model(cleaned, **kwargs)


def resolve_api_key(settings: Settings, model_name: str) -> str:
    """Return the provider key. The value is not logged by this function."""
    provider = _provider_of(model_name)
    if provider == "openai":
        secret = settings.openai_api_key
        variable = "OPENAI_API_KEY"
    elif provider == "anthropic":
        secret = settings.anthropic_api_key
        variable = "ANTHROPIC_API_KEY"
    else:
        raise ConfigurationError(f"Unknown model provider '{provider}'.")
    # SecretStr ריק כבר הפך ל-None בשכבת ההגדרות
    if secret is None or not secret.get_secret_value().strip():
        raise ConfigurationError(f"{variable} is missing.")
    return secret.get_secret_value()


def _provider_of(name: str) -> str:
    """Split ``provider:model``. A bare name is a configuration error."""
    provider, separator, model = name.partition(":")
    # חייב להיות ספק וגם שם מודל, לא רק נקודתיים
    if separator != ":" or not provider.strip() or not model.strip():
        raise ConfigurationError("Model name must look like provider:model.")
    return provider.strip()


def _is_offline(name: str) -> bool:
    """True when the configured primary model must not open a provider client."""
    cleaned = name.strip()
    return cleaned == "offline:demo" or cleaned.startswith("offline:")


def _accepts_reasoning(name: str) -> bool:
    """True for OpenAI gpt-5 and gpt-6 names, which accept ``reasoning_effort``."""
    provider, _, model = name.partition(":")
    return provider == "openai" and (model.startswith("gpt-5") or model.startswith("gpt-6"))
