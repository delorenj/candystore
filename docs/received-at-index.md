# CANDYS-55: shared arrival-time index (source delivery only)

Pillar `belsky-doctrine`: all received-time readers share `(received_at, id)`;
no second pagination engine is introduced. This is not a deployment or a live
migration authorization.

## Operator procedure

`init_schema()` intentionally skips `migrations/012_received_at_index.sql`:
boot replays its transactional migrations, while `CREATE INDEX CONCURRENTLY`
cannot run in a transaction and may outlast the boot deadline. On an explicitly
selected database, run `DATABASE_URL=<intended DSN> mise run migrate:received-at`
**separately**, before relying on the new access path. Confirm the actual
connection target first; the command refuses an absent `DATABASE_URL`. It takes
an advisory lock to serialize its own runners, checks exact index definition
and validity, skips a valid matching index, drops a matching **invalid** index
concurrently, then recreates and verifies it. A cancelled concurrent build can
leave an invalid catalog entry; rerun the same command to recover. If it reports
an unexpected definition, stop and investigate rather than dropping anything.
`lock_timeout=5s` can abort on contention; rerun after the blocker clears.
The index is optional for startup; queries remain correct until it is built.
No `IF NOT EXISTS` conceals an invalid index. No existing table rows are changed.

For an independent catalog check:

```sql
SELECT i.indisvalid, pg_get_indexdef(c.oid), pg_size_pretty(pg_relation_size(c.oid))
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_index i ON i.indexrelid = c.oid
WHERE n.nspname = 'public' AND c.relname = 'idx_events_received_at';
```

## Disposable PostgreSQL measurement (not the live archive)

`pgvector/pgvector:pg16`, fresh `candystore_test`, random loopback Docker port;
30,000 generated events, 1-second receive-time spacing, random-looking
`md5(i::text)::uuid` IDs, short fixture envelope, `ANALYZE events`. Queries
select only `(id, received_at)`; a caller selecting wide payload columns may
need heap fetches and different buffers. `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`
was run before and after creation with a warm-cache fixture:

```sql
SELECT id, received_at FROM events
ORDER BY received_at DESC, id DESC LIMIT 100;

SELECT id, received_at FROM events
WHERE (received_at, id) > ($1, $2) AND received_at < $3
ORDER BY received_at, id LIMIT 1000;
```

`$1,$2` were the row at offset 1000 in receive order; `$3` was the
maximum received time plus one second. Actual results (execution time,
shared hit/read buffers, main scan):

| Query | Before | After |
| --- | --- | --- |
| recent 100 | 6.837 ms; 698/0; sequential scan + sort | 0.062 ms; 5/0; backward index-only scan |
| bounded export 1000 | 9.108 ms; 698/0; sequential scan + sort | 0.226 ms; 31/0; forward index-only scan |

Measured `pg_relation_size('public.idx_events_received_at')`: **1,228,800
bytes (1200 kB)** on this 30k-row fixture. The recent query met the <5 ms,
<500-buffer target here. This does **not** establish production latency or
index size on the historically ~6.9M-row archive; no live DB was accessed.
Warm-cache measurements on tiny envelopes are not representative of a cold
large archive, and this fixture had 100/1000 heap visibility fetches even on
index-only scans. Re-run `EXPLAIN (ANALYZE, BUFFERS)` and inspect the actual
size after an explicitly authorized online production build.

Disposable test proof: 265 pytest cases passed; `mise run lint`,
`mise run test:schema`, and `mise run build:ui` passed. The tests prove valid
index replay is no-op (same OID), invalid-index repair, explicit target refusal,
and the ordinary database suite. No deployment or restart performed.
