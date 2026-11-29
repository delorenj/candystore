# CANDYS-85 — bounded day-window `/events` pagination investigation

Investigation date: 2026-11-29. Candidate base:
`39541717b871efcad9023b14315570439e72834c`.
Branch: `candys-85-pagination-investigation`.

**Outcome:** retained PostgreSQL statements and HTTP-handler tracebacks support
DB statement cancellation escaping the `/events` handler, producing the reported
connection close **before any HTTP response**. This is no longer just a source
lead. The query execution's reason for exceeding its budget (plan, TOAST cost,
lock wait, concurrent load, etc.) remains unmeasured in production. A disposable
fixture proves both the wire failure mechanism and depth-amplified projection
work, not the historical production plan.

**Neighbouring level (`belsky-doctrine`): every bounded day-window `/events`
collector**, not a Dev Journal-specific retry/timeout patch. Investigation only:
no application repair, migration, deployment, collector invocation, report run,
notification, schedule edit or ticket mutation occurred. Parent must independently
review before push/landing and sequence any repair follow-up with CANDYS-76/74/78.

## AC1 — exact retained client requests and server correlation

### Calendar meaning and retained client records

The Nov 27 morning run collected **Nov 26 UTC**; Nov 28 morning collected **Nov 27
UTC**. These are not New York midnight boundaries. The current collector constructs
UTC midnight to next midnight (`dev_activity.py:1086–1089`), and retained error URLs
confirm those exact bounds. Current query `_filters` uses **inclusive** `>=`/`<=`;
changing that contract is not part of this investigation.

Base URL for every retained failed request: `http://127.0.0.1:8683`.
Request shape, no other filters or opt-in count:

```text
GET /events?from=<from>&to=<to>&limit=1000&offset=<offset>
```

Archive root (read-only):
`/home/delorenj/.local/state/delonet-daily-report/archive/2026/11/`.
Each generation below contains `report.json` and `run-manifest.json`.

| Run / report date | Exact from → to | Offset | Run ID / generation | Manifest started → completed (UTC) | Report generated (UTC) |
|---|---|---:|---|---|---|
| Nov27 nightly / Nov26 | `2026-11-26T00:00:00Z` → `2026-11-27T00:00:00Z` | 35000 | `ddr-2026-11-26-9722b2bf` / `2b94e80ec5234b66a2e19a2b0e0dbb47` | Nov27 `11:00:00.377223Z` → `11:01:45.299229Z` | Nov27 `11:02:05.014476Z` |
| Nov27 ensure / Nov26 | same | **23000** | `ddr-2026-11-26-895f7ce3` / `f546418019484bb3b70f8247bbd66061` | Nov27 `11:15:00.826012Z` → `11:16:10.446612Z` | Nov27 `11:16:33.803616Z` |
| Nov28 nightly / Nov27 | `2026-11-27T00:00:00Z` → `2026-11-28T00:00:00Z` | 33000 | `ddr-2026-11-27-81fce094` / `5bf7e6a79829423bbaac9a8f08a9b236` | Nov28 `11:00:00.380733Z` → `11:01:35.630430Z` | Nov28 `11:02:48.224698Z` |
| Nov28 ensure / Nov27 | same | 33000 | `ddr-2026-11-27-15605700` / `545479cc7543404a9de73148b945723d` | Nov28 `11:15:00.416160Z` → `11:16:32.926408Z` | Nov28 `11:17:10.071435Z` |

Every generation records required `dev-activity: failed`, with
`Candystore event history unavailable: cannot reach <exact URL>: Remote end closed connection without response`.
The Nov27 ensure failure is **not** offset35000: reading only `current.json` or
the mutable `artifacts/<date>/sections/dev-activity.json` would lose the original
nightly failure and conflate two runs. Mutable section timestamps retained for
ensure are Nov27 `11:16:08.724400Z` and Nov28 `11:16:31.613342Z`.

Exact client socket-open/request-start timestamps, per-page timing/byte receipts,
and earlier-page payloads were not retained here. Current `fetch_events:420–437`
starts at zero and increments by1000 only after a full page, so those offsets
imply earlier full pages succeeded if the same collector logic ran. This is
source-backed inference, not retained per-page HTTP proof. Current defaults:
50-page budget, 30-second per-request timeout; current operator config explicitly
sets page_size1000 and no timeout override. Historical per-process environment
and collector source revision are not stamped in these artifacts.

Manifest SHA-256, in table order:

```text
4d4d0cf44ee4fe3d517d799a4891eace90c3ae6bed270188edc5269eaa5b00ff
3e8dcde2ffc2bc516d89972cbb2f38e65ea264eaa68f146305ff410aff1194b2
32c6d0311d731258681deb422d1318b130765e7251d34ba9a0952ba198760879
3b6b204a11b0cddea0f70c6e8e8ecb48d4327d558e714f41fa940ab6463b6d2e
```

Upstream intake is independently retrievable, not present at Candybar checkout
main: `git -C /home/delorenj/code/33GOD/candybar show
918a815917fa68dd436caef4e1ac3afe594d8c5f:_bmad-output/implementation-artifacts/cand-47-evidence.md`.
That receipt owns schedule/effects claims; this investigation refines its failure
attribution and adds the distinct23000 ensure failure.

### Retained PostgreSQL + handler evidence

Recovered finite Docker log interval:
`--since 2026-11-27T10:55:00Z --until 2026-11-28T11:30:00Z`, max16MiB per
container, no event payload printed into this document. Full interval was below
cap: app771,532 bytes; DB4,893,726 bytes. Initial `--tail`+historical-window reads
returned empty because tail excluded older lines; **not** proof of absent logs.
The bounded interval without tail recovered the records.

| UTC DB cancellation | PostgreSQL PID | Exact SQL bounds/limit/offset | Handler exception UTC |
|---|---:|---|---|
| Nov27 `11:01:44.122` | 1480938 | Nov26→27; `LIMIT 1000 OFFSET 35000` | `11:01:44.123909751Z` |
| Nov27 `11:16:08.721` | 1486659 | Nov26→27; `LIMIT 1000 OFFSET 23000` | `11:16:08.723928555Z` |
| Nov28 `11:01:34.288` | 2071971 | Nov27→28; `LIMIT 1000 OFFSET 33000` | `11:01:34.289730689Z` |
| Nov28 `11:16:31.612` | 2075353 | Nov27→28; `LIMIT 1000 OFFSET 33000` | `11:16:31.612982026Z` |

Each DB record says `ERROR: canceling statement due to statement timeout`,
followed by the same PID's full parameterized SELECT with `ORDER BY time DESC`.
Each corresponding app traceback says:

```text
main.py:172 do_GET → query.py:611 list_feed → query.py:467 list_events
→ db.py:73 execute
psycopg2.errors.QueryCanceled: canceling statement due to statement timeout
```

Safe exact excerpts (representative nightly records):

```text
2026-11-27T11:01:44.123057364Z ... [1480938] ERROR: canceling statement due to statement timeout
2026-11-27T11:01:44.123100515Z WHERE 1=1 AND time >= '2026-11-26T00:00:00Z' AND time <= '2026-11-27T00:00:00Z'
2026-11-27T11:01:44.123101237Z ORDER BY time DESC
2026-11-27T11:01:44.123101838Z LIMIT 1000 OFFSET 35000
2026-11-28T11:01:34.288600067Z ... [2071971] ERROR: canceling statement due to statement timeout
2026-11-28T11:01:34.288680859Z WHERE 1=1 AND time >= '2026-11-27T00:00:00Z' AND time <= '2026-11-28T00:00:00Z'
2026-11-28T11:01:34.288681601Z ORDER BY time DESC
2026-11-28T11:01:34.288682272Z LIMIT 1000 OFFSET 33000
```

Timestamp+window+limit+offset join all four archive failures to DB cancellations
and handler faults. There is no shared request ID or client-port-to-backend-PID
receipt; this is a strong multi-field temporal correlation, not a cryptographic
per-invocation chain. No production plan/lock/TOAST/CPU sample at those times was
recovered. Contemporary ingest cancellations also occur in retained logs, so do
not describe pressure as ruled out or depth as the only possible cost source.

### Deployment/source attribution

Read-only inspection of running `candystore`:

- Image `sha256:f70171f51be4337b7953260f2371247ee82adf0ababb04c8f97b8df3a977cc4c`;
  created Nov26 `13:32:04.008499084Z`, started `13:32:15.412578554Z`; mounts none;
  restart_count0, OOMKilledfalse. Compose owner `33god-platform`, no Git revision
  image label. These facts do not prove no historic pressure.
- Current container source bytes equal repo base for `main.py` and `query.py`;
  `db.py` equals commit `ef9852b17f3b038231b67c8100aaf0744028b9d2`, **not** base
  main (which has the newer received-at-index integration). No deployment claimed.
- SHA-256: main `6e9c6ce5e81c1a95d59cd44ffad9916257467f844cd30ebad06a770eaf03b928`;
  query `bf013382d821bd8e4e9118ff34f4cc6fb5298275a3468eab2d1abfc70fefbf05`;
  deployed db `2a2ce664c074458abc3f9b17e9dc339a393e801b37860609dbf2cf2e67553aa0`.
- Container has no timeout environment override or DSN timeout/options override;
  deployed source defaults: connection3s / statement5000ms. No DB connection was
  opened by this inspection. These are present runtime facts, not historical
  process-environment receipts.

## AC1/2 — strictly bounded current live comparison (ledger closed)

**Exactly two live `/events` requests total. No retry, no pagination walk, no
production SQL/EXPLAIN.** After the first failure all further live pages were
stopped. Nov27 window offset0 and33000 were **not attempted**; do not fill this
with fabricated success/failure. Its historical join above and disposable cases
below are separate evidence.

Per-attempt limits:12s total wall deadline (signal-enforced),8s socket timeout,
16,777,216 body bytes; ledger intent fsynced before connecting. Only JSON metadata,
count, bytes and digest retained; event bodies discarded. Stop on any fault or
memory full-stall avg10≥1% / MemAvailable<8GiB. At both attempts memory PSI full
avg10=.02%, available RAM≈72.6GiB before probes; app≈617MiB, DB≈307MiB;
load averages9.28/13.16/14.57 on32 logical CPUs. This is a preflight sample, not
historic or continuous pressure exclusion.

Both requests use `Accept: application/json` and
`User-Agent: candys85-bounded-investigation`.

| Start → end UTC Nov29 | Exact request | Actual outcome |
|---|---|---|
| `10:53:23.413206Z` → `10:53:23.892261Z` | `http://127.0.0.1:8683/events?from=2026-11-26T00:00:00Z&to=2026-11-27T00:00:00Z&limit=1000&offset=0` | HTTP200;1000 events;7,410,865 bytes;0.4763s; echoed exact window/limit/offset |
| `10:53:23.892511Z` → `10:53:28.900926Z` | same URL except `offset=35000` | `RemoteDisconnected: Remote end closed connection without response`;5.0057s; no HTTP status/body |

Successful body SHA-256:
`6f2f047af0b4d82013f0bbd8e411fa001b74b54120b0a329d94006658302876c`.
Failing query: DB PID2869909 cancellation at`10:53:28.899`, exact same bounds and
`LIMIT 1000 OFFSET 35000`; app same traceback at`10:53:28.900595704Z`.
This separately proves current early success and deep cancellation on that window,
without asserting whole-service outage or a failure threshold.

## AC2 — supported mechanism versus bounded uncertainty

| Failure layer | What is supported |
|---|---|
| DB cancellation | Historical same-PID SQL+ERROR and matching handler traceback; current exact-depth reproduction at5.0057s. Five-second default consistent with runtime/source. |
| HTTP handler | `/events` catches only SearchError; psycopg errors escape `list_feed`. ThreadingHTTPServer closes the socket on unhandled exception without an application HTTP error response. |
| Preview/payload serialization | Historical/current failures happen at `cur.execute`, before fetch/preview/`_send_json`; not the observed failure stage. Serialization can independently cause the same client symptom (fixture), so symptom alone was insufficient. |
| Transport | Client remote-close is a consequence supported by DB+app correlation, not evidence of an independent proxy/network failure. Loopback route; no proxy failure receipt found. |
| Pressure / exact expensive operator | Not attributed. No historic plan, lock waits or resource time series joined. Current low-memory-stall preflight doesn't exclude transient/historical contention. |
| Offset cost | Isolated real plans show projection subplan evaluated on skipped rows; plausible amplifier, **not** proof of production plan or full cost breakdown.35000 is not a hard maximum: ensure failed at23000. |

Source details at candidate base: query.py:437–447 clamps limit to1000 but not
offset, selects actor/data/raw plus project/class expressions and orders by time
only. Optional dialog enrichment follows the page SELECT; observed failures are
in that SELECT, not dialog lookup. HTTP main.py:194–200 catches SearchError400 and
otherwise sends200 only after the query returns. `_send_json:421–427` serializes
before sending status, so serialization exceptions also need an explicit response
boundary. Do not relax DB budgets or call `candystore_reachable=False` proof that
the entire server was unavailable.

## AC2/3 — executable isolated reproduction and future repair gate

Owned script: `scripts/candys85_repro.py`. Requires existing Docker PG16 image,
psycopg2 and Python through mise. No externally supplied DSN accepted. Every run
creates its own named container and random127.0.0.1 DB+HTTP ports, synthetic
`candys85_test`, clears inherited libpq routing, quarantines DATABASE_URL before
imports, calls real `main.Handler` without application startup or migration runner,
seeds the base schema only in its owned DB, and removes its
container in `finally`. PG data is1GiB tmpfs; container1 CPU/1536MiB/100 PIDs;
no production snapshot, credentials, network/clock mutation or shared DB.

Fixture:80,000 synthetic tool rows,40,000 per exact UTC day window,1KiB arguments,
time index and real project lookup tables. Strictly increasing timestamps avoid
claiming a new equal-time tie-break contract. Successful pages assert exact1000
IDs/order, echoed window/offset/limit, no count, JSON/Content-Length/body cap.

```bash
mise exec -- python scripts/candys85_repro.py
# exit 0: characterizes baseline defects, NOT repair acceptance
mise exec -- python scripts/candys85_repro.py --require-http-errors
# baseline exit 1: explicit desired HTTP behavior is still missing
```

Original candidate `30ebaad` characterization (retained receipt; gate coverage
corrected by the independent-review follow-up below): **13 wire cases**, exit 0:

- Nov26 offsets 0/35000 and Nov27 offsets 0/33000 all HTTP 200, 1000 rows each;
  respectively 0.0320/0.2545/0.0327/0.2457s. This healthy synthetic corpus does
  **not** reproduce production's natural 5s timeout by depth alone.
- Same four window/depth cases with a real fixture `ACCESS EXCLUSIVE` lock and
  100ms DB budget all produce real SQLSTATE 57014 `QueryCanceled` and wire
  `RemoteDisconnected` in 0.1023–0.1031s. Lock is deliberate fault injection, not
  claimed as historic cause; no cancellation exception is mocked.
- After rollback/release, early page returns HTTP 200. The original recovery
  assertion checked status only; review F2 and its correction are recorded below.
- DB connection-refused, injected preview ValueError and injected circular JSON
  serialization each independently yield remote-close on baseline. Only the last
  two use Python fault injection; neither is asserted as a historical payload bug.
- Short search still HTTP 400 (not misclassified as server error).

Isolated-only `EXPLAIN (ANALYZE, BUFFERS)` of captured real `list_events` SQL:

| Synthetic day / offset | Execution ms | Project SubPlan1 loops | Shared hits |
|---|---:|---:|---:|
| Nov26 / 0 | 0.993 | 1000 | 2207 |
| Nov26 / 35000 | 234.474 | 36000 | 79378 |
| Nov27 / 0 | 1.084 | 1000 | 2205 |
| Nov27 / 33000 | 232.755 | 34000 | 74967 |

All four had zero shared reads; other COALESCE project subplans had 0 loops.
These measurements demonstrate wasted pre-limit projection work on this fixture,
not production buffer statistics, a latency SLA or a validated replacement query.

Future repair mode actually returned exit 1 with **seven** failures: four canceled
pages and connect refusal should return 503 JSON with a bounded nonempty `error`;
preview and serialization faults should return 500 JSON. Healthy/schema 400 checks
still passed. That is an executable red acceptance recommendation, **not** a
silently skipped test or an implemented error wrapper.

## AC3 — bounded repair recommendation, not implementation

Parent should file and sequence a Candystore follow-up for **bounded day-window
read reliability**, before any edits to application main/query:

1. **Explicit failure boundary for every `/events` collector:** preserve400 input
   errors; catch DB cancellation/connect failures as bounded503 JSON without SQL,
   payload or DSN leakage, and unexpected preview/serialization faults as bounded
   500 JSON, before headers. Log safe window/limit/offset/error-class metadata
   (not event bodies), with request identity for future joins. Reuse the existing
   context route's DB-failure pattern where appropriate. Account separately for
   client disconnect after headers; don't try to emit a second response.
2. **Reduce deep-page work, do not raise global timeout:** evaluate selecting the
   bounded page's IDs/times before expensive project/class/raw projection, or
   equivalent semantics-preserving query arrangement. Compare actual plans only
   on disposable realistic JSONB fixtures; confirm page identities, filters,
   inclusive boundaries, enrichment and response schema. Consider1KiB and larger
   TOASTed/incompressible payload distributions and absent/present project lookup
   signals before attributing improvement. This candidate has not implemented or
   benchmarked a replacement. If a different continuation/export contract is
   needed, move it to its owner rather than expanding this ticket.
3. **Promote repair mode into the repair gate:** all13 wire cases must pass with
   four real cancellations+connection refusal503 and two unexpected faults500;
   keep1000-row early/deep day-window success,400 behavior, bounded budgets and
   exact post-cancellation page identity/order/window/schema. Public errors must
   exclude synthetic fault DSN/SQL/payload canaries across the full JSON body;
   verify the gate rejects leak and damaged-recovery controls, not just statuses.
   Add the source owners' full DB-backed suite against
   a fresh throwaway DB. Unit-mocked QueryCanceled alone is insufficient.
4. **No collector-specific workaround:** any later client change belongs to the
   delonet-daily-report owner and must preserve failed/partial coverage honestly;
   retries cannot claim a whole-day snapshot or mask full-page/max-pages cuts.
   No unbounded request timeout, silent shrinking range or manual catch-up run.

Ownership/sequencing supplied by parent (no ticket mutations here):
CANDYS-76 owns main/query history exact provenance and is blocked BB44/PX30;
CANDYS-74 frozen collection is blocked by76; CANDYS-78 export overlaps main/query.
Align the follow-up's write slots and contract before repair. Do **not** implement
74's frozen continuation contract inside this reliability investigation.

## AC4 — handback to Candybar through parent

Return this reviewed candidate and exact corrected failure inventory to
`candybar-pm`. Candystore owns the API failure boundary/query reliability follow-up;
collector owner owns any explicitly agreed client handling. Candybar retains
**CAND-47 natural healthy06:00/06:15/06:30 scheduled-chain acceptance**, report date
and generation joins, distribution receipts, remote mirror readback and reconcile
signature. A successful API page, synthetic repro or terminal schedule receipt is
**not** morning-chain acceptance. This worker made no report, collector or client
send and did not inspect/claim today's naturally running chain as acceptance.

## Checks, retained receipts and limitations

- `mise exec -- python scripts/candys85_repro.py`: exit0,13 cases; fixture removed.
- Same with`--require-http-errors`: actual exit1, seven baseline HTTP defects;
  shell asserted this expected nonzero result rather than presenting it as green.
- `mise exec -- ruff check scripts/candys85_repro.py`: exit0, All checks passed.
- `mise run lint`: exit0, All checks passed (candystore/ + tests/).
- Targeted existing pure tests with DATABASE_URL quarantined and both test DSNs
  empty: `mise exec -- python -m pytest tests/test_db_timeouts.py
  tests/test_window.py tests/test_collapse.py -q`: exit0, **37 passed in2.10s**.
  No broad production DB tests. Full repository suite not run for this doc/script
  investigation; executable fixture is independently isolated from conftest.
- `git diff --check`: exit0. Only this new doc and named script are owned/staged.
  Shared main remains on3954171; unrelated bloodbank-events.jsonl diff hash before
  and after investigation:
  `e935d65c40e716c355c64bffa2f5457fc7c1ef5d26f1b04bd22e0d0c4f11cb55`.

Profile scratch root:
`/home/delorenj/.hermes/profiles/candystore-pm/cache/scratch/`.
Scratch files are ephemeral; essential safe facts are retained above, no archive
or event payload copied into Git. Receipts:

| File | SHA-256 |
|---|---|
| `candys85-candystore-interval.log` | `899587b05e264abc00948413a784b2e2dab043f994c3c3dcd0ddc32f4b720799` |
| `candys85-candystore-postgres-interval.log` | `ef17c08c29ea87196f8ca3a0ec7073dc407fffb5937225bae2d7f1127e44bef3` |
| `candys85-correlated-safe-evidence.json` | `f6d762a6f4a8e0a1ff1835c0bc727b1eb711d73b176ff860ce9d01d46c6228ab` |
| `candys85-live-ledger.jsonl` | `f1735ef0322ae8d98ebea40fbc86afec2c5acc67a0e34ee81d8778d8c9c50a69` |
| `candys85-live-server.log` | `77d65087264fb2cce615cd2338eb8dc5ef19c17757a5fd9706f4828d47c96f88` |
| `candys85-live-db.log` | `b179caa6cc654c1ef63f9543287995482a5256909ef66b86c7d87e15bc86c909` |
| `candys85-repro-characterization-final.log` | `3e87402dc628b7ab5c02fcc4a344e94c07ebbf463efb578ecbd8f40e4e24db7d` |
| `candys85-repro-repair-contract-final.log` | `e6d8ebc7fc981615032861b8573e22c39b47f27e41c5fd839373fb89db788295` |

Issues during investigation (not hidden as passing checks):

- Daily-report skill loader quarantined its content; read the trusted repo skill
  directly as permitted by loader guidance, did not unquarantine/edit it.
- First fixture identity assertion exposed inclusive next-midnight overlap in
  the synthetic generator; moved fixture times one second inside each day, not
  application semantics. A384MiB tmpfs trial was too small (DiskFull); final1GiB
  tmpfs rerun passed. All fixture containers removed, no live data affected.
- An initial targeted pytest command named nonexistent`test_fold.py` (exit4,
  no tests); corrected discovered`test_collapse.py`, then37 actual passes.
- Early pre-tmpfs script iterations used Docker anonymous volumes and removed
  containers without`-v`; dangling-volume candidates could not be conclusively
  joined back after removal (Docker retained events empty). No broad volume prune
  or deletion of ambiguous volumes performed. Final script uses tmpfs plus
  `docker rm -f -v`; no final fixture container remains. Possible earlier
  disposable-volume residue is not production data loss or a live failure cause.
- No push/merge pending parent independent review. No ticket state changed.

## Independent-review correction — F1/F2 on `30ebaad`

Parent review marked the original candidate **NOT_READY** for two confirmed
false-green test-gate defects. This follow-up changes only this document and
`scripts/candys85_repro.py`; historical conclusions and the closed live ledger
are unchanged. No application repair or additional live request was made.

- **F1 (original lines 211–216): unsafe error content accepted.** The old gate
  accepted the right status and any bounded nonempty error, even if it exposed a
  synthetic DSN, SQL or payload. Preview and serializer fault injection now carry
  named synthetic DSN/SQL/payload canaries. The serializer fault is raised from
  `_json_default` during the real `_send_json` serialization path, replacing the
  circular-object fault so the exception itself can contain canaries. The gate
  keeps expected 503/500, nonempty string `error` and <2048-character JSON checks,
  and rejects canaries/DSN/SQL markers anywhere in the public JSON body, including
  extra fields. Failure logs contain a boolean, not the sensitive response text.
  This is a canary/raw-marker regression assertion, not a universal information-
  leakage detector or an application security repair.
- **F2 (original lines 252–254): status-only recovery accepted.** Extracted
  `assert_healthy_page` and invoke it through every expected HTTP 200 check,
  including `healthy-after-cancel`. It checks the full exact from/to window,
  limit, offset, required null total, 1000-event array, unique IDs and exact
  identities/order. Recovery can no longer pass with an empty page or missing
  schema. The original timing/plan receipts above remain original-run evidence,
  not proof those missing assertions existed in `30ebaad`.

### Corrected execution and gate mutation controls

All runs use the script's owned disposable PG16/tmpfs + real HTTP handler. The
mutation runner patches boundaries only in memory, never application source.
It adapts the reviewer's leak and malformed-recovery controls and adds independent
canary and schema/order controls. The original reviewer file was **read only**:
`candys85-review-gate-mutations.py`, SHA-256
`6e2b0cc85cb4b2ed03d3acf86c6357c79d143497afcc7da22ad33603cdfea1f3`.

Commands from this worktree (scratch root as recorded above):

```bash
mise exec -- python scripts/candys85_repro.py
mise exec -- python scripts/candys85_repro.py --require-http-errors
mise exec -- python "$TMPDIR/candys85-fix-gate-controls.py"
```

| Corrected run/control | Actual result |
|---|---|
| Unrepaired characterization | exit 0; all 13 cases; exact recovery 1000 IDs/schema checked |
| Unrepaired `--require-http-errors` | expected exit 1; exactly seven baseline missing HTTP responses |
| Safe bounded boundary (positive) | gate exit 0; 13 cases; all seven errors safely mapped; both injected canary faults encountered |
| Original review DSN/SQL/payload leak | gate exit 1; seven rejected responses despite correct statuses and bounded JSON |
| Echo only actual injected exception messages | gate exit 1; exactly two rejected canary-bearing faults |
| Synthetic DSN in extra JSON field | gate exit 1; seven rejected responses |
| Synthetic SQL in extra JSON field | gate exit 1; seven rejected responses |
| Synthetic payload in extra JSON field | gate exit 1; seven rejected responses |
| First post-cancel HTTP 200 `{"events": []}` | rejected with AssertionError after four real cancellations |
| First post-cancel full schema but empty events | rejected with AssertionError |
| First post-cancel reversed event order | rejected with AssertionError |
| First post-cancel wrong day window | rejected with AssertionError |
| First post-cancel missing `total` | rejected with KeyError (required schema absent) |

Control runner actual exit 0 means **all 11 expectations held**, not that unsafe
boundaries passed: one positive control, five rejected error-leak controls and
five rejected recovery controls. A separate result check verified exact failure
counts, not just each runner's process exit. Corrected characterization early/deep
pages remained 200/1000; recovery was 200/1000 in 0.0295s. Natural deep synthetic
pages still do not reproduce a production five-second timeout by depth alone.

Additional actual checks: `mise run lint` and dedicated script Ruff both exit 0,
All checks passed; quarantined targeted pytest command above **37 passed in
2.11s**; `git diff --check` clean. All new fixture containers removed. No full
repository suite or production query was run. No skills were written in this
follow-up.

Correction receipts (profile scratch, original receipts above preserved):

| File | SHA-256 |
|---|---|
| `candys85-fix-characterization.log` | `1d91766385529a81fddaab7076ec9f8f1dcf0bfa0b7af01cac95b99bae15444f` |
| `candys85-fix-repair-contract.log` | `0d26403a818f7feb54201960386306faf2d6b68850bff093287357a81f12f138` |
| `candys85-fix-gate-controls.py` | `821c8d7bd93ccf18d2bb28bf95c84884d0bb69da06329040cd9d4a146d44d3d8` |
| `candys85-fix-gate-controls.log` | `628524c8918c4c5d71f9a46891179455c23e22618d9501a5b7d785fbd5ad4d54` |
| `candys85-fix-targeted-pytest.log` | `3dc2ad199477640cc47d458568c387a6de9fd71bb7670364c57e9a98dee3cb3d` |
| `candys85-fix-script.diff` | `08cef6d0d7dc5163a201d1e258a95622449e83d5de61a92f6eeaa227140c4f5a` |

Exact script patch for this follow-up is reproducible with
`git diff 30ebaadc0327759db0e51949c8bb6abeeb44ede0 HEAD -- scripts/candys85_repro.py`
after the owned-path commit. Parent independent review remains the next gate;
no push, merge, ticket mutation or scheduled-chain acceptance is claimed.
