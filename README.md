# Candystore

Candystore is the durable event audit trail for Bloodbank. It receives
CloudEvents from Dapr pub/sub, stores the full envelope in PostgreSQL, exposes
query and summary APIs, and serves a React UI from the same Python process.

## Run Locally

```bash
pip install -e '.[dev]'
python -m candystore.main  # DATABASE_URL defaults to the stack's 127.0.0.1:5434
```

The server listens on `APP_PORT` or `3001`.

## Port contract

`8683` is the canonical Candystore API/UI port on **every peer**, bound to
loopback only (`127.0.0.1:8683`, `compose.yml` maps it to the container's
`3001`). Each machine runs its own Candystore at that address; stores are never
federated or copied between machines. Consumers resolve the base URL as
`$CANDYSTORE_URL`, then `http://127.0.0.1:8683` (a blank value falls back), so
one default is correct everywhere and an override covers a non-default install
(a restore probe, the legacy bloodbank `candystore` profile on `3603`). The
other host ports are part of the same contract: Postgres `5434`, Dapr HTTP
`3504`. `CANDYSTORE_PORT`, `CANDYSTORE_POSTGRES_PORT` and
`CANDYSTORE_DAPR_HTTP_PORT` exist for one-off side-by-side runs; changing a
default is a cross-repo contract change. `tests/test_port_contract.py` guards it.

## Recover Session Context

Run `mise run cli:install`, then `candystore context latest` in any registered
project. It returns a handoff from the last three sessions across agent CLIs,
excluding the current session when its ID is available. Use `--project`,
`--since`, and `--json` for explicit scope or structured evidence.
See [the context and startup-hook guide](docs/context-handoff.md).

## Project Placement

Events record a working directory, not a project. `project_dir_map` maps one
to the other, and every project filter (`context latest`, the feed, heat maps)
reads it. The app places a directory the first time it sees one, resolved
against the `projects` table. That table is a projection of the pjangler
registry, which only the host can read, so a newly registered project appears
after the next `mise run project:sync`. Candybar runs it hourly
(`candystore-project-sync`; the old user timer is retired).

## Full-history rollups

A scheduled read model must never scan `events` (6.1M rows / 41 GB) to count
something across all history; its cost would grow with the trail, not with
what changed. A rollup is a small table that statement-level triggers on
`events` keep exact in the same transaction as every INSERT, DELETE, UPDATE
and TRUNCATE (`migrations/011_event_rollups.sql`). `work_dirs` (events per
working directory) feeds project:sync, which used to `GROUP BY` the whole
trail every hour (11-26 s) and now reads ~2k rows.

- `python -m candystore.rollups seed` adds the history that predates the
  triggers, once, exactly and without locking out ingest. project:sync seeds
  an unready rollup itself.
- `mise run rollups:verify` proves each rollup equals a full scan taken in the
  same snapshot. `mise run rollups:status` shows readiness and seed cost.
- A new rollup: copy 011's table + four triggers, register it in `ROLLUPS`
  (`candystore/rollups.py`) with the identical key expression.

## Index health

`mise run db:check` runs amcheck `bt_index_check` on every btree index
(`heapallindexed` on tables under 2 GB) and reports collation-version drift;
it exits 1 on either. The app also logs drift at boot. Why: this cluster was
initdb'd on musl (postgres:16-alpine) and moved to glibc
(pgvector/pgvector:pg16) on 2026-10-06 with no REINDEX, after which
`project_dir_map_pkey` admitted 63 duplicate keys. The Postgres image is
pinned to `pg16-bookworm` so a pull can never change the C library under the
data dir.

## LLM spend

What did a task cost, and which routing strategy spent it best? A read model
over `bloodbank.llm.usage.recorded`, built by a sweep so the 55 GB `events`
table is never scanned by a report (`migrations/013_llm_spend.sql`,
`candystore/spend.py`, `candystore/spend_report.py`):

- `llm_spend_fact`: one row per request (`usage_id`), with the strategy, role,
  route, tokens, USD cost and its basis (`upstream_reported`, `derived_quota` =
  `billed_quota / 500000 / group_ratio`, `subscription` = null, `free` = 0) and
  its root task. The optional `routing`, `task` and `cost` objects of the event
  are used when present and derived from `attribution` when not.
- `llm_root` / `llm_session_root`: the root task of a session, found by the
  ladder: the request's `task.ref`, the first turn's prompt head or git branch,
  lineage (parent session or invocation), the Plane parent walk (`px task get`,
  cached in `llm_ticket_cache`), else `session:<root session id>`. The ticket
  regex and `ticket_ref` follow the atom `llm.spend.attribution`
  (`candystore/spend_attribution.py`; `features.toml [atoms]`).
- `task_value` / view `task_value_latest`: the story point of a root. A human
  value beats an agent value beats the Plane t-shirt size (XS 1, S 2, M 3, L 5,
  XL 8); newest wins within a source. `candystore spend value set AAI-123 5
  --by jarad -m why` emits the immutable `bloodbank.llm.task.annotated` fact; the
  sweep projects it.

```bash
candystore spend sweep [--since 7d]          # Candybar llm-spend-sweep runs it hourly (minute 17)
candystore spend top --since 7d --by root    # root | strategy | route | role
candystore spend root AAI-123 [--json]       # one root's roles, routes, strategies, sessions
candystore spend strategy --since 7d --json  # the gateway strategy sweep's input
candystore spend value set AAI-123 5 --by jarad -m "two services and a migration"
```

Reads go to the API (`--direct` queries the database). The incremental sweep
reads usage events from 72 hours before its watermark; an event that arrives
later than that by event time (a backfill after an outage) needs
`candystore spend sweep --since <window>`. A pass that fails leaves the
watermark where it was. Facts without a session have no root. The sweep's
desk is `.candybars/llm-spend-sweep/`.

## API

- `GET /healthz`
- `GET /readyz`
- `GET /dapr/subscribe`
- `POST /events/all`
- `GET /events`
- `GET /events/:id`
- `GET /events/:id/summary`
- `GET /events/:id/raw`
- `GET /sessions/:correlationid`
- `GET /sessions/:correlationid/summary`
- `GET /context/latest`
- `GET /summary/heatmap`
- `GET /summary/daily`
- `GET /summary/by-cli`
- `GET /summary/by-project`
- `GET /spend/strategy?since=7d`
- `GET /spend/top?since=7d&by=root|strategy|route|role&limit=20&sort=cost|tokens|requests`
- `GET /spend/root/:ref`

## Development

```bash
mise run install
mise run test
mise run lint
cd web && npm install && npm run build
```

Postgres-backed tests use `CANDYSTORE_TEST_DATABASE_URL` or `DATABASE_URL`.
