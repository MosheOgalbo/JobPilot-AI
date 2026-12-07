# Phase 0 — Foundation and AI-tool files

Do **only this phase**. Read `.cursor/rules/00-jobpilot-core.mdc` (already applied) and the files listed below. Then STOP.

## Read first (and nothing else from course-reference)
1. `course-reference/explanations/00-architecture-overview.md` (architecture methods).
2. `course-reference/explanations/01-settings-and-model-factory.md` (Settings + `create_model` idea; factory code itself is Phase 1).
3. Course templates (style, not copy-paste): `course-reference/project/support_app_solution/app/settings.py`, `app/errors.py`, `course-reference/cmdguide/e07_settings_contracts_api.py`.
4. Kit files already in the repo — **keep them**, do not rewrite from memory: `.env.example`, `.gitignore`, `Makefile`, `pyproject.toml`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `.editorconfig`, `AGENTS.md`, `CLAUDE.md`, `.cursor/rules/`, `.agents/skills/`, `docs/VERIFIED-VERSIONS.md`, `examples/`.

## What this phase builds
Repo skeleton, typed `Settings` + startup validation, logging, errors, constraints, and a proof that the toolchain works.

## Directory tree (create empty packages with `__init__.py`; add other files when a later phase needs them)

```text
jobpilot/
├── START-HERE.md  AGENTS.md  CLAUDE.md  Makefile  README.md  README.he.md (README bodies can wait for Phase 8; touch placeholders)
├── pyproject.toml  requirements.txt  requirements-dev.txt  requirements-nlp.txt  constraints.txt
├── .env.example  .gitignore  .editorconfig  .pre-commit-config.yaml
├── docker-compose.yml  db/init.sql
├── examples/  course-reference/  phases/  .agents/skills/  .cursor/rules/
├── .github/workflows/ci.yml
├── docs/{design/,architecture.md,phases.md,decisions.md,runbook.md,demo-script.md,VERIFIED-VERSIONS.md}
├── data/{profile/,fixtures/jobs/,fixtures/hebrew_posts.jsonl,runtime/}   # runtime is gitignored
├── app/{__init__,settings,config_check,errors,logging_setup}.py
├── app/{llm,prompts,schemas,i18n,nlp,rag,db,tools,mcp,guardrails,graph,observability,api}/  # empty packages
├── scripts/   tests/{unit,graph,api,integration}/  evals/
```

Do **not** create `.claude/skills/` or `.github/copilot-instructions.md` (lean kit: skills live only in `.agents/skills/`, which Cursor reads — https://cursor.com/docs/context/skills).

## Settings and startup validation (`app/settings.py`, `app/config_check.py`)
- `Settings(BaseSettings)` mirrors **every** variable in `.env.example` (already in the kit — do not invent a shorter list). Types and constraints: positive timeouts, `allow_inf_nan=False`, `Literal` for enums, `SecretStr` for keys. `get_settings()` is `@lru_cache`.
- Parse comma / JSON lists (`FALLBACK_MODEL_NAMES`, `GREENHOUSE_BOARD_TOKENS`, `HEBREW_NLP_PROVIDERS`, `CORS_ORIGINS`) into `list[str]`.
- `validate_settings_at_startup(settings) -> list[ConfigProblem]` collects **all** problems, not just the first, e.g.:
  - `MODEL_NAME` not `offline:demo` and `OPENAI_API_KEY` empty (openai: prefix),
  - a fallback model whose provider key is missing (warn if `FALLBACK_ENABLED=true`),
  - `LANGSMITH_TRACING=true` without `LANGSMITH_API_KEY`,
  - `APPROVAL_SECRET` empty or shorter than 32 chars (error); equals the example value while `APP_ENV=prod` (error),
  - `DATABASE_URL` empty/unparseable; `GMAIL_MODE=gmail_api` without credentials file,
  - `HEBREW_NLP_PROVIDERS` contains `melingo` while `HEBREW_NLP_ALLOW_COMMERCIAL=false` (info: skipped),
  - unknown names in any enum/list.
- On failure the app **refuses to start** and prints a table: variable, problem, how to fix (**never** print secret values). `python -m scripts.check_env` runs the same check and exits non-zero.
- Tests: missing key, bad timeout, bad list item, short secret, offline mode needs no key, all problems reported together; **`.env.example` vars == `Settings` fields**.

`app/errors.py`: `JobPilotError` + subclasses (`ConfigurationError`, `ProviderUnavailableError`, `ApprovalPendingError`, `NoPendingApprovalError`, …) with **no HTTP** inside (the API layer maps them later).
`app/logging_setup.py`: structured logs + a redaction filter (keys, tokens, `approval_id` prefixes). No `print` in `app/`.

## Dependencies
Start from the kit `pyproject.toml` / `examples/requirements.lock.txt` (table in `docs/VERIFIED-VERSIONS.md`). Add for the app: `sqlalchemy==2.1.10`, `psycopg[binary]==3.3.9`, `pre-commit==4.7.0`. Do **not** add `langchain-mcp-adapters`. Record the final tested set in `constraints.txt`. `pyproject.toml`: ruff, mypy, pytest markers `integration` and `eval`, `asyncio_mode = "auto"`. Keep `extend-exclude = ["course-reference"]`.

## Extras that belong here
E1 structured logging · E2 secrets hygiene (gitignore already lists `.env` / `secrets/` / `data/runtime/`) · E11 Makefile + pre-commit + CI (already in the kit; extend CI later) · E17 `make check-env` · E18 start `docs/decisions.md` with the five ADRs from the core rule · E20 `.editorconfig` + pinned constraints.

## Checklist
- [x] Create the venv, install `examples/requirements.lock.txt`, run `python -m pytest -q examples/tests` (expect `31 passed`) and `python examples/ex01_model_factory_fallback.py`. Show the output. This proves the toolchain before any app code.
- [x] Repo skeleton from the tree above. `requirements*.txt`, `constraints.txt` after a real install.
- [x] Keep kit `.env.example` / `.gitignore` / Makefile / pyproject / pre-commit / CI / editorconfig / AGENTS.md / CLAUDE.md / rules / skills.
- [x] `Settings` + `config_check` + `scripts/check_env.py` + `errors.py` + `logging_setup.py`.
- [x] `docs/decisions.md` (five ADRs) and confirm `docs/phases.md` points at these phase files.

## Acceptance
`python -m scripts.check_env` fails clearly on an empty `.env` (show the table) and passes with `MODEL_NAME=offline:demo` + a generated `APPROVAL_SECRET`. `make lint` and `make test` green (settings/config tests). The test "`.env.example` vars == `Settings` fields" passes.
**Show:** check_env output (both cases), the pytest summary line, `tree -L 2`.

Then **STOP** and wait for "Continue". Do not start Phase 1.
