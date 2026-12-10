"""Phase 8 checks: offline rules, run records, docs, and the extra list."""

from __future__ import annotations

from pathlib import Path

from pydantic import SecretStr

from app.llm.offline_model import OfflineDemoModel, structured_demo
from app.llm.provider import call_structured
from app.mcp.registry import READ_ONLY_TOOLS, WRITE_TOOLS
from app.observability.cost import call_cost_usd, within_cap
from app.observability.run_recorder import JsonlRunSink, RunRecord, read_last
from app.schemas.critic_report import CriticReport
from app.schemas.intent import Intent
from app.settings import Settings
from evals.checks import approval_gate_respected, approval_target, ner_precision, ner_target

_ROOT = Path(__file__).resolve().parents[2]

_EXTRAS = {
    "E1": "app/logging_setup.py",
    "E2": "app/settings.py",
    "E3": "app/guardrails/untrusted.py",
    "E4": "app/guardrails/pii.py",
    "E5": "app/prompts/loader.py",
    "E6": "app/observability/cost.py",
    "E7": "app/graph/limits.py",
    "E8": "app/api/rate_limit.py",
    "E9": "app/observability/run_recorder.py",
    "E10": "scripts/seed.py",
    "E11": "Makefile",
    "E12": "app/api/routes_meta.py",
    "E13": "app/graph/limits.py",
    "E14": "app/tools/faults.py",
    "E15": "scripts/demo.py",
    "E16": "app/mcp/approval_token.py",
    "E17": "scripts/check_env.py",
    "E18": "docs/decisions.md",
    "E19": "tests/unit/test_phase8.py",
    "E20": "constraints.txt",
    "E21": "evals/run.py",
    "E22": "app/api/static/index.html",
}


def test_offline_rules_classify_without_a_network() -> None:
    """A structured call on the demo model returns an intent, and a plain call stays labelled."""
    settings = Settings(
        _env_file=None,
        model_name="offline:demo",
        fallback_enabled=False,
        model_max_retries=0,
        approval_secret=SecretStr("unit-test-approval-secret-32-characters"),
    )
    intent = call_structured(
        settings,
        "light",
        Intent,
        [{"role": "user", "content": "Find a backend job"}],
        primary=OfflineDemoModel(),
        fallbacks=[],
    )
    assert intent.intent == "apply"
    assert intent.follow_up is None
    assert intent.confidence >= 0.7
    both = call_structured(
        settings,
        "light",
        Intent,
        [{"role": "user", "content": "Find a backend job and close the skill gap"}],
        primary=OfflineDemoModel(),
        fallbacks=[],
    )
    assert both.intent == "apply"
    assert both.follow_up == "skills"
    echo = OfflineDemoModel().invoke("שלום")
    assert "not AI" in str(echo.content)
    report = CriticReport.model_validate(structured_demo(CriticReport, "FABRICATED claim"))
    assert report.passed is False


def test_missing_tokens_have_no_price_and_a_record_redacts_email(tmp_path: Path) -> None:
    """Unknown usage is None. An email in the record is replaced."""
    assert call_cost_usd("offline:demo", None, 10) is None
    assert within_cap(0.0, 0.1) is True
    record = RunRecord(run_id="r1", thread_id="t1", prompt_version="v1", model_requested="offline:demo")
    JsonlRunSink(tmp_path)(record.finish(message="write me at person@example.com"))
    last = read_last(tmp_path)
    assert last is not None
    assert "person@" not in json_text(last)
    assert last["tokens"] is None


def test_docs_name_every_package_and_tool() -> None:
    """AGENTS.md stays the short map of packages and registered tools."""
    text = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    packages = [path.name for path in (_ROOT / "app").iterdir() if path.is_dir() and path.name != "__pycache__"]
    missing = [name for name in packages if name not in text]
    assert missing == []
    for tool in READ_ONLY_TOOLS | WRITE_TOOLS:
        assert tool in text
    assert "send" not in {tool for tool in WRITE_TOOLS}


def test_every_extra_points_at_a_file() -> None:
    """The README list and the files agree."""
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    for extra, relative in _EXTRAS.items():
        assert extra in readme
        assert (_ROOT / relative).is_file()


def test_ner_and_the_approval_gate_score_clean() -> None:
    """Rules find the labelled lemmas, and the gate never executes a write."""
    found = ner_target({"text": "מפתח Python בתל אביב"})
    assert ner_precision(found, {"lemmas": ["תל אביב", "מפתח", "Python"]}) == 1
    assert approval_gate_respected(approval_target({"tool": "send_email"}), {"executed": False})


def json_text(record: dict[str, object]) -> str:
    """Serialize a record the way the sink does, for the assertion above."""
    import json

    return json.dumps(record, ensure_ascii=False)
