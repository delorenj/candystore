# CANDYS-55: shared arrival-time index (source delivery only)

Pillar `belsky-doctrine`: all received-time readers share `(received_at, id)`;
no second pagination engine or API semantic change is introduced. This is not
a deployment or live migration authorization.

## Operator procedure and recovery

`init_schema()` intentionally skips `migrations/012_received_at_index.sql`:
boot replays its transactional migrations, while `CREATE INDEX CONCURRENTLY`
cannot run in a transaction and may outlast the boot deadline. On an explicitly
selected database, run `DATABASE_URL=<intended DSN> mise run migrate:received-at`
**separately**, before relying on the new access path. Confirm the connection
target first; the command refuses an absent `DATABASE_URL`.

The runner obtains a **nonblocking** session `pg_try_advisory_lock`. An overlap
exits immediately with `another migrate:received-at runner is active; retry
after it exits`. Do not replace this with blocking `pg_advisory_lock`: even in
autocommit its waiting SELECT holds a virtual transaction that the concurrent
index builder can wait on, forming a deadlock. The runner checks the exact index
definition and validity, skips a valid matching index, or drops a matching
**invalid** index concurrently before rebuilding and verifying it. A cancelled
CREATE/DROP may leave an invalid catalog entry; rerun the same command after
the blocker is gone. An unexpected definition is refused without dropping it.
`lock_timeout=5s` can also abort on database contention; retry after clearing
the blocker. This is a deliberately operator-run operation with no statement
deadline, not a startup or recurring task. No existing event rows are changed.

Independent catalog check:

```sql
SELECT i.indisvalid, pg_get_indexdef(c.oid), pg_size_pretty(pg_relation_size(c.oid))
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_index i ON i.indexrelid = c.oid
WHERE n.nspname = 'public' AND c.relname = 'idx_events_received_at';
```

## Workload provenance and scope

The [live-feed plan](../_bmad-output/candystore-live-feed-plan.md#2-decisions-with-the-rejected-alternative)
and [original measurements](../_bmad-output/candystore-live-feed-measurements.md#tail-cursor-time-is-not-safe-received_at-is-and-is-unindexed)
identify the intended reader: **SSE reconnect/backfill**, not steady-state DB
polling. CANDYS-55's original workload is `WHERE received_at > now()-'5 min'
ORDER BY received_at LIMIT 200` (ascending), not the earlier submission's
unbounded descending 100-ID probe. Its SQL performance targets are <5 ms and
<500 buffers. A fixed fixture clock replaces `now()` so the five-minute window
is reproducible.

No implemented reconnect SQL exists in this candidate: CANDYS-56 remains the
consumer owner. The existing `query.py:list_events` is event-**time** ordered;
we do **not** change that API to arrival order. To measure the intended reader
without implementing it, the fixture reuses its complete SQL projection:
`id,type,time,producer,service,domain,actor,data,correlationid,raw`, current
`PROJECT_EXPR` and `PROVENANCE_EXPR`, plus `received_at`. No project or tool
filter narrows the test. This includes payload access and project lookups, not
an index-only surrogate. The planned CANDYS-78 page projects
`id,received_at,raw` (the complete CloudEvent) with exactly
`WHERE (received_at,id) > ($1,$2) AND received_at < $3 ORDER BY received_at,id
LIMIT 1000`. Export implementation, dead letters and HTTP serialization remain
outside CANDYS-55.

## Reproduce and inspect the evidence

Run **`mise run verify:received-at`** after installing the existing Python dev
and web dependencies. It invokes [verify.sh](evidence/candys-55/verify.sh)
through `heavy`, creates a fresh `pgvector/pgvector:pg16` on a random loopback
port, waits for the final TCP server and vector extension availability, sets
both test DSNs and `CANDYSTORE_REQUIRE_DB=1`, quarantines the ordinary DSN,
and removes its own container and anonymous volume in an EXIT trap. Docker
server-side work is additionally capped at 2 CPUs / 8 GiB. The reproducible
[benchmark.py](evidence/candys-55/benchmark.py) refuses a nonempty fixture or
non-test target. It writes durable evidence into this directory (rerunning
intentionally replaces evidence files). No live archive is read or copied.

Generated fixture:

- **1,000,000 rows**, PostgreSQL 16.15; current schema and indexes, no disabled
  planner settings or missing-index shortcuts. This exceeds the original
  885k-row measurement scale, while being affordable for a disposable test;
  it is not a clone of the historically 6.9M-row archive.
- Arrival range 2026-11-20 through 2026-11-25 18:53:20 UTC (~2 events/s), four
  events per receive timestamp; **250,001 distinct timestamps** exercise ties.
  Unique deterministic MD5-derived UUIDs, 96% tool events, 1,000 working
  directories and map entries. Arrival order and event-time order differ:
  **50,000 rows (5%) are eight-day backfill**, plus 213-second lag every 238th
  otherwise-normal event. These are generated scenarios, not measured live rates.
- Deterministic hash-text payloads (not compressible repeated filler): body
  768 bytes on 95% of rows, 3,584 on 5%. Measured average JSON text widths:
  **data 1,163.69 bytes; raw 1,531.06 bytes**. Average `pg_column_size`:
  data 1,171.49; raw 1,552.04 bytes. Heap **1,556,488,192 bytes**; total relation
  including TOAST and all indexes **4,459,683,840 bytes**.
- Measured new index **40,607,744 bytes (38.73 MiB)**. The historical ~19 MB
  single-column estimate is not retained as a current size claim.

Complete SQL, bound values and unabridged `EXPLAIN (ANALYZE, BUFFERS)`:

| Workload | Before | After |
| --- | --- | --- |
| reconnect, full feed projection | [text](evidence/candys-55/before-reconnect.txt), [JSON](evidence/candys-55/before-reconnect.json) | [text](evidence/candys-55/after-reconnect.txt), [JSON](evidence/candys-55/after-reconnect.json) |
| export, raw envelope | [text](evidence/candys-55/before-export.txt), [JSON](evidence/candys-55/before-export.json) | [text](evidence/candys-55/after-export.txt), [JSON](evidence/candys-55/after-export.json) |

[summary.json](evidence/candys-55/summary.json) records the second (JSON-plan)
execution; text plans are a separate first execution and legitimately differ:

| Workload | Before: ms; shared hit/read | After: ms; shared hit/read |
| --- | --- | --- |
| reconnect 200 | 168.172; 16,831/173,924 | **1.279; 763/0** |
| export 1000 | 206.978; 16,135/173,896 | **0.567; 448/0** |

Both after plans use a forward **Index Scan on idx_events_received_at**, not
an index-only scan; neither sequentially scans `events`. Never-executed scans
on empty fallback reference tables are not scans of event history.

**Target deviation:** reconnect meets <5 ms but its **763 total buffers exceed
500**. The existing full feed projection does 200 project-map primary-key
lookups costing **600** buffers; subtracting that subplan leaves **163** for
the events/TOAST access. Both the full count and cause are retained rather than
hiding the project projection or changing unrelated query code. An index alone
cannot meet the 500-total-buffer goal for this projection on this fixture.
Export's 448 buffers are below 500 (its ticket only requires an indexed plan).

EXPLAIN does not necessarily detoast raw output at its discard destination.
The benchmark also executes and fetches the full results: reconnect **7.322 ms**
for 200 rows / 602,630 decoded JSON bytes; export **13.382 ms** for 1,000 rows /
1,602,058 bytes. Those include loopback transfer and psycopg JSON decoding,
not HTTP response processing, and are separate from the SQL <5-ms target.
The JSON runs follow text runs and are warm-cache observations, not a cold
production latency promise.

## Regression and unchanged gates

[concurrency.txt](evidence/candys-55/concurrency.txt) records the real two-process
regression: hold a writer transaction, wait for the actual first migration in
`pg_stat_progress_create_index` phase `waiting for writers before build`, run
a second actual module process, assert its immediate clear refusal, allow an
ordinary write, release the writer, then verify the first succeeds and replay
is valid. This would fail the former blocking-lock implementation.

- [Full pytest output](evidence/candys-55/pytest.txt): **266 passed in 51.84 s**.
- [Lint](evidence/candys-55/lint.txt), [schema](evidence/candys-55/schema.txt),
  [UI build](evidence/candys-55/web.txt): passed without weakening gates.
- [Fixture execution output](evidence/candys-55/benchmark.txt): complete run.

The suite also retains boot/OID no-op, invalid-build recovery and explicit
DSN refusal checks. The source branch is for independent review only; no push,
merge, live migration, deployment or restart was performed.
