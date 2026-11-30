# CANDYS-86 — explicit `/events` failure boundary + deferred page projection

Implementation date: 2026-11-30. Base: `0c11ba3c1fce44ec839045c6c0151098a10dbafc`
(main at dispatch). Branch: `candys-86-events-reliability`. Worktree:
`/home/delorenj/code/33GOD/candystore/.worktrees/candys-86-events-reliability`.
Source evidence: `_bmad-output/implementation-artifacts/candys-85-pagination-investigation.md`
(retained failures, tracebacks, plan loops, repair recommendation).

**Scope kept:** `candystore/main.py`, `candystore/query.py`, focused tests in
`tests/test_main.py` and `tests/test_events_reliability.py`, this document.
`scripts/candys85_repro.py` is untouched and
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
  `send_response`, so a serialization fault is still answerable with a 500.
  After review correction R2, `Handler.flush_headers` marks transmission
  **before** the write attempt. Failure after that point closes the connection
  without retrying; failure before it clears provably-unsent buffered headers
  before the fallback. See the raw-wire proofs below.

Focus test `tests/test_main.py::test_http_events_error_boundary`: real handler
on a wire server, **mocked** `QueryCanceled`/`OperationalError` → 503, `ValueError` → 500,
`_json_default` fault → 500, each asserting status, exactly one `error` key,
nonempty <2048-byte body, and no DSN/SQL/payload canary; then an exact healthy
page (schema/window/total/events) after the faults. Real cancellation proof
comes from the unchanged gate and the registry-lock regression below.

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
- Deployment status, separately: **no deployment performed by this worker.**
  No application container was restarted and no live deployment was inspected;
  this checkout does not establish the running revision. Landing and any deploy
  verification are distinct follow-ups.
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

## Independent-review correction — R1/R2 on `5cce5fb`

The independent review of exact `5cce5fb100750bc75e9965d0e89e91defda76d41`
returned **NOT_READY** for AC1. Its report is retained at
`agents/hermes/pm/runtime/handbacks/candys86-independent-review.md` (ignored,
profile-owned), with executable evidence under profile scratch
`candys86-review-20261130a/`. AC2/AC3 independently passed: 282 suite tests,
13-request gate, leak/recovery mutations, real PG16 TOAST plans and full-response
filter/count/inclusive-boundary/enrichment comparisons. Those historical
results are preserved; this correction does **not** change `query.py` or the
acceptance script. Only the main HTTP boundary, focused tests and this evidence
change from that reviewed candidate. The original universal-boundary claims
above were incomplete at `5cce5fb`; they are not claimed as historical passes.

### R1 — include project registry validation in the DB boundary

`known_project_slugs()` ran before the route's try/except; real connect refusal
or a canceled `projects` lookup escaped without any status line. The route's
existing boundary now encloses registry validation and subsequent preparation
as well as `list_feed`, retaining validation order and the same unknown-slug
400 body/hint. Both project-scoped and unfiltered collectors use the same safe
503 response. No query or timeout change.

New `tests/test_events_reliability.py::test_project_validation_database_failures`
runs over the real handler/raw socket and verified disposable PG16 connection:

- Bound, non-listening owned loopback port → real `OperationalError`; project
  lookup wrapper observes the actual exception. Both unfiltered and project
  requests have exactly one 503, correct Content-Length, exact safe body,
  <2048 wire bytes and no DSN/SQL/host markers.
- Real `LOCK TABLE projects IN ACCESS EXCLUSIVE MODE` plus 100ms statement
  budget → actual `QueryCanceled`, recorded SQLSTATE **57014** at the registry
  lookup, and the same safe single 503. The observer records/rethrows actual
  DB exceptions; it does not synthesize them.
- After release, **entire response equality** against the pre-fault healthy
  project page proves identity/order/window/total/schema/enrichment recovery.
  Unknown project remains 400 with the original hint.

### R2 — distinguish buffered headers from attempted transmission

The old `_headers_sent` flag was set only after `end_headers` returned, missing
failed writes that had already committed bytes. Buffered 200 headers also
survived into an otherwise-valid pre-flush 500 fallback.

`Handler.flush_headers` now marks `_transmission_started` **before** delegating
the buffered header write to stdlib. Once attempted, any send fault closes the
connection and does not call `send_response` again. Before that point, the
fallback discards the provably-unsent `_headers_buffer` and creates only its
500 response. Error-send failure also closes the connection without retry.

Five parameterized tests retain the real handler send implementation, inject
one controlled fault and read/count actual status lines on a raw socket:

| Fault timing | Raw statuses | `send_response` calls | Result |
|---|---|---|---|
| before response creation | `[500]` | `[200, 500]` | safe fallback |
| buffered 200 headers, before flush | `[500]` | `[200, 500]` | stale buffer cleared |
| partial header write (status line sent) | `[200]` | `[200]` | abort, no fallback |
| complete header write then raise | `[200]` | `[200]` | abort, no fallback |
| body write completes then raises | `[200]` | `[200]` | single intact 200 body |

They also assert closed connection state, no fallback 500 in a potentially
committed header buffer, exact Content-Length/JSON for safe fallback/body
control, and no unhandled server exception. These are controlled transport
seams over a real socket, not claims of deterministic OS send failure timing.
The previous mocked `QueryCanceled` unit-test comment is corrected; real
cancellations belong to the gate and registry-lock proof.

### Actual correction checks

All below use explicit profile scratch paths; each disposable container is
bounded (1 CPU/1536MiB/128 PIDs, 1GiB tmpfs), random 127.0.0.1 DB/HTTP ports,
and removed with `docker rm -f -v` in `finally`. Suite runner strips inherited
PG routing and test URLs before imports, quarantines `DATABASE_URL` to
`.invalid`, verifies `vector` availability, and sets **both** test URLs plus
`CANDYSTORE_REQUIRE_DB=1` to its owned `candystore_test`.

| Check | Actual result |
|---|---|
| New regressions, application source still exact `5cce5fb` | **exit 1: 4 failed, 2 passed** (R1 refusal, R2 pre-flush/partial/full header failures; positive controls pass) |
| New focused regressions after correction | **exit 0: 6 passed in 3.39s**, including real registry cancellation/recovery |
| Final full suite `mise exec -- python run_suite.py full` → `python -m pytest tests/ -v` | **exit 0: 288 passed in 32.75s, no skips** |
| `mise run lint` | **exit 0: All checks passed** |
| Unchanged `scripts/candys85_repro.py --require-http-errors` | **exit 0: 13 requests, contract_failures=[]** |
| Reviewer's unchanged `adversarial.py` on corrected source | **exit 0**, R1/R2 diagnostics now correct and all gate-control expectations hold |
| `git diff --check` | exit 0 |

The unchanged reviewer harness produces a single 503 for both
refusal shapes and registry cancellation (213 wire bytes each), project success
200, unknown project/class/lens/limit/short-search400. Pre-response and pre-flush
faults each yield only500 (200 wire bytes); complete header write then raise
only200 (148 bytes); post-header body fault only200. Its safe gate control is
accepted; echoed exception-canary and extra-JSON-field leaks are rejected with
**7 failures each**. Missing-schema, empty, reversed, wrong-window and
missing-field recovery mutations are all rejected, each occurring exactly once
**after four real cancellations**. The new committed partial-header test adds
coverage beyond that unchanged review harness.

Correction scratch root:
`/home/delorenj/.hermes/profiles/candystore-pm/cache/scratch/candys86-correction-20261130/`.
The reviewer script is read unchanged from its original review directory;
its output is newly captured in this correction directory. Full regression
failure logs include synthetic local connection details, not production data.

| Receipt | SHA-256 |
|---|---|
| `run_suite.py` | `3c1604e6282c9cc435229634c27567d42714ba5071e678ff35f96fbb747f646b` |
| `red-pytest.log` | `fc93ebc0af95ea9664c652295587a287bf82849067afc0e0d0245d11c21513fe` |
| `focused-pytest.log` | `b8b193e0942ab23d4f260251c5ef3fea619d628442d6a620ab33cdbb80b1c7e5` |
| `full-pytest.log` | `1dd6e79d7820435f8d47428472a53227ea22f4f5e55a082ec7a28b47347f22b4` |
| `full-wrapper.log` | `dd2771f4a702fce55613d2ab28c88d3fb338c5d81c005fa13703811420fab5c1` |
| `gate.log` | `3614f031deb00e7b0aa9fe850dfdd9f3dfddb4a66667e36310b94c5ca1dbe789` |
| `lint.log` | `eb2c524c555e0dc20d9b7d4d9916df744a08585f566b1d773add8c73f371d8b4` |
| `adversarial.log` | `8eebbc74136879daa9bd3a4087938a0475eec1bfe71b3166c2e67af0f519d23c` |

Correction issues: the first lint run caught two lines over100 chars (one
from indenting the existing provenance error body into the boundary); wrapped
without changing values, then full suite/lint/gate passed on final source.
The unrelated BMAD renderer is absent; parent explicitly directed this scoped
repair under the selected subagent-driven-development workflow, without BMAD
or tooling changes. No tooling repair was attempted.

Next gate: parent's same independent reviewer rechecks the corrected exact
candidate. **No push/merge/ticket mutation/deployment/live probe was performed.**
The earlier unsupported statement about a running pre-repair revision is
withdrawn: no live deployment was inspected, so only "no deployment performed"
is evidenced. Candybar/CAND-47 scheduled report/distribution/mirror acceptance
remains separate and unclaimed.
