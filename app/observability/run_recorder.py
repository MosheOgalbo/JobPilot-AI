"""One JSON line per run. The line holds what the app observed, not hidden reasoning."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

from app.guardrails.pii import redact_pii

SCHEMA_VERSION = 1


@dataclass
class RunRecord:
    """The story of one request, in the order the service observed it."""

    run_id: str
    thread_id: str
    prompt_version: str
    model_requested: str
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    _start: float = field(default_factory=time.perf_counter, repr=False)

    def latency_ms(self) -> float:
        """Milliseconds since the record was opened."""
        return round((time.perf_counter() - self._start) * 1000, 1)

    def finish(self, **fields: Any) -> dict[str, Any]:
        """A JSON-ready dict. Text fields are redacted before they are stored."""
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "thread_id": self.thread_id,
            "prompt_version": self.prompt_version,
            "model_requested": self.model_requested,
            "started_at": self.started_at,
            "latency_ms": self.latency_ms(),
            "tokens": None,
        }
        for key, value in fields.items():
            if isinstance(value, str):
                payload[key] = redact_pii(value)[:500]
            else:
                payload[key] = value
        return payload


class JsonlRunSink:
    """Append each finished record to ``runs-<date>.jsonl``."""

    def __init__(self, folder: Path) -> None:
        """Remember the folder. It is created on the first write."""
        self.folder = Path(folder)
        self._lock = Lock()

    def __call__(self, record: dict[str, Any]) -> None:
        """Write one line. A secret-shaped string is redacted again."""
        self.folder.mkdir(parents=True, exist_ok=True)
        started = str(record.get("started_at") or "")
        path = self.folder / f"runs-{started[:10] or 'unknown'}.jsonl"
        line = redact_pii(json.dumps(record, ensure_ascii=False, default=str))
        with self._lock, path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def read_last(folder: Path) -> dict[str, Any] | None:
    """The last JSON line under ``folder``, or ``None`` when nothing was recorded."""
    paths = sorted(Path(folder).glob("runs-*.jsonl"))
    if not paths:
        return None
    lines = [line for line in paths[-1].read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        return None
    loaded = json.loads(lines[-1])
    return loaded if isinstance(loaded, dict) else None
