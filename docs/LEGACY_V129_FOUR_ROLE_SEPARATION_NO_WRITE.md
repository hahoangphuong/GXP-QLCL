# V129 — Synthetic four-role separation, no authorization

## Qualified V128 baseline

V128 HEAD `a846c8fdf16c1987d85e09d158c33b12830f3d3f` passed the complete CI workflow [48277796750](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48277796750) with **10/10 SUCCESS**: 3 backend shards, receipt-verified backend aggregate, PostgreSQL, frontend, B6, cross-head, hygiene, and `rehearsal-candidate-required-ci`. The V128 specialist gate reported **79/79 PASS** for caller-supplied authorization flags. CI does NOT approve production writes.

## Narrow goal

The source-reconciliation process requires independence between: (1) the source/intake submitter, (2) a reviewer, (3) the eventual supervisor/approver, and (4) an independent source/document verifier. The identities, emails, roles, signatures and permissions supplied in a proposed review are **all untrusted claims**. Merely providing four different strings is not proof of four different verified humans, organizational independence, approval or document authenticity.

`tools/legacy_reconciliation_v129_untrusted_separation.py` is an offline-only diagnostic with immutable `ClaimedActor` and `UntrustedDuties` objects. It checks syntactic actor UUIDv4 IDs, exact opaque subject equality and case-insensitive email equality. It flags potential collisions across all four roles and returns a **redacted** report without names, email addresses, subjects or source references.

Even where four apparently distinct identities are supplied, the report contains `authenticated_principal_binding_verified=false`, `supervisor_independence_verified=false`, `independent_source_verifier_verified=false`, `source_custody_verified=false`, `case_site_lineage_verified=false`, and **`allow_ledger_write=false`, `allow_approval=false`, `allow_storage_binding_write=false`**.

The independent evidence and RBAC flag inputs also remain untrusted. This is not a cryptographic OIDC verifier, DB permission lookup, workflow endpoint, verified document custody check or authorization service.

## Acceptance tests

`tests/test_legacy_reconciliation_v129_untrusted_separation.py` verifies **86 synthetic scenarios**: 64 role assignments, eight trust-flag vectors, six malformed input objects, six pairwise email aliases, a structurally distinct yet untrusted case and the integrated all-true V128 + distinct V129 denial. Each must remain fail-closed. The CI gate requires **86 PASS, 0 SKIP** on the final V129 candidate in addition to every historical and full-suite gate.

## Remaining barriers

No signer, session, RBAC role or independently verified document has been bound in a trusted execution boundary. An independently verified supervisor must not share the submitter's/reviewer's canonical identity or controlling account, and organization-specific conflicts must be checked against a trusted source. These cannot be proven by caller-provided attributes.

PR #755 remains Draft; do not merge/deploy, apply Alembic 0035 on rehearsal, grant DB privileges, enable writer routes, update StorageBinding or access Synology. All V129 operations are pure offline reasoning with no database or filesystem side effects.
