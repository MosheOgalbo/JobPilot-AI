# Phase 3 — Database in Docker, repositories, seed

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/11-docker-postgres-ci-llmops.md`
2. Skill: `.agents/skills/docker-db-pilot/SKILL.md`
3. Course templates: `course-reference/llmops-scan/docker-example/04-postgres/compose.yaml`, `.../init.sql`.
   The kit already has `docker-compose.yml` and `db/init.sql` — **keep them** unless a check fails (say why if you change them). Do not add pgAdmin, Redis, or extra services.

## Spec (pilot size)
Only the database runs in Docker; the app runs on the host with `make run`. Tens to hundreds of rows: one Postgres 16 alpine container, a 256 MB memory cap, one named volume, a healthcheck, port bound to `127.0.0.1`.

- ADR reminder: app data (tracker, approvals, audit) in Postgres; the **LangGraph checkpointer stays SQLite** (Phase 6). Do not add Postgres checkpointing.
- `app/db/session.py`: SQLAlchemy 2 + `psycopg`, `DATABASE_URL`, sessions via a context manager, **parameterized queries only**.
- Repositories: `tracker`, `approvals`, `audit`. `applications.idempotency_key` is UNIQUE.
- `scripts/seed.py` is **idempotent** (`INSERT ... ON CONFLICT (idempotency_key) DO NOTHING`). Safe to run twice — a test asserts identical row counts. Seed a handful of tracker rows. Profile indexing is Phase 5; leave a hook.
- `make db-up` is `docker compose up -d --wait db`.
- Extra E10: idempotent seeds and (later) idempotent WRITE tools.

## Checklist
- [ ] Confirm/adapt `docker-compose.yml` + `db/init.sql`.
- [ ] `db/session.py` + repositories (tracker, approvals, audit).
- [ ] Idempotent `scripts/seed.py`.
- [ ] Integration tests marked `integration` (`tests/integration/test_postgres_repos.py`).

## Acceptance
`make db-up` shows the container **healthy**; `make seed` twice → identical row counts; `make test-int -k postgres` green; a test proves `applications.idempotency_key` blocks duplicates.
If Docker is unavailable, say so, run repository tests against a clearly-labelled SQLite stand-in only if the repositories support it, and report integration as **not run**. Unit tests must still be green.
**Show:** `docker compose ps`, seed output twice, row counts (`SELECT count(*)`), pytest output.

Then **STOP** and wait for "Continue".
