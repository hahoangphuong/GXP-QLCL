# V110 — Offline evidence review, role separation and write-control design

## Purpose and status

V110 builds on the frozen V109 read-only acceptance-policy audit. It **does not** introduce an approval system, DB migration, persisted manual-review queue, application endpoint, StorageBinding mutation, document read or NAS traversal. It specifies immutable data shapes and fail-closed transition rules so that a future independently authorized review workflow cannot confuse metadata labels with proof.

The V109 VM baseline is **1,496** source Case owners, **144** P1/P2 review proposals (112 exact-token metadata candidates and 32 unresolved) and **748** P3 Cases excluded from NAS probing, with **1,220** decision rows read only. No case has been legally/documentarily verified for automatic migration or folder binding.

## Model contracts (proposal only)

`ReviewEvidenceDescriptor` is an immutable symbolic reference with source system, Case key, Site key, evidence kind, and a claimed SHA256 value. These are **untrusted caller-supplied descriptions**. Syntax checking a SHA256-shaped string does not verify the bytes of an original document or its provenance.

`ReviewWorkflowProposal` carries one of six frozen reconciliation routes, one review-only state, optional untrusted evidence descriptors, and optional *claimed* role and approval flag. Valid planning states are `AWAITING_INDEPENDENT_EVIDENCE`, `EVIDENCE_REVIEW_REQUIRED`, `SUPERVISORY_REVIEW_REQUIRED` and `REJECTED_IN_REVIEW`. States `APPROVED_FOR_STORAGE_WRITE` and `MIGRATED` are explicitly **disabled** and always denied. Review transitions are in-memory proposals, not persisted business actions.

V110 proposes two dedicated permissions, `legacy_reconciliation.evidence_review` and `legacy_reconciliation.supervisory_approval`, which are **not currently defined by the canonical RBAC baseline**. Existing `manager` and `admin` role permissions must not be construed as conferring them. No RBAC schema, role or permission is changed in V110.

## Future authenticated acceptance workflow (not implemented)

An independent future implementation needs at minimum:

1. A deterministic Case/Site/document identity and bounded approved source anchor, with an immutable provenance record and verified document digest computed from **authorized** original bytes.
2. RBAC identity and active permission checks from the authenticated session rather than request fields; evidence reviewer and supervisory approver must have independently verified, distinct identities. Case ownership conflicts, source-year unavailability and external KT IDs require separate manual adjudication.
3. A review ledger with append-only decisions and authoritative timestamps, rejection reason, evidence origin, reviewer/approver IDs, signed decision reference and optimistic concurrency/version checks.
4. A dedicated transactionally protected write gate that binds a single verified document to one approved Case/Site using immutable evidence and explicit approval purpose, rejecting stale inputs and cross-site aliases. Revalidation is required at the time of writing, with rollback/audit on conflict.
5. A separate, controlled change process for historical Case date or decision corrections; document metadata alone cannot authorize such changes.

These are acceptance criteria only; V110 explicitly reports all relevant services absent and all write authorizations zero.

## Qualification / privacy

`tools/audit_legacy_storage_workflow_v110_readonly.py` extends V109 by in-memory aggregation. It adds **zero SQL queries, zero SMB calls and zero document reads** over V109. It inherits frozen V102–V109 privacy and source gates, and outputs only aggregate numbers and symbolic requirements. It does not emit filenames, KT tokens, Case/Site IDs, QĐKT numbers, NAS paths or credentials. The 6 routes × 2 writable states are denied in the summary; tests also cover 6 routes × 2 writable states × 5 role/evidence/approval spoofs (60 denials), invalid evidence, false hashes, stale route counts, forged flags, and invalid state transitions.

A V110 PASS demonstrates only the soundness of the offline **deny-all workflow design**, not implementation of authentication, document verification, approval, audit ledger, StorageBinding writes, or migration. Keep PR #755 **Draft**, with no deploy or merge pending successful CI and VM read-only qualification and separate sign-off on future production workflow design.
