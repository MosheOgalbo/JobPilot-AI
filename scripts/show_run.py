"""Pretty-print one JSONL run record. ``--last`` reads the newest line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.observability.run_recorder import read_last
from app.settings import get_settings


def main(argv: list[str] | None = None) -> int:
    """Print a record. Missing files exit 1."""
    parser = argparse.ArgumentParser(description="Show one JobPilot run record.")
    parser.add_argument("--last", action="store_true", help="print the newest record")
    parser.add_argument("--dir", default="", help="folder of runs-*.jsonl (default: settings)")
    parser.add_argument("run_id", nargs="?", help="print the record with this id")
    args = parser.parse_args(argv)
    folder = Path(args.dir) if args.dir else Path(get_settings().runs_dir)
    if args.run_id:
        record = _find(folder, args.run_id)
    elif args.last:
        record = read_last(folder)
    else:
        parser.print_help()
        return 2
    if record is None:
        print("no run record")
        return 1
    _print(record)
    return 0


def _find(folder: Path, run_id: str) -> dict[str, object] | None:
    for path in sorted(folder.glob("runs-*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if isinstance(record, dict) and record.get("run_id") == run_id:
                return record
    return None


def _print(record: dict[str, object]) -> None:
    """A short view. The raw line is not dumped, so a long body stays out."""
    print(f"run_id: {record.get('run_id')}")
    print(f"thread_id: {record.get('thread_id')}")
    print(f"prompt_version: {record.get('prompt_version')}")
    print(f"model_requested: {record.get('model_requested')}")
    print(f"intent: {record.get('intent')} ({record.get('confidence')})")
    print(f"nodes: {record.get('nodes')}")
    print(f"hitl: {record.get('hitl')}")
    print(f"nlp_provider: {record.get('nlp_provider')}")
    print(f"fallback_events: {record.get('fallback_events')}")
    print(f"model_calls: {record.get('model_calls')}")
    print(f"tokens: {record.get('tokens')}")
    print(f"cost_usd: {record.get('cost_usd')}")
    print(f"latency_ms: {record.get('latency_ms')}")
    print(f"error: {record.get('error')}")


if __name__ == "__main__":
    sys.exit(main())
