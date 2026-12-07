---
name: docker-db-pilot
description: Work with JobPilot's small pilot Postgres in Docker (docker-compose.yml, db/init.sql, idempotent seed, healthcheck, integration tests). Use when changing the schema, seeding, or debugging DB connectivity.
---
# Docker pilot DB

Files: `docker-compose.yml`, `db/init.sql`, `scripts/seed.py`. Course: `llmops-scan/docker-example/04-postgres/compose.yaml`.

## Rules
- Pilot size: one `postgres:16-alpine`, 256 MB limit, one named volume, healthcheck `pg_isready`, port bound to `127.0.0.1`.
- No extra services (no pgAdmin/Redis). The LangGraph checkpointer stays SQLite (design doc).
- Schema changes are idempotent (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`); `init.sql` runs only when the volume is created -> use `make db-reset` (deletes data) or a small migration script.
- Seeds use `ON CONFLICT ... DO NOTHING`; running the seed twice gives the same counts.
- Parameterized queries only; `DATABASE_URL` from `.env`.

## Commands
`make db-up` (waits for healthy) · `docker compose ps` · `make seed` (twice) · `make test-int` · `make db-down`.
If Docker is unavailable, say so: validate YAML only (`python -c "import yaml; yaml.safe_load(open('docker-compose.yml'))"`) and report integration tests as NOT RUN.
