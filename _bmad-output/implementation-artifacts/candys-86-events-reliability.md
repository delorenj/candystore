# CANDYS-86 — explicit `/events` failure boundary + deferred page projection

Implementation date: 2026-11-30. Base: `0c11ba3c1fce44ec839045c6c0151098a10dbafc`
(main at dispatch). Branch: `candys-86-events-reliability`. Worktree:
`/home/delorenj/code/33GOD/candystore/.worktrees/candys-86-events-reliability`.
Source evidence: `_bmad-output/implementation-artifacts/candys-85-pagination-investigation.md`
(retained failures, tracebacks, plan loops, repair recommendation).

**Scope kept:** `candystore/main.py`, `candystore/query.py`, one focused test in
`tests/test_main.py`, this document. `scripts/candys85_repro.py` is untouched and
used as the acceptance gate unchanged. No Plane mutation, no deployment/restart,
no collector/report invocation, no live API/DB probe, no client send, no
credential, no Candybar edit. All execution against owned disposable
`pgvector/pgvector:pg16` containers (random 127.0.0.1 ports, bounded
CPU/memory/PIDs, tmpfs data, `docker rm -f -v` teardown of owned containers
only). No push/merge: parent obtains independent review of the exact candidate.

## AC1 — bounded failure boundary for every `/events` collector

`main.py` `/events` handler (general, not Dev Journal-specific — every bounded
`/events` collector goes through this one route):

- Existing 400s preserved: limit/offset parse, unknown project slug, unknown
  class, unknown lens, and `SearchError` (short `q` term) all still 400.
- `psycopg2.Error` (statement cancellation SQLSTATE 57014, connect refusal,
  any other DB fault) → bounded JSON **503** `{"error": "events query
  unavailable; retry later"}`, before headers. The message names nothing
  internal: no SQL, payload or DSN. Server-side `logger.exception` records the
  exception class for future joins; the public body never echoes it.
- Any other exception from preview/enrichment (e.g. a summarizer fault) →
  bounded JSON **500** `{"error": "events response failed"}`.
- The 200 send itself is wrapped: `json.dumps` runs inside `_send_json` before
  `send_response`, so a serialization fault is still answerable with a 500 —
  unless headers already went out. `Handler.end_headers` sets `_headers_sent`
  and `_send_error_json` refuses to emit a second response after that point
  (client disconnect during the body write is logged, not double-responded).

Focus test `tests/test_main.py::test_http_events_error_boundary`: real handler
on a wire server, `QueryCanceled`/`OperationalError` → 503, `ValueError` → 500,
`_json_default` fault → 500, each asserting status, exactly one `error` key,
nonempty <2048-byte body, and no DSN/SQL/payload canary; then an exact healthy
page (schema/window/total/events) after the faults.

## AC2 — deferred projection: same page, no skipped-row projection work

`query.py:list_events` page SELECT rewritten to select the bounded page's ids
first and join back for the projection:

```sql
SELECT e.id, e.type, ..., {PROJECT_EXPR} AS project, {PROVENANCE_EXPR} AS class
FROM (SELECT id FROM events WHERE <same filters>
      ORDER BY time DESC LIMIT %s OFFSET %s) page
JOIN events e ON e.id = page.id
ORDER BY e.time DESC
```

`id` is the primary key, so the join reproduces exactly the old page: same
filters, same inclusive `>=`/`<=` window, same ORDER/LIMIT/OFFSET semantics,
same response schema, same enrichment (`_fetch_session_dialog` unchanged,
running only on returned page rows). Count query unchanged. No global or
session statement budget was touched; nothing about the 5s deployed
`statement_timeout` was raised to hide the issue.

### Real isolated PostgreSQL plans (disposable PG16 fixture)

Corpus: 80,000 synthetic tool events over two exact UTC day windows
(2026-11-26/27, 40,000 rows/day, strictly increasing times), 1KiB `arguments`
on every row plus a **32KiB high-entropy (1024 distinct md5s) incompressible**
payload on every 20th row — 4,000 rows, verified TOASTed: events heap
124,518,400 B, toast relation 135,176,192 B, total 299,835,392 B. `EXPLAIN
(ANALYZE, BUFFERS, FORMAT JSON)` on both SQL shapes, measured b,c,c,b per case
so neither shape gets a warm-buffer advantage; second run reported. Page
identity (1000 exact ids, exact order) verified equal across both shapes for
every case (`page_identity_all: true`).

| Day / offset | Shape | Exec ms | SubPlan 1 loops | Shared hits | Shared reads |
|---|---|---:|---:|---:|---:|
| 11-26 / 0 | baseline | 1.618 | 1,000 | 2,897 | 0 |
| 11-26 / 0 | candidate | 4.051 | 1,000 | 6,897 | 0 |
| 11-26 / 35,000 | baseline | 286.741 | **36,000** | 104,218 | 0 (7,112 on cold run) |
| 11-26 / 35,000 | candidate | **11.949** | **1,000** | 13,718 | 0 |
| 11-27 / 0 | baseline | 1.932 | 1,000 | 2,895 | 0 |
| 11-27 / 0 | candidate | 3.888 | 1,000 | 6,895 | 0 |
| 11-27 / 33,000 | baseline | 248.133 | **34,000** | 98,427 | 0 (1,792 on cold run) |
| 11-27 / 33,000 | candidate | **12.494** | **1,000** | 13,327 | 0 |

The baseline evaluates the `PROJECT_EXPR` correlated lookup on every row OFFSET
skips (34,000–36,000 loops for a 1,000-row page) and detoasts skipped payloads
to do it; the candidate evaluates it exactly once per returned row. Deep pages
drop ~20× (272–287 ms → 12–14 ms). Honest trade-off recorded: early pages cost
~2 ms more in the candidate (1000-row join + sort). These are isolated-fixture
measurements of the mechanism — not production buffer statistics, a latency
SLA, or proof of the historic production plan, which CANDYS-85 already
documented as unrecovered. Natural deep synthetic pages still do not reproduce
the production 5s timeout by depth alone.

## AC3 — acceptance gate and regressions (disposable PostgreSQL only)

Unchanged gate `scripts/candys85_repro.py --require-http-errors`, real
`main.Handler` on a wire server, owned disposable PG16 fixture, all synthetic
data:

- **Base `0c11ba3` (pre-repair): exit 1**, exactly seven contract failures —
  4 real `QueryCanceled` cancellations (100ms budget + `ACCESS EXCLUSIVE` lock,
  pgcode 57014) and connect refusal should-be-503, preview and serialization
  faults should-be-500; actual status null (remote-close) for all seven.
  Healthy/schema/400 checks passed. Log `candys86-baseline-repair-contract.log`.
- **Candidate: exit 0**, 13/13 wire cases, `contract_failures: []` —
  healthy 200/1000 exact identity+order+window pages at offsets 0/35000
  (11-26) and 0/33000 (11-27); short search stays 400; 4 real cancellations
  503 (0.103–0.104s); connect refusal 503; preview 500; serialization 500;
  healthy-after-cancel 200/1000 in 0.0394s with full identity assertions.
  All error bodies bounded, nonempty, <2048 B, canary-free. Log
  `candys86-candidate-repair-contract.log`.
- The gate's adversarial controls are retained and exercised by the gate
  itself: DSN/SQL/payload canaries carried inside the injected exceptions and
  rejected if they surface anywhere in the public body; post-cancellation
  recovery asserted with exact 1000-id identity/order/window/schema, so empty
  pages or wrong windows cannot pass.
- Full DB-backed suite against a fresh throwaway `candystore_test` on a
  disposable pgvector container: BOTH `CANDYSTORE_TEST_DATABASE_URL` and
  `CANDYS31_TEST_DATABASE_URL` pointed at it, `CANDYSTORE_REQUIRE_DB=1`,
  `DATABASE_URL` quarantined to an `.invalid` host, libpq routing env removed:
  **`mise exec -- python -m pytest tests/` — 282 passed, exit 0** (includes
  `test_http_events_error_boundary`, DB-timeout Postgres proofs, query/project/
  search/timeline regressions). Log `candys86-pytest.log`.
- `mise run lint`: exit 0, All checks passed. `git diff --check`: clean.

## AC4 — handback through parent (reviewed evidence + separate deployment status)

- Reviewed source evidence = this document + candidate commits on branch
  `candys-86-events-reliability`; parent handles independent
  specification/quality review and any landing. **No push, merge, deployment or
  ticket mutation performed here.**
- Deployment status, separately: **nothing deployed.** The running candystore
  app still serves the pre-repair code; no container was restarted and no live
  read was made. Landing and any deploy verification are distinct follow-ups.
- CAND-47 morning-chain acceptance stays with Candybar: the natural healthy
  06:00/06:15/06:30 scheduled-chain report, distribution and mirror evidence
  are NOT closed by these API checks and were not attempted or claimed here.
- No frozen-membership continuation, export or command provenance changes —
  CANDYS-76/74/78 remain untouched and unblocked-by-this-work; this candidate
  changes `main.py`/`query.py` write slots ahead of them, sequencing is
  parent's.

## Checks and retained receipts

Scratch root: `/home/delorenj/.hermes/profiles/candystore-pm/cache/scratch/`.
Essential facts retained above; logs are metadata-only, no event payloads.

| File | SHA-256 |
|---|---|
| `candys86-baseline-repair-contract.log` | `78703dca22dbf152bda15f210dbd68f0498da95619ac9cfe8f322c72e2091cc0` |
| `candys86-candidate-repair-contract.log` | `8f3c5182d9d67af55a149387a1af23944c3b2e16caffc8d43802e3771da45916` |
| `candys86-lint.log` | `37e40cf4b70ced74e810e91ecf80d92b99593ca9a828308015f604f21b140422` |
| `candys86-plan-probe.log` | `45666f6ca082e99348b10e521d3c00d4c549fde99324d7d5b9476a6a05337e9f` |
| `candys86-plan-probe.py` | `ff570cd7e0fa0b237c82cba256333c680fb8c619dfc8568fdf77b980bb69f02c` |
| `candys86-pytest.log` | `dfe0505fe6bb760640156f930031293b35756a9b75911cbaf85cea1e7d868b4f` |
| `candys86-ruff-focused.log` | `10679a8bc7c7688c70a11807b99c8de690605db09da062e1401ad1d4af4802bc` |

Issues encountered (recorded, not hidden as passing checks):

- Background tool shells on this host carry a different `$TMPDIR`
  (`/home/delorenj/.claude/tmp`) than the profile scratch; two gate logs
  landed there and were copied into the profile scratch before hashing. All
  later runs wrote explicit scratch paths.
- First probe iteration used `repeat(md5(i),1024)` for the "32KiB" payload —
  repeated 32-char blocks are highly lz4-compressible, so nothing toasted
  (toast_bytes = 0) and the TOAST claim was unsupported. Corrected to 1,024
  distinct md5s per payload (toast relation 135 MB verified) and reran; the
  corrected run is the one reported above.
- Probe seed overflowed int4 (`i*100000+j` at i=80,000); cast to bigint.
- First suite run failed on the new test itself: mid-test `monkeypatch.undo()`
  reverted the shared `db` fixture's `DATABASE_URL` patch, so the recovery
  request answered 503 and teardown refused to truncate. Rewritten with
  scoped `unittest.mock.patch` context managers; disposable rerun green
  (282 passed). A no-DB rerun of `tests/test_main.py` alone honestly reports
  3 skipped (no test DSN configured, REQUIRE_DB unset).
- `mise run lint` caught an unsorted import block in the new test; fixed and
  lint is green on the candidate.
