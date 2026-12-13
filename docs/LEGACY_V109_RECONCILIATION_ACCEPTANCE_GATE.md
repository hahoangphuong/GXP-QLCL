# V109 — Reconciliation acceptance policy / no-write gate

## Scope and decision

This is a **policy-only, read-only** step on top of the frozen V102–V108 audit; it is not a production StorageBinding authorization or an authenticated human approval service. The already-qualified V108 cohort consists of exactly 144 P1/P2 Cases (38/106) out of 1,496 source Cases. All 748 P3 Cases remain outside NAS probing. A metadata-identified folder (112) is not an authenticated historical document. No authentic document checks or Case-to-document approvals are available to V109.

**Policy decision: do not merge or deploy any migration/binding action based on these metadata observations.** V109 creates only aggregate *proposed* review routing. It stores **zero queue entries**, **zero StorageBindings**, **zero migration approvals**, **zero lineage updates** and **zero historical date corrections**.

## Six intake routes and evidence required before a future, separately authorized workflow

| Route | Cases | Independent evidence required |
| --- | ---: | --- |
| Exact folder identity, metadata only | 112 | Authenticate source document independently; verify exact Case, Site and document ownership; obtain authenticated responsible operator approval |
| Different Case KT at same Site | 2 | Verify original inspection/reinspection lineage with independent record; decision owner, Site, Case relationships; authenticated operator approval. Same Site + an earlier visit is not lineage |
| KT token outside frozen Case code index | 1 | Approved external repository/code provenance and independent Case–Site–document evidence; operator approval. Imported KT-like syntax is not an original ID |
| Site-only folder without KT | 1 | Independent folder-to-Case documentary identity and operator approval |
| No Site token in approved year listings | 25 | Approved additional source-year anchor or independent documentary provenance; authenticate Case/Site owner and operator |
| Source-year roots unavailable | 3 | Restore access in approved scope, requalify search, document authentication, operator approval |

All statuses remain **pending manual review**; even a future operator's asserted evidence labels do not authorize mutations inside V109.

## Program contract

- `tools/audit_legacy_storage_acceptance_v109_readonly.py` extends V108 with **no additional SQL, SMB, file-open or writes**.
- `disposition_for_request(route, action, evidence_labels)` is pure and fail-closed: all six forbidden actions (`CREATE_STORAGE_BINDING`, `UPDATE_STORAGE_BINDING`, `REASSIGN_CASE_OR_SITE`, `CORRECT_LEGACY_DATES`, `MIGRATE_HISTORICAL_CASE`, `AUTO_ACCEPT_DOCUMENT`) return `DENY_NO_INDEPENDENT_AUTHENTICATION_OR_APPROVAL` for each of six routes — even if a caller supplies every expected evidence label. `QUEUE_MANUAL_REVIEW` merely returns `REVIEW_QUEUE_PROPOSAL_ONLY_NOT_PERSISTED`.
- Unknown route/action, missing source classifications, changed counts, any authorization flag or non-read-only upstream gate causes a strict BLOCKED result. No individual identifiers, KT codes, file names, QĐKT references, credentials, share paths or dates are exported.
- Every proposed review route requires a future design with independently authenticated documents, authorized operator identity and role, documented decision provenance, an auditable review trail, explicit approval scopes and separate write controls. **This is a specification, not an implemented approval mechanism**.

## Qualification and release

Qualify the pinned candidate with the unchanged frozen snapshot hash `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`. Expect the V108 112/29/3 and six-route counts, 1,220 decision metadata records (source-qualified baseline), exactly 36 aggregate prohibited action-route denials, 144 non-persisted review proposals, 0 authorized write actions, no added SQL or SMB over V108. Verify unchanged active release before/after. CI tests are required where VM pytest is unavailable.

PR #755 remains **Draft**. V109 PASS alone authorizes no merge, deploy, Case repair, document access, binding, migration or historical date correction.
