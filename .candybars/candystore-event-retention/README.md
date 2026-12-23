# candystore-event-retention

Daily Candybar job that keeps the CandyStore `events` table from growing without
bound. For every rule in `rules.txt` it runs `candystore prune`, which, per batch
of 2000 rows in one transaction: locks eligible rows, appends them (and any
embedding) to a gzip JSONL archive, fsyncs it, then deletes exactly those IDs.
Nothing is deleted that is not already durable in an archive.

- Archives: `~/backups/candystore/event-archive/` (`*.jsonl.gz` + `*.manifest.json`
  with counts, cutoff and SHA-256). ~440 bytes per tool event compressed.
- Restore: `uv run candystore restore <archive.jsonl.gz>` (idempotent, skips IDs
  that already exist; round-trip proven byte-identical on 2026-11-23, embeddings included).
- Disk: PostgreSQL DELETE makes space reusable inside the table; it does not
  shrink files. Pruning stops growth. Reclaiming disk needs `pg_repack` or a
  `VACUUM FULL` window (table rewrite, needs free space equal to the table).
- Archives live on the same disk as the database, which is not off-host
  recovery. See `docs/audits/2026-11-11-content-retention.md` for the off-host plan.

Rules (operator, 2026-11-23): `agent.tool.requested`, `agent.hook.updated` and
`llm.allowance.observed` at 30 days. The first manual run removed 303,462
tool.requested rows (archive 136 MB, SHA-256 in its manifest).

Rules (2026-11-29): the agent rules became entity families,
`bloodbank.agent.tool.*`, `bloodbank.agent.hook.*` and `bloodbank.system.hook.*`,
all at 30 days. Exact-type rules had left `agent.tool.completed` (the largest type
by bytes, 7.8 GB, 398k rows past 30 days) and the hook-hub snapshot
`system.hook.updated` (3.0 GB, 90 s TTL heartbeats) unbounded, so the table kept
growing while the job reported success every day. A family is resolved against
the types present at run time, so a sibling a producer adds later is covered
without editing the rules. `candystore prune` refuses a family with fewer than
three literal segments (`bloodbank.agent.*`), so a rule can never widen into
durable facts such as `llm.usage.recorded`, which stays unruled.

The first family run (manual, 2026-11-29) archived then deleted 487,001 rows:
398,656 `agent.tool.completed`, 73,430 `system.hook.updated`, 10,714
`agent.hook.updated`, 4,201 `agent.tool.requested` (one 1.94 GB archive, 487,001
lines verified, SHA-256 in its manifest). A plain VACUUM then left the table
files at 44.7 GB with about 9 GB of heap/TOAST free for reuse, so the next
weeks of ingest fill freed pages instead of growing the volume.

Rules (2026-12-23, Jarad): `bloodbank.cron.candybar.invoked` and
`.completed` at 30 days (~1.9M rows, ~3.7 GB, ~60 MB/day; Candybar keeps its
own run history). `failed`, `skipped`, `created` and `updated` stay unruled.
Archives now have retention too: after pruning, `prune.sh` deletes
`events-*.jsonl.gz` archives (and their `.manifest.json`) older than 90 days
by mtime, on local disk (`CANDYSTORE_ARCHIVE_KEEP_DAYS` overrides). Before
this the archive directory grew without bound (5.8 GB on 2026-12-23).

A manual VACUUM in `candystore-postgres` needs `PARALLEL 0`: the container's
`/dev/shm` is 64 MB and a parallel index vacuum fails with "could not resize
shared memory segment". Autovacuum is unaffected.
