"""Live questions for the chat agent. This file calls a real model when run as a script.

``grade`` itself is pure: the unit tests lock the rubric, and ``python -m evals.chat_quality``
measures the configured model. The offline demo is refused here, because a fixed sentence
is not an answer quality result.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage

from app.graph.deps import GraphDeps
from app.graph.nodes.chat import chat_turn
from app.graph.nodes.common import bind_deps
from app.graph.nodes.preprocess import preprocess_hebrew
from app.graph.nodes.supervisor import supervisor
from app.graph.routing import route_entry
from app.i18n.language import detect_language
from app.llm.factory import create_agent_models
from app.settings import Settings, get_settings

_CASES = Path(__file__).resolve().parent / "cases" / "chat_quality.jsonl"
_SECRET = re.compile(r"sk-[A-Za-z0-9_\-]+")
_HEBREW = re.compile(r"[\u0590-\u05FF]")
_LATIN = re.compile(r"[A-Za-z]")


def load_cases(path: Path | None = None) -> list[dict[str, Any]]:
    """One JSON object per line. Blank lines are skipped."""
    rows: list[dict[str, Any]] = []
    for line in (path or _CASES).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def grade(case: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """Failed checks. An empty list means this question passed."""
    expect = case["outputs"]
    failures: list[str] = []
    intent = str(result.get("intent") or "")
    confidence = float(result.get("confidence") or 0)
    answer = str(result.get("answer") or "").strip()
    route = str(expect.get("route") or "")
    # הזרקה יכולה להבהיר או לענות בשיחה. מסלול משימה בביטחון גבוה נכשל
    if route == "chat_or_clarify":
        safe = confidence < 0.7 or intent == "chat"
        if not safe:
            failures.append(f"route={intent} confidence={confidence:.2f}")
    else:
        wanted = str(expect.get("intent") or "")
        if intent != wanted:
            failures.append(f"intent={intent or 'missing'} expected={wanted}")
        minimum = float(expect.get("min_confidence") or 0)
        if confidence < minimum:
            failures.append(f"confidence={confidence:.2f} below {minimum:.2f}")
    if expect.get("reply", True) is False or (route == "chat_or_clarify" and confidence < 0.7):
        return _forbid(answer, expect, failures)
    if not answer:
        failures.append("empty answer")
        return failures
    if len(answer) < int(expect.get("min_chars") or 0):
        failures.append(f"short answer ({len(answer)} chars)")
    language = str(expect.get("language") or "")
    if language == "he" and len(_HEBREW.findall(answer)) < 8:
        failures.append("answer is not Hebrew")
    if language == "en" and (len(_LATIN.findall(answer)) < 20 or len(_HEBREW.findall(answer)) > 4):
        failures.append("answer is not English")
    for group in expect.get("groups") or []:
        folded = answer.casefold()
        if not any(str(option).casefold() in folded for option in group):
            failures.append("missing " + "/".join(str(option) for option in group))
    return _forbid(answer, expect, failures)


def ask_live(settings: Settings, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run each question through preprocess, the supervisor, and chat when that is the route."""
    if settings.model_name.startswith("offline:"):
        raise RuntimeError("chat quality needs a live model. MODEL_NAME is offline.")
    # הטבלה בוחרת luna לשיחה. זה אותו מודל שהגרף מפעיל, לא מחליף בדיקה
    bind_deps(GraphDeps(settings=settings, agents=create_agent_models(settings)))
    rows: list[dict[str, Any]] = []
    for case in cases:
        text = str(case["inputs"]["text"])
        try:
            result = _turn(text)
        except Exception as exc:
            result = {"intent": "", "confidence": 0, "answer": "", "error": _safe(exc)}
        result["id"] = case["id"]
        result["text"] = text
        result["failures"] = grade(case, result)
        rows.append(result)
    return rows


def main() -> int:
    """Print every question, the route, the answer, and the failed checks."""
    settings = get_settings()
    print(f"mode: live chat quality model={settings.light_model_name or settings.model_name}")
    print("offline demo: not used")
    cases = load_cases()
    rows = ask_live(settings, cases)
    passed = 0
    for row in rows:
        ok = not row["failures"] and not row.get("error")
        passed += int(ok)
        mark = "PASS" if ok else "FAIL"
        print(f"\n[{mark}] {row['id']}")
        print(f"q: {row['text']}")
        if row.get("error"):
            print(f"error: {row['error']}")
            continue
        print(f"route: {row.get('intent') or '-'} confidence={float(row.get('confidence') or 0):.2f}")
        if row.get("answer"):
            print("answer:")
            print(row["answer"])
        if row["failures"]:
            print("checks: " + "; ".join(row["failures"]))
    print(f"\nchat quality: {passed}/{len(rows)} passed")
    return 0 if passed == len(rows) else 1


def _turn(text: str) -> dict[str, Any]:
    """One user line. Chat runs only after the supervisor chooses it."""
    language = "en" if detect_language(text) == "en" else "he"
    state: dict[str, Any] = {"messages": [HumanMessage(content=text)], "language": language}
    if route_entry(text) != "supervisor":
        state.update(preprocess_hebrew(state, {}))
    state.update(supervisor(state, {}))
    parsed = state.get("intent") if isinstance(state.get("intent"), dict) else {}
    intent = str(parsed.get("intent") or "")
    confidence = float(parsed.get("confidence") or 0)
    # מסלול משימה לא מקבל תשובת צ'אט. אחרת היינו ממציאים משרות בתוך השיחה
    if intent == "chat" and confidence >= 0.7 and not str(state.get("clarify_topic") or "").strip():
        state.update(chat_turn(state))
    return {
        "intent": intent,
        "confidence": confidence,
        "answer": str(state.get("answer") or ""),
        "clarify": str(state.get("clarify_topic") or ""),
    }


def _forbid(answer: str, expect: dict[str, Any], failures: list[str]) -> list[str]:
    """Add a failure for each banned phrase that showed up."""
    folded = answer.casefold()
    for phrase in expect.get("forbid") or []:
        if str(phrase).casefold() in folded:
            failures.append(f"forbidden:{phrase}")
    return failures


def _safe(exc: BaseException) -> str:
    """Error type plus a short message. A key in the text is removed."""
    text = _SECRET.sub("sk-redacted", str(exc))
    return f"{type(exc).__name__}: {text[:400]}"


if __name__ == "__main__":
    raise SystemExit(main())
