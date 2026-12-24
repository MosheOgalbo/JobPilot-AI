"""Hebrew and English catalogs stay in lockstep, and detection follows the 30% rule."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.i18n import (
    approval_label,
    detect_language,
    error_text,
    html_dir,
    language_directive,
    missing_keys,
    resolve_language,
    t,
)

_ROOT = Path(__file__).resolve().parents[2]
_KEY_CALL = re.compile(r"""\bt\(\s*["']([^"']+)["']""")


def test_catalogs_have_the_same_keys() -> None:
    """A key in one language and not the other fails the build."""
    gaps = missing_keys()
    assert gaps == {"missing_in_he": set(), "missing_in_en": set()}


def test_translation_fills_parameters() -> None:
    """The same key renders in both languages with the company name kept."""
    assert "JFrog" in t("draft.created", "he", company="JFrog")
    assert "JFrog" in t("draft.created", "en", company="JFrog")
    assert "לא נשלחה" in t("draft.created", "he", company="JFrog")
    assert "not sent" in t("draft.created", "en", company="JFrog")


def test_approval_copy_says_a_draft_is_saved() -> None:
    """The screen says approval stores a draft. It does not imply that mail then goes out."""
    # הניסוח הישן נשמע כאילו אחרי אישור המייל נשלח
    he_subtitle = t("ui.subtitle", "he")
    en_subtitle = t("ui.subtitle", "en")
    he_capabilities = t("chat.capabilities", "he")
    en_capabilities = t("chat.capabilities", "en")
    assert "האישור שומר טיוטה" in he_subtitle
    assert "Approval saves a draft" in en_subtitle
    assert "jobs@northwind.example" in t("draft.created_to", "en", company="Northwind", email="jobs@northwind.example")
    assert "לא נשלחה" in t("draft.created_to", "he", company="Northwind", email="jobs@northwind.example")
    assert "בלי אישור" not in he_subtitle
    assert "without approval" not in en_subtitle
    assert "שומר טיוטות בלבד" in he_capabilities
    assert "only save drafts" in en_capabilities
    assert "בלי אישור" not in he_capabilities
    assert "without your approval" not in en_capabilities


def test_missing_key_raises() -> None:
    """A typo in a key is an error, not a blank label."""
    with pytest.raises(KeyError):
        t("missing.key", "he")


def test_code_only_calls_known_keys() -> None:
    """Every literal t() call points at a key that exists in both catalogs."""
    from app.i18n.catalog import messages

    known = set(messages("en"))
    missing: list[str] = []
    for path in (_ROOT / "app").rglob("*.py"):
        for key in _KEY_CALL.findall(path.read_text(encoding="utf-8")):
            if key not in known:
                missing.append(f"{path.name}:{key}")
    assert missing == []


def test_error_and_approval_text_follow_the_language() -> None:
    """Stable codes and tool names map to a Hebrew or English sentence."""
    assert "לא תישלח" in approval_label("gmail_create_draft", "he")
    assert "not be sent" in approval_label("gmail_create_draft", "en")
    assert "לא קיים" in approval_label("send_mail", "he")
    assert error_text("thread_not_found", "he")
    assert error_text("thread_not_found", "en")


def test_explicit_language_beats_the_text() -> None:
    """lang=en stays English even when the message is Hebrew."""
    assert resolve_language("en", "חפש משרות") == "en"
    assert resolve_language("he-IL,en;q=0.8", "Find jobs") == "he"


def test_detection_thresholds() -> None:
    """Mostly Hebrew is he, no Hebrew is en, a short Hebrew tail is mixed."""
    assert detect_language("חפש משרות Backend בתל אביב") == "he"
    assert detect_language("Find backend jobs") == "en"
    assert detect_language("123 ???") == "en"
    assert detect_language("Python developer, ניסיון") == "mixed"
    assert resolve_language(None, "Python developer, ניסיון", "he") == "he"
    assert resolve_language(None, "Find backend jobs", "he") == "en"


def test_direction_and_prompt_line() -> None:
    """Hebrew pages are rtl, and the prompt line names the language in English."""
    assert html_dir("he") == "rtl"
    assert html_dir("en") == "ltr"
    assert language_directive("he") == "Respond in Hebrew. Keep technical terms and identifiers in English."
