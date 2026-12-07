"""The only module that knows model providers.

Every other module asks :func:`create_model` or :func:`create_model_by_name`.
``init_chat_model`` is imported inside those functions so a node file cannot
pick a provider by accident. SDK retries stay at 0; :mod:`app.llm.provider`
owns the visible retries.
"""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel

from app.errors import ConfigurationError
from app.llm.offline_model import OfflineDemoModel
from app.settings import Settings

# ספקים שהמפעל יודע לבקש עבורם מפתח. ספק אחר נעצר לפני רשת.
_KEYED_PROVIDERS = {"openai", "anthropic"}


def create_model(settings: Settings, role: Literal["main", "light"] = "main") -> BaseChatModel:
    """Build the main model, or the light one when that role has its own name."""
    # תפקיד קל בלי שם נופל למודל הראשי
    if role == "light" and settings.light_model_name.strip():
        name = settings.light_model_name.strip()
    else:
        name = settings.model_name.strip()
    return create_model_by_name(settings, name)


def create_model_by_name(settings: Settings, name: str) -> BaseChatModel:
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
    # reasoning_effort קיים אצל gpt-5. אצל ספק אחר הארגומנט מפיל את הקריאה.
    if _accepts_reasoning(cleaned) and settings.reasoning_effort is not None:
        kwargs["reasoning_effort"] = settings.reasoning_effort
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


def _accepts_reasoning(name: str) -> bool:
    """True only for OpenAI gpt-5 names, which accept ``reasoning_effort``."""
    provider, _, model = name.partition(":")
    return provider == "openai" and model.startswith("gpt-5")
