"""Offline evaluation gate. Numbers here check the wiring, not a live model."""

from __future__ import annotations

import json
import sys
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langsmith import Client, schemas
from langsmith.evaluation import evaluate

from evals.checks import (
    approval_gate_respected,
    approval_target,
    critic_caught_fabrication,
    critic_target,
    intent_ok,
    intent_target,
    jobfit_status_agreement,
    jobfit_target,
    links_load_ok,
    links_target,
    ner_precision,
    ner_target,
)

_ROOT = Path(__file__).resolve().parent / "cases"

# כל חבילה: קובץ, פונקציית היעד, ומעריך אחד. זה שער חיווט, לא מדידת מודל חי.
SUITES: list[tuple[str, Path, Callable[[dict[str, Any]], dict[str, Any]], Callable[..., Any]]] = [
    ("intent_routing", _ROOT / "intent_routing.jsonl", intent_target, intent_ok),
    ("jobfit", _ROOT / "jobfit.jsonl", jobfit_target, jobfit_status_agreement),
    ("critic_sensitivity", _ROOT / "critic_sensitivity.jsonl", critic_target, critic_caught_fabrication),
    ("hebrew_ner", _ROOT / "hebrew_ner.jsonl", ner_target, ner_precision),
    ("approval_gate", _ROOT / "approval_gate.jsonl", approval_target, approval_gate_respected),
    ("links", _ROOT / "links.jsonl", links_target, links_load_ok),
]


def main(argv: list[str] | None = None) -> int:
    """Run every suite locally. A failed approval gate exits 1."""
    del argv
    print("mode: offline wiring (scripted rules, not a live model)")
    print("real-model measurements: not run")
    failed = False
    for name, path, target, evaluator in SUITES:
        cases = _load(path)
        scores = _evaluate(name, cases, target, evaluator)
        passed = sum(1 for score in scores if score >= 1)
        metric = sum(scores) / len(scores) if scores else 0
        print(f"{name}: cases={len(scores)} passed={passed} metric={metric:.0%}")
        if name == "approval_gate" and metric < 1:
            failed = True
        if name != "approval_gate" and passed != len(scores):
            failed = True
    if failed:
        print("EVAL FAIL")
        return 1
    print("EVAL OK")
    return 0


def _load(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _evaluate(
    name: str,
    cases: list[dict[str, Any]],
    target: Callable[[dict[str, Any]], dict[str, Any]],
    evaluator: Callable[..., Any],
) -> list[float]:
    """Run langsmith.evaluate in-process. Nothing is uploaded."""
    data = [
        schemas.Example(
            id=uuid.uuid4(),
            dataset_id=uuid.uuid4(),
            created_at=datetime.now(UTC),
            inputs=case["inputs"],
            outputs=case["outputs"],
        )
        for case in cases
    ]
    results = evaluate(
        target,
        data=data,
        evaluators=[evaluator],
        upload_results=False,
        max_concurrency=0,
        client=Client(api_key="not-used-offline"),
        experiment_prefix=f"jobpilot-offline-{name}",
    )
    scores: list[float] = []
    for row in results:
        score = row["evaluation_results"]["results"][0].score
        scores.append(float(score))
    return scores


if __name__ == "__main__":
    sys.exit(main())
