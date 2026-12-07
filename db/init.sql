-- Schema for the JobPilot pilot DB. Idempotent: safe to run twice. Tiny data volumes by design.
CREATE TABLE IF NOT EXISTS applications (          -- tracker (FR-10)
    id           BIGSERIAL PRIMARY KEY,
    job_id       TEXT NOT NULL,
    company      TEXT NOT NULL,
    title        TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'draft_created'
                 CHECK (status IN ('shortlisted','draft_created','applied_manually','interview','rejected','offer')),
    draft_ref    TEXT,
    idempotency_key TEXT NOT NULL UNIQUE,           -- same write twice = no-op
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS approvals (              -- every HITL decision (design doc 8.3)
    approval_id  UUID PRIMARY KEY,
    thread_id    TEXT NOT NULL,
    tool_name    TEXT NOT NULL,
    args_hash    TEXT NOT NULL,                     -- sha256 of canonical JSON of the arguments
    decision     TEXT NOT NULL CHECK (decision IN ('approve','edit','reject')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ NOT NULL,
    used_at      TIMESTAMPTZ                        -- single use
);
CREATE TABLE IF NOT EXISTS audit_log (              -- append-only record of every executed or refused write
    id           BIGSERIAL PRIMARY KEY,
    ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
    run_id       TEXT,
    thread_id    TEXT,
    tool_name    TEXT NOT NULL,
    approval_id  UUID,
    outcome      TEXT NOT NULL CHECK (outcome IN ('executed','refused','duplicate','failed')),
    detail       JSONB NOT NULL DEFAULT '{}'::jsonb -- already PII-redacted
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
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (profile_id, memory_key)
);
CREATE INDEX IF NOT EXISTS idx_user_memory_profile ON user_memory (profile_id);
