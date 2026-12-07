"""Hebrew and English messages, detection, and the prompt language line."""

from app.i18n.catalog import approval_label, error_text, messages, missing_keys, t
from app.i18n.language import detect_language, html_dir, language_directive, resolve_language

__all__ = [
    "approval_label",
    "detect_language",
    "error_text",
    "html_dir",
    "language_directive",
    "messages",
    "missing_keys",
    "resolve_language",
    "t",
]
