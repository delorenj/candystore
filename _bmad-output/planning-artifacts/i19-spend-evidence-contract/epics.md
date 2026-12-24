---
status: draft
stepsCompleted: [1, 2, 3, 4]
planningStatus: reconciled
readiness: Krebs r3 settled; conservative spend source implementation proceeds; named integration holds remain
updated: 2026-12-24
author: candystore-pm
workflow: bmad-create-epics-and-stories
workflowMode: unattended reconciliation under explicit kickoff authority
inputDocuments:
  - /home/delorenj/code/33GOD/_bmad-output/planning-artifacts/prds/prd-33GOD-2026-12-20/prd.md
  - /home/delorenj/code/33GOD/_bmad-output/planning-artifacts/prds/prd-33GOD-2026-12-20/addendum.md
  - /home/delorenj/code/33GOD/_bmad-output/planning-artifacts/architecture/architecture-i19-value-evidence-2026-12-20/ARCHITECTURE-SPINE.md
  - docs/evidence/CANDYS-91-agent-lake/report.md
  - contract-r1.md
  - contract-r2.md
  - peer-dispositions.md
  - gateway-r2-work.md
epic: CANDYS-92
---

# CandyStore — trustworthy spend and source-linked evidence

## Working amendment — 2026-12-23

The desk settled `krebs-i19-authority/3` and `krebs-i19-authority/3-vectors/1` by operator direction. The committed [Candystore r3 answer](krebs-r3-answer.md) maps the three CANDYS-94 items to §8 and governs wherever older planning text below still calls the concrete Krebs terms missing. No re-approval round is needed. CANDYS-94 closes as the consumed Krebs-contract disposition, not as producer certification or passing runtime tests.

CANDYS-95 builds the retained usage foundation now; CANDYS-96 follows its existing prerequisite for binding/coherent attribution. Both pin `(workspace_key, incarnation, revision)` with usage and attribution revisions; CANDYS-96 consumes `bloodbank.ticket.binding.recorded`. V23–V25 are required executable obligations. A missing actual interface/schema or uncertified source remains pending/unknown, never guessed. Exact gateway/exporter admission, native proof, grades/formulas, snapshot/receipt and provider/original-command holds remain with the existing affected stories and named owners in the answer; CANDYS-94 is no longer their blanket approval gate. Only Krebs starts implementation. The historical local offers/peer packets remain unpublished and unchanged.

The existing epics document already landed in the earlier planning commit. This amendment and the additive public answer supersede this document's old planning-turn-only instruction at its end; they do not authorise publication of held historical packets, deployment or runtime changes.

## Report consumer amendment — 2026-12-24

CANDYS-97 accepts [bounded report-consumer contract preparation r1](report-consumer-preparation-r1.md) for Grolf 33GOD-209 and Holocene's queue. It pins typed semantic slots, original-completion-plus-24-hour behavior, retained evidence, source-order/current/conflict recovery and provisional/weighting rules; it does **not** allocate a Bloodbank type, accept a ready wire mapping or claim a live projection. Bloodbank's existing BB-112 report-allocation request must return the exact schema/field/source mapping, and Pilot PX-59 must supply its actual completion overlay. Reuse those owner turns; no new story, worker, store or clock. CANDYS-96, report/grade authority and all named integration holds remain; bounded preparation is not blocked on another r3 approval. The r3 amendment above remains in force. Bloodbank subsequently delivered `bb-i19-value-report/1`; the additive [exact allocation response](report-allocation-response-r1.md) maps its actual fields and accepts the compatible subset, with C97-RP1 current-disposition/grade semantics and C97-RP2 original-byte equality requiring bounded owner disposition. The earlier absence-of-allocation statement is historical, not a reason to ignore the delivered offer. No complete wire compatibility or runtime proof is claimed.

## Overview

Fix the I-19/I-20 join for Candystore; make the same request-accounting and evidence seam serve every participating 33GOD-workspace provenance tree. This is the component planning reconciliation requested by the I-19 desk, not implementation or a request for another operator approval. The final PRD and architecture govern; the board owns execution status.

Reuse **CANDYS-92** as the single component epic, **CANDYS-94** as its exact affected-owner contract gate, **CANDYS-91** for the already reviewed historical metadata audit and **CANDYS-93** for the already reviewed source-map/case checkpoint. Do not recreate those deliverables or redispatch their workers. CANDYS-74/78 retain continuation/export ownership, and CANDYS-76 retains original-command history ownership.

The prior plan's logical usage, binding, snapshot and receipt stories hold. Reconciliation adds explicit ticket/effort mapping, replaces the overbroad combined value story with three independently reviewable capabilities, and separates **local timeline preparation** from the shared snapshot implementation gate. No new recorder, authority service, accounting store, collector or clock is proposed here.

The kickoff authorizes landing this component plan and ordinary reviewed source work. It does not publish the separately held architecture, immutable peer packets or private audit inputs. Existing provider, access, migration and human holds remain intact. Shared implementation still requires the exact applicable producer/consumer agreement; its executable tests must run before implementation acceptance. Source landing, deployment and verified runtime results remain different claims.

## Requirements Inventory

### Functional Requirements

- **FR-4/5/12:** one per-tree spend overlay keyed by verified workspace/native issue ID; direct node and unique-descendant subtree tokens/USD over a selected window; coherent lineage cut; explicit freshness, per-measure unknowns and old-report reproducibility. Pilot owns composition and the 200-node p95 200 ms budget, with Krebs's structural read target 10 ms; Candystore measures its contribution rather than promising untested integrated latency.
- **FR-11/19–21:** proven request/dispatch and native-session attribution; effective binding is explicit, heuristics remain inferred; late first-turn and verified pre-existing-child provisional repair; protected independently explicit requests/children; next-actual-turn corrections; unsupported/conflicting identities unknown. Binding/intake authority and per-harness proof remain upstream.
- **FR-13:** operator-only integer 1–5 grades on development-complete human roots; retained revisions and reopened-root grade; value never gates lifecycle.
- **FR-14:** ungraded development-complete queue data, completion age, rolled-up effort/subtree spend, report and explicit dismissal; Holocene owns UI and grade action. No automatic expiry.
- **FR-15:** separately revised Grolf report, evidence, estimate-honesty finding and cross-project effects; due within 24 hours or expose missing reason. Grolf owns authorship/trigger, not Candystore.
- **FR-16:** report-only provisional/no hindsight value; grade-only equals grade; otherwise 2/3 latest operator plus 1/3 latest Grolf; show both and flag difference >=2. Never reinterpret effort as value.
- **FR-17/A6:** versioned effort/request inputs for successful-request proportional credit, failure/cancelled-without-Done/rework costs without credit, cost counted once, zero/missing dispositions and whole-role fallback when any arm has fewer than proposed ten scored tickets. Gateway owns scorer and its runtime sweep; sweep never reads value.
- **FR-18:** root value, explicit-only value-per-dollar, effort, spend/mode/strategy split and revisioned report data; >=60% explicit subtree USD for mode membership, otherwise mixed; distinct graded/ungraded populations and contributing-root sets/counts; fewer than five graded roots insufficient; no root-value apportionment or automatic mode/budget switch. Monthly execution belongs to its existing owner, not a new clock.
- **I-20:** independent bounded historical metadata audit and source-linked timeline preparation; canonical structured-envelope snapshots with frozen membership/source coordinates and honest byte/sanitization gaps; only independently verified outcome claims require accepted identity/attribution, reproducible snapshot and claim-specific receipt. Many-to-many evidence never changes lineage or multiplies spend. Optional evaluation is not included.
- **FR-1–3/6–10 dependencies only:** Krebs owns provenance/lineage/binding/start authority; Pilot owns provider operations/estimates and presentation. Consume fresh eligibility, revisions, aliases/tombstones and own-work effort without duplicating their authority. Historical runs are never adopted into new provenance trees.

### NonFunctional Requirements

1. Project one logical request once, distinguishing request, observation, attempt and envelope delivery; retain input/revision history so replay and correction cannot inflate totals.
2. Retain report window, membership/ingestion boundary, mapping/usage/attribution/binding/child/lineage/value revisions as applicable, projection/export version, freshness and coverage. Retention/expiration must be owner-pinned; no invented horizon or silently mutable old descriptor.
3. Bounded indexed reads from the existing spend/read models; no full-history events scan for reports. DB tests use disposable PostgreSQL, never the live database; fixture integrations use isolated boards/state, never production Redis flushes.
4. Unknown is not zero or failure; inferred is not explicit; source observation, agreed specification, executed fixture test, landed source and deployed proof remain separate.
5. No paid evaluator, vendor/raw-history upload, new capture hook or additional recurring scheduler in this scope.

### Additional Requirements

AD-1/3/5–9 apply. Qualified ticket IDs and logical-request namespaces are authoritative, display refs/epics are not. Reparent changes ancestors, not worked-node attribution; multi-root composition must observe one complete pre/post cut or return pending/unknown. Candystore retains/project facts; it does not issue lineage versions, native turn order, source incarnation or operator authentication. Canonical fact names and schemas are Bloodbank-owned; candidate DTOs are not deployed APIs.

Current r1/r2 offers and peer dispositions remain immutable/local inputs. Do not rewrite an already accepted revision or infer concrete acceptance from semantic agreement. Gateway's pending observation-kind/incarnation amendments need a separately named accepted supplement if normative text changes. Current semantic accepts for Pilot and Krebs do not certify exporter admission, native proof, concrete route mapping, snapshot serialization or authenticated grade writes.

No starter template, new runtime technology or broad up-front schema work is needed. Add entities only within the story that uses them.

### UX Design Requirements

No Candystore UI is introduced. Stable machine-readable overlays and explicit coverage/freshness feed Pilot/Holocene. Source-linked timeline display/replay remains Waybill/Holocene-owned; local examples specify data semantics, not another product UI.

### FR Coverage Map

| Requirement | Stories |
| --- | --- |
| Source grounding and compatibility examples | 1.1 / CANDYS-93 |
| AD-1/3/5–9 exact affected-owner agreements | 1.2 / CANDYS-94 |
| FR-11/12 retained logical contributions and corrections | 1.3 / CANDYS-95 |
| FR-4/5/11/12/19–21 binding, direct/subtree overlays | 1.4 / CANDYS-96 |
| FR-13–16 grades, reports and queue projection | 1.5 / CANDYS-97 |
| FR-17/A6 effort and sweep inputs | 1.6 / CANDYS-100 |
| FR-18 return/mode/strategy report data | 1.7 / CANDYS-101 |
| I-20 independent audit and timeline preparation | existing CANDYS-91; 1.8 / CANDYS-102 |
| AD-8/I-20 frozen structured snapshots | 1.9 / CANDYS-98; existing CANDYS-74/78 engine |
| AD-8/I-20 independently receipted outcomes | 1.10 / CANDYS-99 |

## Epic List

### Epic 1: Trust ticket spend and inspect the evidence behind outcomes — CANDYS-92

Agents and the operator can reproduce what a ticket actually spent, distinguish effort from after-use value, and inspect source-linked evidence without inferring success or counting a request twice. Covers Candystore's FR-4/5/11–18/21 contributions and the shared I-20 evidence projection. Root coordination outcomes are [33GOD-193](https://plane.delo.sh/33god/browse/33GOD-193/) and [33GOD-194](https://plane.delo.sh/33god/browse/33GOD-194/). Neither consumer UI nor fleet cutover is implied.

One epic minimizes overlapping spend/read-model churn. Stories are bounded to one capability per worker and ordered around existing-source reuse. The independent evidence branch does not wait for value/reporting/fleet rollout.

### Ticket and own-work effort map

This table maps scope, not execution status; read the linked board for status. Installed `px estimate` rejects numeric points (`bad_size` on a dry-run of 5). Until Pilot's FR-8 migration lands, use its native sizes with the PRD's exact compatibility conversion and retain the intended Fibonacci points in descriptions/comments. Do not change the board's estimate scheme or silently treat t-shirt labels as value.

| Story | Ticket | Points | Native compatibility size | Kind / prerequisite |
| --- | --- | ---: | --- | --- |
| Existing audit | [CANDYS-91](https://plane.delo.sh/33god/browse/CANDYS-91/) | 5 | L | Local historical audit; reuse result |
| 1.1 source map | [CANDYS-93](https://plane.delo.sh/33god/browse/CANDYS-93/) | 3 | M | Local documentation; reuse checkpoint |
| 1.2 contract | [CANDYS-94](https://plane.delo.sh/33god/browse/CANDYS-94/) | 5 | L | PM agreement; affected-owner terms |
| 1.3 request ledger | [CANDYS-95](https://plane.delo.sh/33god/browse/CANDYS-95/) | 8 | XL | Shared; CANDYS-94 |
| 1.4 binding/totals | [CANDYS-96](https://plane.delo.sh/33god/browse/CANDYS-96/) | 8 | XL | Shared; CANDYS-94, CANDYS-95 |
| 1.5 grades/queue | [CANDYS-97](https://plane.delo.sh/33god/browse/CANDYS-97/) | 5 | L | Shared; CANDYS-94, CANDYS-96 |
| 1.6 sweep inputs | [CANDYS-100](https://plane.delo.sh/33god/browse/CANDYS-100/) | 5 | L | Shared; CANDYS-94, CANDYS-96 |
| 1.7 return data | [CANDYS-101](https://plane.delo.sh/33god/browse/CANDYS-101/) | 5 | L | Shared; CANDYS-94, CANDYS-97 |
| 1.8 timeline preparation | [CANDYS-102](https://plane.delo.sh/33god/browse/CANDYS-102/) | 3 | M | Local documentation; retained audit only |
| 1.9 snapshot | [CANDYS-98](https://plane.delo.sh/33god/browse/CANDYS-98/) | 5 | L | Shared; CANDYS-94; reuse CANDYS-74/78 |
| 1.10 receipts | [CANDYS-99](https://plane.delo.sh/33god/browse/CANDYS-99/) | 5 | L | Shared; CANDYS-94, CANDYS-96, CANDYS-98 |

CANDYS-95 and CANDYS-96 proceed against the settled r3 contract and the working amendment above, in dependency order. The old blanket CANDYS-94 approval prerequisite is retired. Other shared stories retain their exact story-specific admission/integration holds until their own evidence resolves them; closing CANDYS-94 is not their completion or certification. Local documentation enters Todo without a peer-agreement hold; Krebs alone starts implementation. Do not requeue completed local work to create apparent movement.

## Epic 1: Trust ticket spend and inspect the evidence behind outcomes

### Story 1.1: Freeze the legacy spend source map and compatibility case specification — CANDYS-93

As a component owner, I want a checked map of current source fields and expected examples, so that independent preparation does not depend on coding an unaccepted interface.

**Acceptance Criteria:**

1. **Given** pinned sources, **when** preparing the map, **then** cite usage/event/request fallbacks, current mutable upsert, session/root heuristics, late-arrival horizon, legacy size/value and missing-cost behavior, **and** distinguish source observation from runtime proof.
2. **Given** the exact offered contract, **when** writing proposed examples, **then** cover replay, divergent corrections, row reuse, late/equal/concurrent bindings, existing/explicit children, coherent cuts, crash replay, unknown USD and no-double-count fanout, **and** label them specifications, not executed tests.
3. **Given** existing work, **when** reconciling scope, **then** independently check source coordinates and CANDYS-91, CANDYS-4/19–22/65/66/76 and CANDYS-74/78 ownership without redispatch, export or hold removal.

Reuse the existing reviewed documentation checkpoint. Its historical local-only delivery exception remains historical; do not silently land or modify that worker's worktree in this planning turn.

### Story 1.2: Agree exact affected spend, binding and evidence contracts — CANDYS-94

As a consuming owner, I want exact compatible source/field/route/case agreements, so that components implement the same identities, corrections and effective-time semantics.

**Acceptance Criteria:**

1. **Given** immutable r1/r2 offers and owner dispositions, **when** gateway/exporter, Bloodbank, Pilot and actual Krebs owners answer, **then** retain exact accepted contract/test revisions and owning tickets or numbered counterproposals, **and** do not confuse semantic acceptance with ready source routes or passing tests.
2. **Given** each admitted producer/harness/bypass, **when** pinning logical identity, correction/conflict, native effective order, retention and lineage recovery, **then** record exact source mappings and unsupported gaps, **and** leave uncertified inputs unknown.
3. **Given** snapshot and value/receipt subsets, **when** their actual owners respond, **then** pin canonical representation/numeric domain/membership/source coordinates, typed authenticated facts and report formulas, **and** release only the affected compatible subset.

**Exact Candystore answer for 33GOD-195:** accept `krebs-i19-authority/1-counter1` K1/K2/K5, `krebs-i19-fields-routes/1-counter1` and `krebs-i19-vectors/1-counter1` as consumed specification obligations. Require the selected durable authority source and callable authorized pinned snapshot/readback; serial workspace/incarnation expected revision; complete same-root/two-root cut/history manifest and all-root read visibility; separate authority/provider outcomes; payload-bound same-operation recovery; native session incarnation, actual request/turn order and verified child/effective intervals. Pin those cuts with usage/attribution revisions, return pending/unknown on mixed visibility and never move direct spend for reparent. Independently proved request/dispatch attribution needs no unrelated native join. Start authority/fencing remains Krebs/Pilot-owned; Candystore consumes dispatch evidence, not another start writer. Concrete missing routes are still missing, not a renewed semantic review request.

Gateway/exporter must separately settle observation kind, incarnation before ingress dedupe, aggregate/attempt overlap and cost coverage, correction authority and retention horizon. BB-97 owns carriage; Waybill snapshot vectors and authenticated grade/aggregate formulas remain separate affected agreements. No new normative contract revision is minted by this plan.

### Story 1.3: Retain revisioned logical-request contributions — CANDYS-95

As a spend consumer, I want one retained contribution per logical request with correction history, so that replay cannot increase totals and old reports reproduce.

**Acceptance Criteria:**

1. **Given** accepted usage source mappings, **when** observations arrive/replay, **then** retain logical namespace/key/incarnation, observation kind and delivery mapping in existing history/spend models, **and** count equivalent delivery once, conserve certified attempt cost once and expose unknown/conflicting/fallback inputs rather than summing them.
2. **Given** corrections and competing observations, **when** projection restarts/rebuilds, **then** retain occurrence/ingest time, selected usage revision, predecessor/reason and availability; deterministic accepted precedence/conflict applies, **and** changed same-envelope content is not a correction.
3. **Given** fixed membership/usage descriptors, **when** reports replay before/after a correction, **then** reproduce each cut with explicit missing-cost/token/horizon coverage, **and** disposable PostgreSQL tests plus independent review prove concurrency, restart and crash recovery without live migration.

Own only story-specific spend projection, migration and tests. Reports remain off unbounded full-history scans. Sequence overlapping `spend.py` work before 1.4.

### Story 1.4: Project effective binding and coherent node/subtree spend — CANDYS-96

As a ticket reader, I want time-correct attribution and coherent subtree totals, so that late bindings and reparents cannot rewrite the wrong work or mix cuts.

**Acceptance Criteria:**

1. **Given** accepted native binding/request identities, **when** triggering-turn requests or verified pre-existing children precede binding arrival, **then** repair eligible provisional unattributed/inferred requests idempotently with retained prior attribution/source/reason, **and** protect independently explicit child/request bindings or expose contradiction.
2. **Given** next-turn corrections, stale headers and equal/concurrent turns, **when** choosing attribution, **then** use certified actual native order and accepted precedence without prior-turn rewrites; later mentions alone never rebind, **and** unsupported joins remain unknown while independently proved direct/dispatch paths stay explicit without unrelated native joins.
3. **Given** a complete owner-issued lineage cut, **when** a child reparents, **then** direct spend stays on worked ticket IDs and only ancestor totals change once per unique request/descendant, **and** mixed latest cuts return pending/unknown, never complete.
4. **Given** a half-open occurrence window, **when** returning one batch overlay, **then** retain usage/attribution/binding/child/lineage and ingestion-membership cuts, projection version, per-measure coverage and freshness for replay, **and** disposable concurrency/rebuild tests and independent review cover old/new roots and the 200-node overlay budget contribution.
5. **Given** accepted component interfaces and isolated fixture boards/disposable state, **when** the coordinated minimum vertical slice runs, **then** prove a post-cutover human root and child, bound first-turn plus child requests, usage replay, late binding, next-turn correction, child reparent and old/new pinned tree queries with one contribution per request, unchanged direct spend, changed ancestor totals, identity/source trace, root authority and explicit unknowns. Candystore owns accounting assertions; Krebs/Pilot/gateway/Bloodbank owners own their actual boundaries. Independently compare the frozen snapshot to original fixture facts when 1.9 is available; retain this as an integrated acceptance checkpoint, not a component-fake pass, live cutover or prerequisite for independent local work.

Depends on 1.2 and 1.3. No Krebs/Pilot authority, provider/start writer or original-command-history implementation is introduced.

### Story 1.5: Project human-root grades, reports and queue data — CANDYS-97

As an operator-facing consumer, I want human-root hindsight facts separate from effort, so that operator experience cannot be manufactured from story points or tool completion.

**Acceptance Criteria:**

1. **Given** accepted typed facts and authoritative eligibility/authentication, **when** projecting grades, **then** accept only development-complete human-root operator integer 1–5 grades, retain revisions/reopened grades and preserve legacy effort meanings including old 34/55/89, **and** never treat caller strings/display names or legacy fib as operator authority.
2. **Given** Grolf reports, **when** projecting current value, **then** retain report revisions/evidence/estimate honesty/cross-project effects and 24-hour missing reason; report-only is provisional/no value, grade-only is itself, otherwise 2/3 operator plus 1/3 Grolf, **and** show both grades plus discrepancy >=2.
3. **Given** ungraded development-complete roots, **when** querying queue data, **then** return completion age, effort/subtree spend, report and explicit dismissal without auto-expiry or lifecycle effect, **and** disposable tests/independent review cover permissions, revisions, reopened roots, arithmetic and unknowns.

Depends on 1.2 and 1.4. Holocene owns UI/action; actual authenticated writer remains owner-agreed; Grolf owns report authorship and trigger. Effort scorer inputs and return figures are 1.6/1.7, no longer this story.

### Story 1.6: Expose versioned effort and request-credit sweep inputs — CANDYS-100

As a gateway scorer, I want explicit request/effort inputs with one scoring basis, so that failed work costs money without earning effort credit.

**Acceptance Criteria:**

1. **Given** accepted typed/gateway contracts and attributed requests, **when** selecting inputs, **then** expose set own-effort and explicit spend for scored tickets reaching Done in the window, and separately expose deduplicated cost/disposition inputs for tickets closed without Done and marked rework children, with success/arm/role, cost and coverage revisions, **and** preserve legacy response meanings through a versioned compatibility transition.
2. **Given** mixed-arm work, **when** credit/cost vectors are evaluated, **then** successful-request fractions split effort; failed/cancelled-without-Done/rework cost earns no credit and is included once; known spend/zero credit is infinite, zero spend unscored, missing USD unknown, **and** no hindsight value is read.
3. **Given** per-arm support, **when** any arm has fewer than proposed ten scored tickets, **then** expose whole-role `usd_per_ok` fallback, never a mixed basis, **and** disposable tests/independent review cover duplicate joins, missing estimates/cost, waste and zero cases.

Depends on 1.2 and 1.4. Gateway owns actual scoring/sweep changes. No new clock or routing mutation.

### Story 1.7: Project revisioned root returns by mode and strategy — CANDYS-101

As an operator report consumer, I want reproducible return data with support counts, so that mode associations do not masquerade as causal or automatic budget decisions.

**Acceptance Criteria:**

1. **Given** accepted formulas and grade/spend cuts, **when** querying roots in a window, **then** expose hindsight value, effort/unset completeness, explicit subtree spend and mode/strategy split with formula/denominator/revisions/freshness, **and** keep distinct graded/ungraded populations and inferred/unattributed spend visible but out of value-per-dollar.
2. **Given** mode shares, **when** explicit subtree USD is known, **then** >=60% selects mode, otherwise mixed; never apportion root value across modes/strategies/evidence; known-zero denominator is unscored, missing USD incomplete, **and** each aggregate names its distinct graded-root set/count with fewer than five insufficient.
3. **Given** monthly report consumers, **when** preparing data, **then** retain the owner-agreed aggregate formula/strategy membership and association-only proposal inputs without a new scheduler or automatic switch, **and** disposable tests/independent review cover 60/59%, revision, unknown/zero and fanout cases.

Depends on 1.2 and 1.5. Holocene owns its display, gateway its effort sweep, operator mode/budget decisions. No browser-invented aggregation.

### Story 1.8: Specify source-linked timelines from retained metadata — CANDYS-102

As an evidence consumer, I want an honest source-linked timeline design from the existing audit, so that independent I-20 preparation continues while shared contracts settle.

**Acceptance Criteria:**

1. **Given** CANDYS-91 retained privacy-safe metadata and CANDYS-93's source map, **when** drafting timeline/source-map documentation, **then** specify occurrence/arrival order, stable ties, concurrent children, event/field references and missing/ambiguous joins, **and** separate assertions/tool observations/independent receipts without querying live data or rerunning a cohort.
2. **Given** representation choices, **when** writing documentation-only synthetic examples/vectors, **then** cover numeric limits, Unicode composition, JSON Pointer escaping, NUL collisions, redaction/truncation and late committed membership, **and** mark unexecuted specifications, expired-membership and original-byte limitations honestly.
3. **Given** CANDYS-74/78, CANDYS-98, Waybill and CANDYS-94, **when** reconciling reuse, **then** name exact unresolved shared choices without another cursor or removed holds, **and** independent documentation review checks source/privacy/scope.

Local-only **kind of work**, not a no-commit instruction: approved suitable documentation may land after checks. Owned paths are new timeline-preparation docs only; preserve immutable offers/peer files and the existing worktree. No application/test code, private input extraction, live reads, capture, evaluator or runtime changes. No dependency on value queues, monthly reports, fleet cutover or another owner's acceptance; Krebs alone dispatches.

### Story 1.9: Verify a frozen structured-envelope snapshot — CANDYS-98

As an evidence reader, I want stable source coordinates over frozen membership, so that a timeline reproduces without claiming unavailable wire bytes.

**Acceptance Criteria:**

1. **Given** the accepted snapshot/Waybill contract and existing audit findings, **when** selecting bounded data, **then** retain exact membership/read boundary, criteria, occurrence/arrival ordering/ties, late-arrival/late-commit policy, dedupe and canonical representation/export/numeric version, **and** item/manifest digests and event/field JSON Pointer coordinates resolve in that representation.
2. **Given** unsupported values and capture transformations, **when** serializing, **then** disclose numeric/Unicode/escaping/NUL collision, sanitization/redaction/truncation/schema/byte gaps without silently omitting original members as complete, **and** retain parent-child link confidence with missing, ambiguous and conflicting join dispositions; stable concurrent-child order creates no causal dependency.
3. **Given** retained structured fixtures, **when** replaying and independently sampling a child/missing-link case, **then** exact bytes/digest/source map reproduce and match retained originals, **and** digest claims only the defined structured representation, not original wire integrity.

Depends on 1.2's snapshot subset, not on value/reporting/fleet rollout. Reuse CANDYS-74/78's single engine and its live prerequisites; bounded fixture proof does not claim a gap-free live export. 1.8 is independent preparation, not an additional acceptance gate.

### Story 1.10: Associate independently receipted outcomes without spend fanout — CANDYS-99

As an outcome reader, I want claim-specific receipt provenance, so that evidence links support exact claims without becoming lineage or accounting edges.

**Acceptance Criteria:**

1. **Given** accepted identity/attribution/receipt mapping and a reproducible snapshot, **when** asserting an independently verified outcome, **then** require the exact claim's independent revision/artifact/test/deployment/review/recipient receipt and applicable time, **and** missing/conflicting evidence remains provisional/unknown, not proven by closure or agent assertion.
2. **Given** several runs per outcome and outcomes per run, **when** joining associations, **then** lineage and unique logical request/node/subtree totals remain unchanged, **and** replayed, revised and contradictory receipt cases retain history without fanout.
3. **Given** actual receipt-owner validation and independent adversarial review, **when** reporting acceptance, **then** identify only the fixture or real interface exercised and its coverage, **and** claim no fleet cutover, evaluator/approval authority, live deployment or historical adoption.

Depends on 1.2's applicable subset and 1.9 for verified claims. The existing CANDYS-96 sequencing edge is specific to this story's accounting non-regression proof in AC2: it exercises the actual node/subtree overlay supplied by 1.4, not a universal prerequisite for every source-linked or bounded verified outcome join. Metadata/source-linked provisional associations proceed independently; no value queue, monthly report or fleet cutover is required. No optional evaluator is included.

## Validation and readiness

BMAD activation/config resolved successfully; all four workflow steps were read in order for reconciliation. Existing completed progress and the explicit unattended kickoff supply planning direction; no human menu/approval loop is opened. Requirements/architecture coverage, story capability sizing, scoped entities, existing-work reuse and dependency direction were checked. No forward story dependency exists; independent preparation is ordered before snapshot integration and is not a technical prerequisite to it.

**Readiness under the working r3 amendment:** the three concrete Krebs terms are settled and mapped in [krebs-r3-answer.md](krebs-r3-answer.md). CANDYS-95/96 source implementation proceeds conservatively without claiming real producer admission or integrated proof. Exact gateway/exporter admission, native certification, snapshot/Waybill representation, authenticated grade/action and aggregate report obligations stay with their named story-specific owners. No contract-test pass or I-19/I-20 delivery is claimed by this documentation amendment; old blanket CANDYS-94 readiness holds are superseded, not those owner obligations.

Board writes use the owning PM lease and supported Pilot verbs. Every story is grouped under CANDYS-92 and discoverable from its corresponding root. Pilot refuses ordinary relates-to links involving an epic; use its supported epic membership command for the epic/root edge. This informational relation never establishes a provenance parent.

Commit only this reconciled component plan. Preserve other agents' event-log changes, the original CANDYS-93 candidate and local peer packets. No implementation, runtime change, migration, recurring schedule or private architecture publication is part of this turn.
