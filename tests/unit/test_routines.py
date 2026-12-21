"""Proposal-only routines. No model, no network, and no write tool."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.mcp import write_tools
from app.routines.guard import RoutineWriteBlocked, refuse_write
from app.routines.job_scan import run_job_scan
from app.routines.memory_store import MemoryInbox
from app.routines.ports import RoutinePorts
from app.routines.run import main
from app.routines.runner import run_routines
from app.routines.stale_followup import run_stale_followup
from app.settings import get_settings
from tests.graph.support import settings

_ROOT = Path(__file__).resolve().parents[2]


class _Jobs:
    """Stand-in openings. The scan never writes them back."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows
        self.calls = 0

    def list_jobs(self) -> list[dict[str, object]]:
        self.calls += 1
        return [dict(row) for row in self.rows]


class _Memory:
    """Search facts for one profile."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows

    def search_facts(self, profile_id: str) -> list[dict[str, object]]:
        del profile_id
        return [dict(row) for row in self.rows]


class _Apps:
    """Tracker rows. A status change would show up in ``updates``."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows
        self.updates: list[tuple[str, str]] = []

    def list_applications(self) -> list[dict[str, object]]:
        return [dict(row) for row in self.rows]


def _ports(
    jobs: list[dict[str, object]] | None = None,
    facts: list[dict[str, object]] | None = None,
    apps: list[dict[str, object]] | None = None,
) -> tuple[RoutinePorts, MemoryInbox, _Apps]:
    inbox = MemoryInbox()
    applications = _Apps(apps or [])
    ports = RoutinePorts(
        jobs=_Jobs(jobs or []),
        memory=_Memory(facts or []),
        applications=applications,
        inbox=inbox,
    )
    return ports, inbox, applications


def _opening(
    job_id: str,
    title: str,
    company: str = "Northwind Labs",
    description: str = "Python and Docker. Fictional opening.",
) -> dict[str, object]:
    return {
        "job_id": job_id,
        "title": title,
        "company": company,
        "location": "Tel Aviv",
        "description": description,
    }


def test_job_scan_proposes_a_match_and_skips_a_miss() -> None:
    """A backend constraint proposes the backend opening and ignores jobs that only share Python."""
    ports, inbox, _apps = _ports(
        jobs=[
            _opening("1001", "Backend engineer"),
            _opening("1003", "Frontend developer", description="React and TypeScript. Fictional opening."),
            _opening("1004", "QA engineer", description="Python test automation. Fictional opening."),
        ],
        facts=[{"domain": "search", "memory_key": "search_constraint", "content": "backend python"}],
    )
    created = run_job_scan(ports, "local-user", "en")
    assert created == 1
    cards = inbox.list_for("local-user")
    assert [card["job_id"] for card in cards] == ["1001"]
    assert cards[0]["kind"] == "job_scan"
    assert cards[0]["draft_trigger"] is False


def test_job_scan_does_not_duplicate_the_same_proposal() -> None:
    """A second scan leaves one card for that job id."""
    ports, inbox, _apps = _ports(
        jobs=[_opening("1001", "Backend engineer")],
        facts=[{"domain": "search", "memory_key": "search_constraint", "content": "backend"}],
    )
    assert run_job_scan(ports, "local-user", "en") == 1
    assert run_job_scan(ports, "local-user", "en") == 0
    assert len(inbox.list_for("local-user")) == 1


def test_job_scan_skips_a_job_already_in_the_tracker() -> None:
    """An opening that is already tracked is not proposed again."""
    ports, inbox, _apps = _ports(
        jobs=[_opening("1001", "Backend engineer")],
        facts=[{"domain": "search", "memory_key": "search_constraint", "content": "backend"}],
        apps=[{"job_id": "1001", "company": "Northwind Labs", "title": "Backend engineer", "status": "draft_created"}],
    )
    assert run_job_scan(ports, "local-user", "en") == 0
    assert inbox.list_for("local-user") == []


def test_job_scan_without_search_memory_writes_nothing() -> None:
    """An intent label is not a search. The inbox stays empty."""
    ports, inbox, _apps = _ports(
        jobs=[_opening("1001", "Backend engineer")],
        facts=[{"domain": "search", "memory_key": "last_intent", "content": "apply"}],
    )
    assert run_job_scan(ports, "local-user", "en") == 0
    assert inbox.list_for("local-user") == []


def test_stale_followup_respects_the_day_threshold() -> None:
    """Eight days is stale at the default. Two days is not. Closed statuses stay out."""
    old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    fresh = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    ports, inbox, apps = _ports(
        apps=[
            {
                "job_id": "1",
                "company": "Northwind",
                "title": "Backend",
                "status": "applied_manually",
                "updated_at": old,
            },
            {
                "job_id": "2",
                "company": "Contoso",
                "title": "Data",
                "status": "interview",
                "updated_at": old,
            },
            {
                "job_id": "3",
                "company": "Fabrikam",
                "title": "QA",
                "status": "applied_manually",
                "updated_at": fresh,
            },
            {
                "job_id": "4",
                "company": "Adventure",
                "title": "PM",
                "status": "rejected",
                "updated_at": old,
            },
        ]
    )
    created = run_stale_followup(ports, "local-user", "en", stale_days=7)
    assert created == 2
    cards = inbox.list_for("local-user")
    assert {card["job_id"] for card in cards} == {"1", "2"}
    assert all(card["draft_trigger"] is True for card in cards)
    assert apps.updates == []
    assert [row["status"] for row in apps.rows] == [
        "applied_manually",
        "interview",
        "applied_manually",
        "rejected",
    ]


def test_stale_followup_does_not_duplicate() -> None:
    """The same job and timestamp produce one card."""
    old = (datetime.now(UTC) - timedelta(days=10)).isoformat()
    ports, inbox, _apps = _ports(
        apps=[
            {
                "job_id": "9",
                "company": "Northwind",
                "title": "Backend",
                "status": "interview",
                "updated_at": old,
            }
        ]
    )
    assert run_stale_followup(ports, "local-user", "he", stale_days=7) == 1
    assert run_stale_followup(ports, "local-user", "he", stale_days=7) == 0
    assert len(inbox.list_for("local-user")) == 1


def test_routines_call_zero_write_or_send_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Write helpers stay unused, and a send name is refused."""
    calls: list[str] = []

    def _spy(name: str):
        def _wrapped(*_args: object, **_kwargs: object) -> str:
            calls.append(name)
            return "should-not-run"

        return _wrapped

    monkeypatch.setattr(write_tools, "gmail_create_draft", _spy("gmail_create_draft"))
    monkeypatch.setattr(write_tools, "tracker_upsert", _spy("tracker_upsert"))
    monkeypatch.setattr(write_tools, "outreach_save_draft", _spy("outreach_save_draft"))
    old = (datetime.now(UTC) - timedelta(days=9)).isoformat()
    ports, inbox, apps = _ports(
        jobs=[_opening("1001", "Backend engineer")],
        facts=[{"domain": "search", "memory_key": "search_constraint", "content": "backend"}],
        apps=[
            {
                "job_id": "2",
                "company": "Contoso",
                "title": "Data",
                "status": "interview",
                "updated_at": old,
            }
        ],
    )
    chosen = settings(routines_enabled=True, profile_id="local-user")
    result = run_routines(chosen, ports)
    assert result["ran"] is True
    assert result["job_scan"] == 1
    assert result["stale_followup"] == 1
    assert calls == []
    assert apps.updates == []
    assert len(inbox.list_for("local-user")) == 2
    with pytest.raises(RoutineWriteBlocked):
        refuse_write("gmail_create_draft")
    with pytest.raises(RoutineWriteBlocked):
        refuse_write("gmail_send")


def test_disabled_flag_skips_the_scan() -> None:
    """The default flag reads nothing, even when a match exists."""
    ports, inbox, _apps = _ports(
        jobs=[_opening("1001", "Backend engineer")],
        facts=[{"domain": "search", "memory_key": "search_constraint", "content": "backend"}],
    )
    jobs = ports.jobs
    result = run_routines(settings(routines_enabled=False), ports)
    assert result == {"ran": False, "reason": "disabled", "job_scan": 0, "stale_followup": 0}
    assert isinstance(jobs, _Jobs)
    assert jobs.calls == 0
    assert inbox.list_for("local-user") == []


def test_cli_exits_quietly_when_disabled(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """``python -m app.routines.run`` does no work while ROUTINES_ENABLED is false."""
    monkeypatch.setenv("ROUTINES_ENABLED", "false")
    get_settings.cache_clear()
    assert main() == 0
    assert "routines disabled" in capsys.readouterr().err


def test_routine_modules_do_not_import_write_tools() -> None:
    """The package has no write-tool import and no send helper."""
    folder = _ROOT / "app" / "routines"
    for path in folder.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "write_tools" not in source
        assert "app.mcp.write" not in source
        assert "save_gmail_draft" not in source
        assert "insert_application" not in source
