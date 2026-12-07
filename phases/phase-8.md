# Phase 8 — Evals, smoke, demo, docs, extras, final verification

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/09-observability-run-records-evals.md`
2. `course-reference/explanations/10-tests-with-fake-models.md`
3. `examples/ex08_evals_offline.py`
4. Skill: `.agents/skills/run-evals/SKILL.md`
5. Course templates: `course-reference/cmdguide/e08c_langsmith_offline.py`, `project/support_app_solution/evals/run.py`, `evals/checks.py`, `evals/cases.py`, `app/recording.py`, `scripts/smoke_agent.py`, `scripts/show_run.py`, `scripts/chat_cli.py`, `m08/offline_demo/demo_m08.py`, `tests/conftest.py`.

## Tests (must already exist; fill any gaps)
Mirror the course pyramid. All non-integration tests: **no key, no network, no Docker**.

| Layer | Folder | What it proves |
|---|---|---|
| Unit | `tests/unit` | settings & config check, factory, provider fallback, i18n, detection, NLP rules + chain, guardrails, registry (every tool classified, none named `send`), approval token (valid / expired / reused / wrong args / forged), routing, chunking |
| Graph | `tests/graph` | real graph + `ScriptedChatModel`: intent routing, clarify, apply_flow pauses at `select_job` and `approve_draft`, **no WRITE before approval**, reject never writes, approve writes exactly once, Critic loop stops after 2 rewrites then escalates, skills/links/people, injection fixture cannot trigger tools |
| API | `tests/api` | SSE event order, resume, 409 while pending, translated errors he/en, health/ready, rate limit |
| Integration | `tests/integration` | Postgres repositories, real **MCP stdio subprocess**, checkpoint survives restart, full offline E2E |
| Evals | `evals/` | intent routing, JobFit agreement, Critic sensitivity, Hebrew NER precision, approval-gate rate (must be 100%) |

- `tests/scripted_model.py`: `ScriptedChatModel` (`bind_tools` returns `self`, call counter, `calls(...)`, `final(...)`) plus `FailingChatModel`. Label: **test double, not AI**.
- `tests/conftest.py` autouse: reset demo/audit state, `RECORD_RUNS=false`, `LANGSMITH_TRACING=false`, force `MODEL_NAME=offline:demo`, clear `get_settings` cache.
- Never assert on live-model wording. Never edit a test to make it pass without explaining why the test was wrong.

## Evals (`evals/run.py`, Extra E21)
Datasets from `evals/cases/{intent_routing,jobfit,critic_sensitivity,hebrew_ner,approval_gate}.jsonl`. Evaluators are plain functions: `intent_ok`, `jobfit_status_agreement`, `critic_caught_fabrication`, `ner_precision`, `approval_gate_respected`, `links_load_ok`. With `LANGSMITH_API_KEY` → create/refresh dataset `LANGSMITH_DATASET_PREFIX-*` and upload; otherwise run locally with `upload_results=False`. The offline run (scripted/offline model) is a **regression gate for the wiring**; real-model numbers are reported separately and honestly as measured values, never as the design-doc targets. CI runs the offline evals.

## Run records (Extra E9) and cost (Extra E6)
`app/observability/{langsmith,run_recorder,cost}.py`. One JSON line per run: intent, node sequence, tool calls, fallback events, NLP provider, latency, tokens, cost, Critic results, HITL decisions. Per-run USD from `pricing.py`; enforce `MAX_COST_PER_RUN_USD`. `scripts/show_run.py --last` pretty-prints. Prompts and LangSmith metadata name `PROMPT_VERSION`.

## Smoke (`scripts/smoke_e2e.py`)
With `MODEL_NAME=offline:demo`, `JOBS_SOURCE=fixtures`, `GMAIL_MODE=local_file`: start the service in-process → chat "find a backend job and draft a letter" (Hebrew **and** English) → assert it pauses at `select_job` → resume → pauses at `approve_draft` → check **nothing was written** → approve → assert exactly one draft file + one tracker row + audit rows → print a compact transcript and `SMOKE OK`. Exit code ≠ 0 on any failed assertion. A second scenario forces the primary to fail and shows `fallback_used=True`.

## Demo (Extra E15)
`make demo` runs a 7-minute scripted flow (Hebrew then English, an approval, a fallback, an injection attempt that is blocked) with pauses and clear printed headings. `docs/demo-script.md` has the talking points and a fixtures-only backup.

## Docs
- `README.md` (English) and `README.he.md` (real Hebrew, `<div dir="rtl">` where needed): what JobPilot is, mermaid architecture, quick start (`cp .env.example .env`, `make setup db-up seed test smoke run`), how to run **without a key** (`MODEL_NAME=offline:demo`), the READ vs WRITE table and the "no send tool" guarantee, language support, evals, how fallback works, troubleshooting (`make check-env`, Docker down), link to `AGENTS.md`, and an **Extras** list.
- `docs/architecture.md` (mermaid + module responsibilities), `docs/runbook.md` ("what to do when a model is down / DB is down / approval is stuck"), `docs/decisions.md` complete, `docs/demo-script.md`.
- Extra E19: `tests/unit/test_docs_in_sync.py` — `AGENTS.md` mentions every `app/` subfolder and every registered tool. Update `AGENTS.md` if the tree grew; keep it short and point at this phase file / the core rule for details.

## Extras checklist (implement any missing item; list all in the README)
| # | Extra | Where |
|---|---|---|
| E1 | Structured logging (`run_id`, `thread_id`, `node`, `tool`, `latency_ms`) | `app/logging_setup.py` |
| E2 | Secrets hygiene (`SecretStr`, redaction filter, gitignore, gitleaks, check_env never prints values) | settings, pre-commit |
| E3 | Guardrails & prompt-injection defence | `app/guardrails/untrusted.py`, `tests/graph/test_injection.py` |
| E4 | PII handling + `DELETE /api/profile/data` | `guardrails/pii.py`, API |
| E5 | Prompt versioning in files | `app/prompts/` |
| E6 | Token & cost tracking, `MAX_COST_PER_RUN_USD` | `observability/cost.py` |
| E7 | Request bounds (call budget + deadline) | `graph/limits.py` |
| E8 | Rate limiting, 429 + `Retry-After`, fake clock | `api/rate_limit.py` |
| E9 | JSONL run records + `scripts/show_run.py --last` | `observability/run_recorder.py` |
| E10 | Idempotent seeds & writes | `scripts/seed.py`, WRITE tools |
| E11 | Makefile + pre-commit + CI (lint, mypy, tests, smoke, offline evals, `MODEL_NAME=offline:demo`) | repo root |
| E12 | `/health` and `/ready` (no paid calls) | `api/routes_health.py` |
| E13 | Graceful degradation modes | graph + tools |
| E14 | Fault injection | `app/tools/faults.py` |
| E15 | Demo script + `docs/demo-script.md` | `scripts/demo.py` |
| E16 | Approval hardening (expiry, single use, args-hash, HMAC, audit of refusals) | `mcp/approval_token.py` |
| E17 | Config doctor | `scripts/check_env.py` |
| E18 | ADRs and runbook | `docs/decisions.md`, `docs/runbook.md` |
| E19 | Docs-in-sync test | `tests/unit/test_docs_in_sync.py` |
| E20 | `.editorconfig`, pinned `constraints.txt` | root |
| E21 | Eval regression gate in CI (approval gate 100%, no `send` tool) | `evals/run.py`, CI |
| E22 | Accessibility basics in the UI | `static/` |

## Final report format
1. What was built (`tree -L 3 -I '__pycache__|.venv|data/runtime'`).
2. Real command outputs (pytest summary lines with counts, smoke, eval table, `docker compose ps`).
3. What could **not** be run and why (no key, no Docker, no network), and what was used instead.
4. Differences from the design doc (the five ADRs) and any new ADRs.
5. How to run the demo in 3 commands.
6. Open risks / TODOs (e.g. Melingo credentials, Gmail OAuth, real-model eval numbers).

## Checklist and acceptance
- [ ] `evals/*` + `evals/run.py`, `scripts/smoke_e2e.py`, `scripts/demo.py`, docs, both READMEs, run records + `show_run.py`.
- [ ] Every Extra has a pointer to a file and a test.

**Acceptance:** `make lint`, `make typecheck`, `make test`, `make test-int` (if Docker is available), `make smoke`, `make eval`, `make demo` all executed with real output; the evals report states which numbers are offline wiring checks vs real-model measurements; extras list verified item by item.
**Show:** all outputs + a final table "Extra → file → test".

This is the last phase. After the report, you are done.
