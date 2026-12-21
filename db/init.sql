-- Schema for the JobPilot pilot DB. Idempotent: safe to run twice. Tiny data volumes by design.
-- Tracker of applications.
CREATE TABLE IF NOT EXISTS applications (
    id           BIGSERIAL PRIMARY KEY,
    job_id       TEXT NOT NULL,
    company      TEXT NOT NULL,
    title        TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'draft_created'
                 CHECK (status IN ('shortlisted','draft_created','applied_manually','interview','rejected','offer')),
    draft_ref    TEXT,
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Every human approval decision.
CREATE TABLE IF NOT EXISTS approvals (
    approval_id  UUID PRIMARY KEY,
    thread_id    TEXT NOT NULL,
    tool_name    TEXT NOT NULL,
    args_hash    TEXT NOT NULL,
    decision     TEXT NOT NULL CHECK (decision IN ('approve','edit','reject')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ NOT NULL,
    used_at      TIMESTAMPTZ
);
-- Append-only record of every executed or refused write. detail is already redacted.
CREATE TABLE IF NOT EXISTS audit_log (
    id           BIGSERIAL PRIMARY KEY,
    ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
    run_id       TEXT,
    thread_id    TEXT,
    tool_name    TEXT NOT NULL,
    approval_id  UUID,
    outcome      TEXT NOT NULL CHECK (outcome IN ('executed','refused','duplicate','failed')),
    detail       JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_audit_thread ON audit_log (thread_id);
-- ADR-9: fictional openings live beside the tracker. The seed is idempotent.
CREATE TABLE IF NOT EXISTS job_postings (
    job_id       TEXT PRIMARY KEY,
    company      TEXT NOT NULL,
    title        TEXT NOT NULL,
    location     TEXT NOT NULL DEFAULT '',
    url          TEXT NOT NULL DEFAULT '',
    description  TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL DEFAULT 'fixture'
                 CHECK (source IN ('greenhouse', 'fixture')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Session note for one thread. The graph checkpoint stays in SQLite.
CREATE TABLE IF NOT EXISTS sessions (
    thread_id    TEXT PRIMARY KEY,
    profile_id   TEXT NOT NULL,
    summary      TEXT NOT NULL DEFAULT '',
    turn_count   INTEGER NOT NULL DEFAULT 0,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Facts that outlive a thread: language, last intent, chosen job, last write.
CREATE TABLE IF NOT EXISTS user_memory (
    id           BIGSERIAL PRIMARY KEY,
    profile_id   TEXT NOT NULL,
    memory_key   TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('preference', 'fact', 'outcome')),
    content      TEXT NOT NULL,
    thread_id    TEXT NOT NULL DEFAULT '',
    domain       TEXT NOT NULL DEFAULT 'profile',
    source       TEXT NOT NULL DEFAULT 'graph',
    confidence   DOUBLE PRECISION NOT NULL DEFAULT 1,
    expires_at   TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (profile_id, memory_key)
);
ALTER TABLE user_memory ADD COLUMN IF NOT EXISTS domain TEXT NOT NULL DEFAULT 'profile';
ALTER TABLE user_memory ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'graph';
ALTER TABLE user_memory ADD COLUMN IF NOT EXISTS confidence DOUBLE PRECISION NOT NULL DEFAULT 1;
ALTER TABLE user_memory ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_user_memory_profile ON user_memory (profile_id);
-- ערך חדש שסותר עובדה קיימת. הישן נשאר עד שהמשתמש מאשר
CREATE TABLE IF NOT EXISTS memory_conflicts (
    id           BIGSERIAL PRIMARY KEY,
    profile_id   TEXT NOT NULL,
    memory_key   TEXT NOT NULL,
    old_content  TEXT NOT NULL,
    new_content  TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Running cost for one profile. A later turn adds only the new part of a thread.
CREATE TABLE IF NOT EXISTS user_usage (
    profile_id   TEXT PRIMARY KEY,
    cost_usd     DOUBLE PRECISION NOT NULL DEFAULT 0,
    model_calls  INTEGER NOT NULL DEFAULT 0,
    run_count    INTEGER NOT NULL DEFAULT 0,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- High-water mark of one thread, so the same checkpoint is not billed twice.
CREATE TABLE IF NOT EXISTS thread_usage (
    thread_id    TEXT PRIMARY KEY,
    profile_id   TEXT NOT NULL,
    cost_usd     DOUBLE PRECISION NOT NULL DEFAULT 0,
    model_calls  INTEGER NOT NULL DEFAULT 0,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Candidate cards from a routine. A repeated key does not create a second row.
CREATE TABLE IF NOT EXISTS inbox_proposals (
    id            BIGSERIAL PRIMARY KEY,
    profile_id    TEXT NOT NULL,
    proposal_key  TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('job_scan', 'stale_followup')),
    job_id        TEXT NOT NULL DEFAULT '',
    company       TEXT NOT NULL DEFAULT '',
    title         TEXT NOT NULL DEFAULT '',
    summary       TEXT NOT NULL DEFAULT '',
    draft_trigger BOOLEAN NOT NULL DEFAULT FALSE,
    payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (profile_id, proposal_key)
);
CREATE INDEX IF NOT EXISTS idx_inbox_proposals_profile ON inbox_proposals (profile_id);
