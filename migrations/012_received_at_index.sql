-- Online-only migration: run with `mise run migrate:received-at`.
-- init_schema() excludes this file: CREATE INDEX CONCURRENTLY cannot run in its
-- transaction. The operator runner checks catalog validity and repairs a
-- cancelled build before executing this statement, without replaying on boot.
CREATE INDEX CONCURRENTLY idx_events_received_at ON public.events (received_at, id);
