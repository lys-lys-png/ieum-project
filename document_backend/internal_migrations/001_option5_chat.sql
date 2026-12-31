-- C's proposed interface for E's migration review. Gateway never runs DDL.
-- Dedicated internal database schema, owned by the migration role.
CREATE SCHEMA ieum_chat;
CREATE TABLE ieum_chat.sessions (
    id uuid PRIMARY KEY,
    owner_id text NOT NULL,
    department text NOT NULL,
    role_name text NOT NULL,
    clearance text NOT NULL,
    state text NOT NULL DEFAULT 'GENERAL' CHECK (state IN ('GENERAL','PENDING','SECURE','CLOSED')),
    revision bigint NOT NULL DEFAULT 0,
    touched_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX sessions_idle ON ieum_chat.sessions (touched_at);
CREATE TABLE ieum_chat.evidence (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES ieum_chat.sessions(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('document','ops')),
    payload jsonb NOT NULL,
    selected boolean NOT NULL DEFAULT false,
    expires_at timestamptz NOT NULL DEFAULT clock_timestamp() + interval '15 minutes'
);
CREATE INDEX evidence_session ON ieum_chat.evidence (session_id);
CREATE INDEX evidence_expiry ON ieum_chat.evidence (expires_at);
-- Example only: replace ieum_gateway with B/E's dedicated runtime role.
-- GRANT USAGE ON SCHEMA ieum_chat TO ieum_gateway;
-- GRANT SELECT, INSERT, UPDATE, DELETE ON ieum_chat.sessions, ieum_chat.evidence TO ieum_gateway;
