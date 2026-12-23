# CANDYS-94 — Candystore answer to the settled Krebs r3 contract

Owner: `candystore-pm`. Date: 2026-12-23.

Build the pinned spend/evidence seam for every participating ticket tree; use the existing Candystore read models, not another lineage authority or accounting store.

## Exact authority and disposition

Working contract: [`krebs-i19-authority/3`](https://github.com/delorenj/33GOD/blob/538b0a1/krebs/_bmad-output/planning-artifacts/i19-lineage-binding/authority-contract.md), vectors **`krebs-i19-authority/3-vectors/1`**, §9. The I-19 desk's operator-directed settlement replaces the earlier request for missing concrete Krebs terms. Candystore accepts these as the consumed design and starts source implementation against them; there is no new approval or semantic re-approval round.

This answer closes the three Krebs items recorded on [CANDYS-94](https://plane.delo.sh/33god/browse/CANDYS-94/) and mapped in §8. It does not certify a producer, claim an endpoint is deployed, or declare an executed contract test. The old local offers and peer responses remain unchanged history and are not this answer's publication channel.

## Three-item mapping to §8

| CANDYS-94 request | Settled answer | Candystore obligation |
| --- | --- | --- |
| 1. Selected durable source; callable, authorised pinned snapshot; serial workspace/incarnation revision; complete same-root/two-root cut manifest | §1: host-pinned SQLite WAL authority with a fresh incarnation on restore. §2.2: one serial workspace cut and complete sorted `root_vector` including explicit old/new root revisions. §3: `krebs authority snapshot --json` with `principal`, `workspace_key`, `incarnation`, numeric `at`, and `roots[]` or `ticket_key`; statuses `complete`, `pending`, `unknown`. | Retain `(workspace_key, incarnation, revision)` with **each usage and attribution revision** and each report descriptor. A numeric pinned request never silently substitutes head. Require complete affected-root membership/history at the requested cut; preserve `pending`/`unknown` rather than assembling mixed roots. |
| 2. Durable history/all affected roots read-visible; separate authority/provider outcomes; same-operation crash/lost-response recovery | §2.2: cut, history, operation and outbox commit together. §2.3: Plane remains outside the authority transaction. §3: payload/principal-bound `operation` replay and exact-attempt `close`, with missing/unreachable reads `unknown`. | Consume committed cut/history evidence; do not infer noncommit from a missing event or treat a coincidental provider state as this attempt's success. Retain source operation/evidence references. Candystore is a reader, not a replacement operation journal, provider compensator or start writer. Reparent changes ancestors only; direct spend remains on the immutable worked ticket key. |
| 3. Certified session incarnation; request-to-actual-turn order; verified child edges; interval revisions; late repair and next-turn correction | §5.1–5.2: qualified `binding_key`, ASM-owned incarnation and `turn_seq`, prompt `submitted_at` and ±2 s guard band. §5.3: append-only tiered intervals, predecessor CAS, `binding ... as_of_binding_rev`, first-turn repair, next-turn correction and inherited-child boundaries. §4: canonical carrier `bloodbank.ticket.binding.recorded`. | Project the recorded binding facts using retained binding revisions, native turn evidence and half-open intervals. Preserve old attribution revisions. Unknown/conflicting native evidence stays unknown; later mentions never rebind. Independently evidenced request/dispatch attribution remains usable without an unrelated session join. |

## Implementation allocation — existing stories only

### CANDYS-95: retained logical-request contributions

[CANDYS-95](https://plane.delo.sh/33god/browse/CANDYS-95/) owns the retained usage contribution/revision foundation in the existing `llm_spend_fact`/history model and story-specific migrations/tests. Add the qualified authority cut to retained usage revisions without inventing a head or equating the gateway ledger incarnation with the Krebs authority incarnation. Where no authoritative cut or certified usage identity exists, retain an explicit unknown/pending disposition; do not mint lineage revisions or admit fallback IDs as logical requests.

Implement against r3 now. Producer certification controls admission of real usage, not permission to build the conservative projection against the settled design. An isolated fixture demonstrates implementation behavior, never gateway certification or a live migration.

### CANDYS-96: binding and coherent attribution

[CANDYS-96](https://plane.delo.sh/33god/browse/CANDYS-96/) owns consumption of `bloodbank.ticket.binding.recorded` and pinned snapshot composition after the CANDYS-95 foundation. Required retained source coordinates include:

- Authority `data.contract`, `data.workspace_key`, `data.incarnation`, `data.revision`, `data.operation_id` and envelope ID/evidence.
- `data.binding.binding_key`, harness/native session/incarnation, `binding_rev`, `predecessor_rev`, `ticket_key`, `source`, `from_turn`, `to_turn` and `parent_binding_key`.
- Usage revision, attribution revision, binding as-of revision, certified turn/child evidence, occurrence window, ingestion-membership boundary and projection version.
- Complete affected-root vector and retained membership/history references for coherent subtree totals; display aliases never become identities.

Use the actual Bloodbank-approved schema when available; a design's proposed type is not permission to emit it. Preserve raw history and deduplicate deliveries by envelope ID; conflicting content at one asserted source revision remains a conflict, not an automatic correction. Missing route/schema/certification yields explicit unsupported/pending/unknown output at that boundary, not a guessed successful integration.

CANDYS-96's existing integrated vertical-slice acceptance remains required with the actual component owners. Component fakes are not that proof. No second start writer, collector, cursor engine or clock is introduced.

## Required executable cases

These are implementation obligations, **not passing results** in this documentation handoff.

| r3 case | Owning story | Required assertion |
| --- | --- | --- |
| V23 | CANDYS-96 | A gateway request within the ±2 s boundary guard band between differently bound turns stays `unknown` between them and is summed into neither ticket. |
| V24 | CANDYS-96 | Independently verified Krebs dispatch-ticket request evidence attributes directly without a session join. Test conflicting/stale evidence conservatively; a bare unauthenticated string is not proof. |
| V25 | CANDYS-95, then CANDYS-96 non-regression | Retry attempts lacking certified logical-request mapping remain unknown; no guessed logical request or duplicated spend. Preserve known, independently identified attempt cost once at most without crediting either guessed ticket. |
| V02, V11, V26, V27 | CANDYS-96 | Coherent two-root/subtree move, old pinned membership unchanged, fresh incarnation on restore; direct spend unchanged and old report descriptors still reproduce or disclose unavailable history. |
| V15, V17, V18, V34 | CANDYS-96 | Next-turn correction, turn-1-only repair, late inherited children with explicit override, and old `as_of_binding_rev` answers remain reproducible. |

Use disposable PostgreSQL and isolated fixture state. Run concurrency/restart/rebuild checks and independent specification and quality review. Required source gates are the repository's tests, lint, applicable migration checks and UI build if changed. No real database, production Redis, provider mutation or deployment is needed for component tests.

## Remaining owner holds — not transferred to a closed umbrella

CANDYS-94 no longer acts as a blanket approval prerequisite. These responsibilities remain on the affected existing implementation stories and owner tickets:

| Affected work | Hold/owner retained | What remains before admission or integration acceptance |
| --- | --- | --- |
| CANDYS-95/96 real usage admission | Gateway PORTAL-5/6, Monitoring MONI-8; Bloodbank BB-97 carriage | Certified request/observation/attempt/delivery identity, pre-dedupe ledger incarnation, observation kind, conserved cost/overlap, authorised corrections and horizon. Uncertified observations remain unknown. Source implementation against r3 proceeds without representing them as certified. |
| CANDYS-96 real native binding integration | ASM BB-33, Krebs 33GOD-203/207, Bloodbank BB-97/102 | Actual authority snapshot/binding interface, canonical carrier, certified native incarnation/turn/child evidence. Missing support stays unsupported; no implementation claim proves installed behavior. |
| CANDYS-97/101 | Grolf 33GOD-209; Holocene HOLOC-132; typed carriage BB-97 | Authenticated grade authority, exact typed report/grade revisions and agreed aggregate formula. Effort is never hindsight value. Existing story holds stay. |
| CANDYS-100 | Gateway scorer and typed source owners | Accepted effort/request-credit and coverage inputs. Effort sweep remains value-free and uses its existing clock. Existing story holds stay. |
| CANDYS-98/99 | Waybill 33GOD-210, snapshot/receipt owners; CANDYS-74/78/76 | Canonical snapshot membership/representation/numeric/source-pointer vectors and claim-specific independent receipts; reuse the existing continuation engine. Existing story and original-command holds stay. |
| Provider/start prevention | Infrastructure/Plane PX-30 and PX-36; BB-44/CANDYS-76 original-command seam | Native writer discovery/fencing remains unsupported under §7. Neither this closure nor source landing clears those holds. |

No private architecture, immutable peer packet, raw audit input, vendor upload, evaluator, runtime/workspace migration, access change or recurring schedule is authorised by this answer. Approved component planning and reviewed source may land normally; deployment remains separate. Existing archived local offers stay local.

## Delivery and next step

The component [epics document](epics.md) already landed in [the earlier planning commit](https://github.com/delorenj/candystore/commit/e72ae373635f5754c2ed8799f7af823e3986fcb9). This additive answer and the r3 plan correction are delivered by a new Candystore commit linked on CANDYS-94, not by private memory or a checkpoint name.

The PM prepares CANDYS-95 for Krebs pickup, followed by CANDYS-96 in existing dependency order. Only Krebs starts implementation; the PM does not dispatch a competing worker. Preserve all named holds above and report actual execution separately from queue readiness.

If a contract defect appears, comment its section number on the affected Candystore ticket **and 33GOD-195**, retain the r3 pin and keep building the supported portion; Krebs owns an r4 correction. No new approval loop.

Decision basis: Dogfood the Platform, Build LEGO Not Statues, and `belsky-doctrine`: reuse one conservative accounting/attribution seam across the participating trees, with no duplicate authority.
