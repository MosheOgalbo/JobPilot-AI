"""The pilot database file stays small. Profile indexing is covered with the evidence bank."""

from __future__ import annotations

from pathlib import Path

from scripts.seed import profile_index_hook

_ROOT = Path(__file__).resolve().parents[2]


def test_compose_is_a_single_local_postgres() -> None:
    """One Postgres 16 container, localhost only, with a memory cap and a healthcheck."""
    text = (_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "postgres:16-alpine" in text
    assert "127.0.0.1:" in text
    assert "256m" in text
    assert "pg_isready" in text
    assert "db-data" in text
    assert "pgadmin" not in text.lower()
    assert "redis" not in text.lower()
    assert "profiles:" not in text
    assert "\n  app:\n" in text
    assert "\n  web:\n" in text


def test_schema_keeps_the_idempotency_key_and_the_job_table() -> None:
    """Tracker duplicates are blocked, and fictional jobs have their own table."""
    sql = (_ROOT / "db" / "init.sql").read_text(encoding="utf-8")
    assert "idempotency_key TEXT NOT NULL UNIQUE" in sql
    assert "CREATE TABLE IF NOT EXISTS job_postings" in sql
    assert "CREATE TABLE IF NOT EXISTS applications" in sql
    assert "CREATE TABLE IF NOT EXISTS approvals" in sql
    assert "CREATE TABLE IF NOT EXISTS audit_log" in sql
    assert "CREATE TABLE IF NOT EXISTS sessions" in sql
    assert "CREATE TABLE IF NOT EXISTS user_memory" in sql
    assert "domain TEXT NOT NULL DEFAULT 'profile'" in sql
    assert "CREATE TABLE IF NOT EXISTS memory_conflicts" in sql
    assert "CREATE TABLE IF NOT EXISTS inbox_proposals" in sql


def test_profile_index_hook_accepts_settings() -> None:
    """The seed can index with an explicit settings object, including the offline embedder."""
    assert "settings" in profile_index_hook.__annotations__
