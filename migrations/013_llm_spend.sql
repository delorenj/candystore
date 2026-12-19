-- LLM spend telemetry: one fact per settled gateway request, rolled up to the
-- root task that caused it, with a human/agent value (story point) attached.
--
-- `events` is a 55 GB append-only trail and must never be full-scanned. These
-- tables are a read model over `bloodbank.llm.usage.recorded`, filled by
-- `candystore spend sweep` (candystore/spend.py): it reads the trail by
-- (type, time) with a received_at watermark and upserts here, so a report pays
-- for the facts it touches, not for the trail.
--
-- Replay-safe, like 011: init_schema() runs every migration on every boot
-- inside one short transaction (no ledger, CANDYS-24), so every statement is
-- IF NOT EXISTS / OR REPLACE and no rewrite of existing rows happens here.

-- One row per settled request (data.usage_id is the key and is stable across
-- exporter retries and backfill). Columns marked * come from the optional
-- `routing` / `task` / `cost` objects when the event carries them, else are
-- derived from `attribution` by spend.fact_from_event.
CREATE TABLE IF NOT EXISTS llm_spend_fact (
    usage_id          TEXT PRIMARY KEY,
    event_id          UUID NOT NULL,
    time              TIMESTAMPTZ NOT NULL,          -- occurred_at
    received_at       TIMESTAMPTZ NOT NULL,
    session_id        TEXT,
    agent_id          TEXT,                          -- * Claude Code subagent id
    root_ref          TEXT,                          -- llm_root.root_ref, set by the root ladder
    strategy          TEXT,                          -- * 'auto', 'metered', 'ipm-auto', ... NULL off auto
    strategy_hash     TEXT,                          -- * 12 hex chars of the deciding policy
    family            TEXT,                          -- attribution.family
    role              TEXT,                          -- * routing.role
    route             TEXT NOT NULL,
    account_id        TEXT,
    provider          TEXT,
    billing_class     TEXT,
    input_tokens      BIGINT,                        -- normalized total input (uncached + cache read + write)
    cache_read        BIGINT,
    cache_write       BIGINT,
    output_tokens     BIGINT,
    reasoning_tokens  BIGINT,
    cost_usd          NUMERIC(14,8),                 -- NULL for subscription rows
    cost_basis        TEXT,                          -- upstream_reported|derived_quota|subscription|free
    outcome           TEXT,
    status_code       INTEGER,
    latency_ms        BIGINT,
    -- Routing detail kept so a report can slice without re-reading events.
    mode              TEXT,                          -- auto|free|explicit
    requested_model   TEXT,
    role_source       TEXT,
    rung              TEXT,
    tier              TEXT,
    effort            TEXT,
    policy_version    TEXT,
    decision_id       TEXT,
    task_ref          TEXT,                          -- * a ticket key only (slugs are not roots)
    parent_session_id TEXT                           -- * for child sessions
);

CREATE INDEX IF NOT EXISTS idx_llm_spend_fact_time     ON llm_spend_fact (time);
CREATE INDEX IF NOT EXISTS idx_llm_spend_fact_root     ON llm_spend_fact (root_ref, time);
CREATE INDEX IF NOT EXISTS idx_llm_spend_fact_session  ON llm_spend_fact (session_id);
CREATE INDEX IF NOT EXISTS idx_llm_spend_fact_strategy ON llm_spend_fact (strategy, time)
    WHERE strategy IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_llm_spend_fact_received ON llm_spend_fact (received_at);
CREATE INDEX IF NOT EXISTS idx_llm_spend_fact_task_ref ON llm_spend_fact (task_ref)
    WHERE task_ref IS NOT NULL;

-- A root task: a Plane ticket (the top-most ancestor) or, failing that, the
-- root conversation. `title` of a session root is the first ~120 characters of
-- its first prompt; it never leaves candystore except through this API.
CREATE TABLE IF NOT EXISTS llm_root (
    root_ref    TEXT PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('ticket', 'session')),
    title       TEXT,
    resolved_by TEXT,
    first_seen  TIMESTAMPTZ,
    last_seen   TIMESTAMPTZ
);

-- Session -> root. `leaf_ref` is the ticket the ladder found BEFORE the Plane
-- parent walk, so a parent that becomes known later re-points every session
-- that rolled up under the leaf without re-running the ladder.
CREATE TABLE IF NOT EXISTS llm_session_root (
    session_id        TEXT PRIMARY KEY,
    root_ref          TEXT NOT NULL,
    leaf_ref          TEXT,
    parent_session_id TEXT,
    resolved_by       TEXT NOT NULL,
    resolved_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_llm_session_root_leaf ON llm_session_root (leaf_ref)
    WHERE leaf_ref IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_llm_session_root_fallback ON llm_session_root (resolved_at)
    WHERE resolved_by = 'session';

-- Cache of `px task get <ref> --json` (the Plane parent walk). `found` false
-- means Plane answered "no such ticket"; a transport failure is never cached.
CREATE TABLE IF NOT EXISTS llm_ticket_cache (
    ref        TEXT PRIMARY KEY,
    found      BOOLEAN NOT NULL,
    title      TEXT,
    parent_ref TEXT,
    size       TEXT,                                  -- XS|S|M|L|XL|XXL
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- What a root was worth. `id` is the bloodbank.llm.task.annotated event id for
-- human/agent rows (so projecting the same fact twice is a no-op) and a stable
-- uuid5 of the root for the single mirrored plane_size row.
CREATE TABLE IF NOT EXISTS task_value (
    id       UUID PRIMARY KEY,
    root_ref TEXT NOT NULL,
    kind     TEXT NOT NULL CHECK (kind IN ('fib', 'points', 'complexity')),
    value    NUMERIC(10,2) NOT NULL CHECK (value > 0),
    source   TEXT NOT NULL CHECK (source IN ('human', 'agent', 'plane_size')),
    set_by   TEXT NOT NULL,
    set_at   TIMESTAMPTZ NOT NULL,
    note     TEXT
);
CREATE INDEX IF NOT EXISTS idx_task_value_root ON task_value (root_ref, kind);

-- One value per (root, kind): human beats agent beats plane_size, and within a
-- source the newest wins.
CREATE OR REPLACE VIEW task_value_latest AS
SELECT DISTINCT ON (root_ref, kind)
       id, root_ref, kind, value, source, set_by, set_at, note
FROM task_value
ORDER BY root_ref, kind,
         CASE source WHEN 'human' THEN 1 WHEN 'agent' THEN 2 ELSE 3 END,
         set_at DESC, id;

-- Sweep cursors. `usage` is the received_at of the newest usage event folded in;
-- `annotated` the same for bloodbank.llm.task.annotated.
CREATE TABLE IF NOT EXISTS llm_sweep_state (
    name                TEXT PRIMARY KEY,
    watermark_received_at TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
