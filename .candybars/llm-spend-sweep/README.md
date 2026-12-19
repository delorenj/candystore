# llm-spend-sweep

Hourly (minute 17, America/New_York). Runs `candystore spend sweep`, which folds
new `bloodbank.llm.usage.recorded` events into the spend read model
(`migrations/013_llm_spend.sql`) and answers "what did this root task cost, and
which routing strategy spent it best?".

## What a pass does

1. Reads usage events newer than the stored watermark (event time back 72 h and
   arrival time back 2 min, keyset-paged on `(time, id)`; `events` is never
   scanned whole) and upserts one `llm_spend_fact` per `usage_id`. Optional
   `routing`, `task` and `cost` objects are used when the event carries them and
   derived from `attribution` otherwise (`AAI_QUOTA_PER_USD = 500000`).
2. Resolves each new session to a root task: the request's `task.ref`, then the
   first turn's prompt head or git branch, then lineage (parent session or
   invocation), then the Plane parent walk (`px task get <ref> --json`, cached in
   `llm_ticket_cache`; a t-shirt size becomes a `plane_size` story point), else
   `session:<root session id>`.
3. Projects `bloodbank.llm.task.annotated` events into `task_value` and refreshes
   `llm_root`.

The watermark moves only when a pass finishes, so a failed pass is retried in
full by the next one. A second pass over the same window changes nothing.

## Run it by hand

```
./.candybars/llm-spend-sweep/run.sh              # incremental
./.candybars/llm-spend-sweep/run.sh --since 7d   # re-read a window
```

Arrivals older than 72 h by event time (a backfill after an outage) are not seen
by the incremental pass; run `--since <window>` for them. It is safe to run any
time: a held advisory lock makes a concurrent pass exit with `skipped`.

## Reading the result

`candystore spend top --since 7d --by root`, `candystore spend root <ref>`,
`candystore spend strategy --since 7d --json` and `GET /spend/strategy`
(`candystore/spend_report.py`). The orchestrator's gateway `ops/strategy-sweep.py`
consumes the strategy report.

## Ops

Failure pages through `ntfy-alert`. To stop it: `candybar pause llm-spend-sweep`.
To move the clock, edit `schedule` in `../llm-spend-sweep.candybar.toml`, then
`candybar register --update -n llm-spend-sweep`. Do not add a cron entry or a
systemd timer: Candybar is the only scheduler.
