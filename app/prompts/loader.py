"""Load a versioned prompt and append the safety line and the language line.

``v1`` files are never rewritten when a later version is added.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, get_args

from app.errors import ConfigurationError
from app.guardrails.untrusted import UNTRUSTED_DATA_RULE
from app.i18n.language import language_directive

PromptName = Literal[
    "supervisor",
    "fit_analyst",
    "writer",
    "critic",
    "skill_planner",
    "link_finder",
    "networking",
    "chat",
    "review",
    "rework",
]
PromptLang = Literal["he", "en"]

_NAMES = frozenset(get_args(PromptName))
_ROOT = Path(__file__).resolve().parent


def load_prompt(name: str, lang: str, *, version: str = "v1") -> str:
    """Read ``prompts/<version>/<name>.<lang>.md`` and close it with the standard lines."""
    # שם או שפה לא מוכרים הם תצורה שבורה, לא קובץ שקט
    if name not in _NAMES:
        raise ConfigurationError(f"Unknown prompt '{name}'.")
    if lang not in ("he", "en"):
        raise ConfigurationError(f"Unknown prompt language '{lang}'.")
    path = _ROOT / version / f"{name}.{lang}.md"
    if not path.is_file():
        raise ConfigurationError(f"Prompt file is missing for {name}.{lang}.")
    body = path.read_text(encoding="utf-8").rstrip()
    chosen: PromptLang = "he" if lang == "he" else "en"
    # שורת השפה היא תמיד השורה האחרונה
    return f"{body}\n\n{UNTRUSTED_DATA_RULE}\n{language_directive(chosen)}\n"


def prompt_names() -> tuple[str, ...]:
    """The prompt files this version is expected to have, in a stable order."""
    return tuple(sorted(_NAMES))
