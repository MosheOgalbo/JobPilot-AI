"""Job board reads. Fixtures are the default. The live board is optional."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from app.guardrails.untrusted import wrap_untrusted
from app.schemas.job_posting import JobPosting
from app.settings import Settings
from app.tools.faults import raise_if_planned
from app.tools.job_email import posting_apply_email

_FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "jobs"
_ATTEMPTS = 3


@dataclass(frozen=True)
class Opening:
    """One fictional or board opening, plus the board token that listed it."""

    board_token: str
    posting: JobPosting


def fixture_apply_email(job_id: str) -> str:
    """Apply address stored on a sample opening. Empty when that file has none."""
    wanted = str(job_id)
    # האינדקס שומר רק את תוכן המשרה. הכתובת נשארת בשדה של קובץ הדוגמה
    for item in _fixtures():
        if item.posting.job_id == wanted:
            return item.posting.apply_email
    return ""


def list_all_openings(settings: Settings) -> list[dict[str, object]]:
    """Every opening the current source knows. Fixtures skip the board-token filter."""
    # במצב דוגמה מחזירים את כל הקבצים, גם אם הלוח לא ברשימת GREENHOUSE
    items = _fixtures() if settings.jobs_source == "fixtures" else _live_boards(settings)
    return [_public(item) for item in items]


def list_openings(board_token: str, settings: Settings) -> dict[str, object]:
    """List openings for one board. An unknown board asks for a pasted description."""
    raise_if_planned("greenhouse_list_jobs")
    found = [item for item in _load(settings) if item.board_token == board_token]
    if not found:
        return {
            "ok": False,
            "board_token": board_token,
            "jobs": [],
            "ask": "Paste the job description so it can be parsed.",
        }
    return {"ok": True, "board_token": board_token, "jobs": [_public(item) for item in found]}


def get_opening(board_token: str, job_id: str, settings: Settings) -> dict[str, object]:
    """Return one opening. A missing id asks for a pasted description."""
    raise_if_planned("greenhouse_get_job")
    for item in _load(settings):
        if item.board_token == board_token and item.posting.job_id == str(job_id):
            return {"ok": True, "job": _public(item)}
    return {
        "ok": False,
        "board_token": board_token,
        "job_id": str(job_id),
        "ask": "Paste the job description so it can be parsed.",
    }


def _load(settings: Settings) -> list[Opening]:
    """Read fixtures, or the public board API when that source is selected."""
    if settings.jobs_source == "fixtures":
        return _fixtures()
    return _live_boards(settings)


def _fixtures() -> list[Opening]:
    """Load the fictional Greenhouse-shaped files. No network."""
    openings: list[Opening] = []
    for path in sorted(_FIXTURES.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        board = str(payload["board_token"])
        company = str(payload["company"])
        for job in payload["jobs"]:
            openings.append(
                Opening(
                    board_token=board,
                    posting=JobPosting(
                        job_id=str(job["id"]),
                        title=str(job["title"]),
                        company=company,
                        location=_location(job.get("location")),
                        url=str(job.get("absolute_url") or ""),
                        description=str(job.get("content") or ""),
                        apply_email=posting_apply_email(
                            str(job.get("apply_email") or ""),
                            str(job.get("content") or ""),
                        ),
                        source="fixture",
                    ),
                )
            )
    return openings


def _live_boards(settings: Settings) -> list[Opening]:
    """Fetch each configured board. A 404 board is simply absent."""
    openings: list[Opening] = []
    for token in settings.greenhouse_board_tokens:
        status, payload = _http_json(
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true",
            settings.tool_timeout_seconds,
        )
        if status == 404 or not isinstance(payload, dict):
            continue
        for job in payload.get("jobs", []):
            if not isinstance(job, dict):
                continue
            openings.append(
                Opening(
                    board_token=token,
                    posting=JobPosting(
                        job_id=str(job.get("id", "")),
                        title=str(job.get("title") or "Untitled"),
                        company=token,
                        location=_location(job.get("location")),
                        url=str(job.get("absolute_url") or ""),
                        description=str(job.get("content") or ""),
                        apply_email=posting_apply_email("", str(job.get("content") or "")),
                        source="greenhouse",
                    ),
                )
            )
    return openings


def _http_json(url: str, timeout: float) -> tuple[int, object]:
    """GET JSON. Timeouts are retried. The response body is not logged."""
    last: Exception | None = None
    for _attempt in range(_ATTEMPTS):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
                return int(response.status), json.loads(raw)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return 404, None
            last = exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last = exc
    raise TimeoutError("greenhouse did not answer") from last


def _location(value: object) -> str:
    """Greenhouse sends a location object. A plain string is accepted too."""
    if isinstance(value, dict):
        return str(value.get("name") or "")
    return str(value or "")


def _public(item: Opening) -> dict[str, object]:
    """Return the posting with the description wrapped as untrusted data."""
    posting = item.posting
    return {
        "job_id": posting.job_id,
        "title": posting.title,
        "company": posting.company,
        "location": posting.location,
        "url": posting.url,
        "apply_email": posting.apply_email,
        "source": posting.source,
        "board_token": item.board_token,
        "description": wrap_untrusted("greenhouse", posting.description),
    }
