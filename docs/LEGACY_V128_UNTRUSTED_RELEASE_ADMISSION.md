# V128 — Explicit denial contract for legacy-review writer admission

## Qualified baseline

V127 PR #755 HEAD `f69250bc892f5592d998a56109c557d4c72413c7` achieved **full GitHub Actions SUCCESS** in workflow [48276365997](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48276365997): PostgreSQL gate, all three independent complete-suite pytest shards, backend shard-receipt aggregation, frontend, B6, hygiene, cross-head and final `rehearsal-candidate-required-ci` all passed. The specialist gate included **12 PostgreSQL actor/grant/permission tests, 2 idempotency tests and 21 offline subject/RBAC tests**. CI qualification is not operational authorization to install the ledger, backfill data, change role grants or deploy.

## Why V128 exists

V118 validates only the *shape* of draft intake, unverified evidence references and review events; V119 experimentally tests actor-scoped idempotency on CI PostgreSQL; V121–V127 prove specific aspects of provisional subject/RBAC read behavior, revocation and row locking. None establishes a trusted chain from a **cryptographically verified and server-bound OIDC principal** to independently authenticated original evidence, Case–Site lineage, supervisory independence and a committed durable ledger transaction.

A future writer must not equate six unchecked caller-supplied boolean flags with trust. V128 therefore provides **a permanent deny-all diagnostic** of those claimed prerequisites. It is **not** an OAuth adapter, verification service, migration, RBAC grant, API endpoint or event writer.

## Offline contract

`tools/legacy_reconciliation_v128_untrusted_release_matrix.py` exposes `UntrustedReleaseClaims`, `evaluate_untrusted_release` and `frozen_safety_contract`. Every input bit is explicitly **untrusted**. The six independent claimed prerequisites are:

1. OIDC signature, issuer/audience/time and request-session provenance verified server-side;
2. exact active canonical subject/email and fresh explicit DB review grant verified;
3. original source bytes, declared digest and independent source provenance verified;
4. true Case–Site lineage against the frozen historical source snapshot confirmed;
5. independent supervisor with conflict-of-interest and separation-of-duties review confirmed;
6. actor-bound durable idempotency and append-only event-chain transaction confirmed.

Even when **all six caller-controlled flags are true**, the decision remains `DENY_NO_SERVER_VERIFIED_INDEPENDENT_RELEASE_CHAIN`, `authorization_to_write=false`, `database_writes=0`, `storage_binding_writes=0`, and `approval_authority_granted=false`. The report is redacted: no token, user ID, source path, evidence reference, raw Case/Site or claimed content digest is returned. Operation types including review/evidence/event insertion, approval, migration, owner alteration and StorageBinding creation are all denied. Unknown operations are rejected before any persistence.

No positive authorization path exists. Merely creating a `UntrustedReleaseClaims` object, asserting `auth_mode='google_oidc'`, setting every field true, or copying the redacted report into another service must **never** be accepted as a credential or proof of completion.

## Qualification

`tests/test_legacy_reconciliation_v128_release_matrix_offline.py` contains **79 synthetic tests**: the complete 64-vector boolean trust matrix, seven high-risk operations, three draft command types, two invalid claims types, an unknown operation, frozen safety-contract checks and a spoofed-reviewer all-true denial test. The dedicated GitHub Actions gate requires **79 PASS, 0 SKIP** and is additive to all previous V111–V127 gates and full CI. Do not mark V128 qualified until the CI run for the **final** candidate HEAD has completed SUCCESS.

## Hard operational limits

No new real OIDC token verifier, no route or middleware changes, no event-writer, no reviewer/supervisor permission seeding, no Alembic revision `20261209_0035` on `gxp_legacy_rehearsal`, no PostgreSQL role/ownership changes, no StorageBinding writes, no Synology access, no live data reconciliation, no merge and no deploy. Keep PR #755 **Draft**.

A future production writer requires separate owner consent, source-evidence adjudication and a complete release design with real trusted service identities. This offline diagnostic alone can never satisfy any of those conditions.
