# JobPilot

JobPilot is a Hebrew and English chat assistant for a software job search. A supervisor classifies the message, then one of four flows runs: apply, skills, links, or people. The assistant drafts email. It does not send it.

```mermaid
flowchart TD
    user[Chat] --> api[FastAPI SSE]
    api --> supervisor[Supervisor]
    supervisor --> apply[Apply]
    supervisor --> skills[Skills]
    supervisor --> links[Links]
    supervisor --> people[People]
    apply --> hitl[Approval card]
    people --> hitl
    hitl --> writes[Draft file and tracker]
    apply --> bank[Evidence bank]
    skills --> bank
```

## Quick start

```bash
test -f .env || cp .env.example .env
make setup
make db-up
make seed
make test
make smoke
make run
```

If `.env` already exists, leave it. Copying the example over it erases the API key.

Open http://127.0.0.1:8000 . The page starts in Hebrew, right to left.

## Without an API key

```bash
.venv/bin/python -m scripts.smoke_e2e
DEMO_PAUSE_SECONDS=8 .venv/bin/python -m scripts.demo
```

Use `.venv/bin/python`. The system `python` on this Mac stops on the Xcode license and never reaches the script.

`offline:demo` is a fixed stand-in, labelled **not AI**. It does not open a socket. Plain replies echo the user text. Structured replies follow keyword rules so the demo can pause on a job choice and on a draft approval.

## READ and WRITE

| Class | Tools | Rule |
|---|---|---|
| READ | `greenhouse_list_jobs`, `greenhouse_get_job`, `parse_job_description`, `hebrew_nlp_analyze`, `evidence_search`, `web_search`, `validate_links`, `tracker_list` | free |
| WRITE | `gmail_create_draft`, `tracker_upsert`, `outreach_save_draft` | interrupt, then a signed `approval_id` |

There is no tool whose name contains `send`. A test locks that in.

## Language

The UI and the errors ship in Hebrew and English. Hebrew text is normalized before retrieval. A web page found in search is study material. It is not proof that the work was done.

A conversation stays on its thread in the SQLite checkpoint, and the page restores that thread after a refresh. A short session note and a few facts (language, last intent, chosen job, last saved draft) are written to Postgres under `PROFILE_ID`. The next conversation on a new thread still receives those facts. They are passed to the model as data.

## Evals

`make eval` runs an offline wiring gate: intent routing, JobFit evidence, critic fabrication, Hebrew rules, link checks, and the approval gate. The approval gate must be 100%, and it never executes a write. Those numbers are not live-model quality. Live-model numbers are a separate measurement and are not claimed here.

## Fallback

A transient failure (timeout, 429, 5xx) is retried, then the next model in `FALLBACK_MODEL_NAMES` is tried. `401` and `insufficient_quota` stop. `make smoke` includes a dead primary and prints `fallback_used=True`.

## Troubleshooting

- `make check-env` prints which names are missing. It does not print secret values.
- If Postgres is down, `make db-up`. `/ready` reports `database: false` until it answers.
- A stuck approval is one thread. Reject it in the card, or start a new chat. The checkpointer file is `data/runtime/checkpoints.sqlite`.
- Details for agents: [AGENTS.md](AGENTS.md). Decisions: [docs/decisions.md](docs/decisions.md). Operations: [docs/runbook.md](docs/runbook.md).

## Extras

| # | Extra | File |
|---|---|---|
| E1 | Structured logging | `app/logging_setup.py` |
| E2 | Secret redaction | `app/settings.py` |
| E3 | Untrusted-text wrapping | `app/guardrails/untrusted.py` |
| E4 | PII redaction and profile delete | `app/guardrails/pii.py` |
| E5 | Versioned prompts | `app/prompts/loader.py` |
| E6 | USD cap | `app/observability/cost.py` |
| E7 | Call and time limits | `app/graph/limits.py` |
| E8 | Rate limit | `app/api/rate_limit.py` |
| E9 | JSONL run records | `app/observability/run_recorder.py` |
| E10 | Idempotent seed | `scripts/seed.py` |
| E11 | Makefile and CI | `Makefile` |
| E12 | Health and ready | `app/api/routes_meta.py` |
| E13 | Limit stop instead of a crash | `app/graph/limits.py` |
| E14 | Fault injection | `app/tools/faults.py` |
| E15 | Demo script | `scripts/demo.py` |
| E16 | Signed single-use approval | `app/mcp/approval_token.py` |
| E17 | Config doctor | `scripts/check_env.py` |
| E18 | ADRs and runbook | `docs/decisions.md` |
| E19 | Docs-in-sync test | `tests/unit/test_phase8.py` |
| E20 | Editorconfig and pins | `constraints.txt` |
| E21 | Offline eval gate | `evals/run.py` |
| E22 | RTL page, label, live region | `app/api/static/index.html` |

Show the latest run with `python -m scripts.show_run --last`.
