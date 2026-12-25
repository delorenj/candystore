# CANDYS-104 — independent review receipt

Reviewer: independent source-review worker `sa-0-fa4ebb06`, supervised by `candystore-pm`, not the documentation implementer. Reviewed candidate: `389d111cea3c75db7b5585beb17f709c6d96cf6a`, based on `8c23cbc0303b66135f846382f6387cf06bd0078c`. Specification and quality verdicts: **PASS**, no blocking findings after one repair round.

The initial review found missing qualified ticket identity and binding-carrier mappings. The repair separates immutable ticket keys from shared workspace cuts and maps the r3 binding event and its authority/native fields. The independent reviewer compared both final documents, the repair diff and actual r3 sections; it accepted both corrections.

## Acceptance evidence

| Criterion | Reviewed evidence |
| --- | --- |
| 1. Settled authority and V25 sources | [Matrix](retained-usage-traceability-r1.md), source pins and requirement rows: exact r3/vector revision, contract blob/digest and component baseline; later create-order clarification identified. No reopened approval. |
| 2. Current component interfaces | Matrix requirement rows cite inspected migration, ingress, projection, watermark, report API and CLI seams. Missing retained-history/authority capabilities are explicitly gaps, not delivered code. |
| 3. Identity and revision rules | Matrix separates qualified ticket, workspace cut, logical request, observation, attempt, delivery and native session identities. [Fixtures](retained-usage-fixtures-r1.md) cover duplicate/conflict/correction, sibling keys, restore and as-of bindings. |
| 4. Descriptor requirements | Matrix descriptor and binding-carrier tables map retained cuts, source coordinates, evidence, membership, occurrence window, projection revision and per-measure coverage. |
| 5. Certified versus unknown cases | Sixteen synthetic specification cases explicitly label certification as fixture preconditions. V25 preserves known independent attempt cost at most once without guessed ticket/request attribution; unproven aggregate overlap remains unknown. |
| 6. Independent review and owner gaps | This receipt records both independent verdicts; matrix gap table names responsible gateway, Monitoring, Bloodbank, ASM, Krebs, Pilot and Candystore owners. Existing integration holds remain. |

## Checks and limits

Independent review verified candidate identity and ancestry, inspected current source coordinates and the exact contract blob/digest, checked seven local Markdown targets and F01–F16 coverage, and passed whitespace/diff checks. Parent verification also inspected the candidate/repair diff and confirmed fetched `origin/main` still matched the base before integration.

The worker's `mise tasks` discovery failed because the isolated worktree configuration was untrusted; it inspected `mise.toml` directly without changing trust. This is documentation-only delivery. No pytest, lint, UI build, database, concurrency, restart or integration test was run; the fixtures remain unexecuted specifications. No application implementation, producer certification, schema deployment, live migration or rollout is claimed. Private historical contracts, peer packets and the held snapshot/Waybill work remain unchanged and unpublished.
