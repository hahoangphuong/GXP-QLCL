# V127 — Reversible fixture identities and database-identity fail-closed gate

## Baseline confirmed from GitHub Actions

V126 candidate `4fd91ff5492f8e0321207a158de606f2d408bec5` had the specialized `backend-postgres-gates`, `b6-postgres-integration`, `frontend`, `cross-head-integration`, and `hygiene` jobs marked **SUCCESS** when checked. Its three backend test shards were still executing and this was **not** yet an overall successful workflow.

## Test fixture correctness

A V125 PostgreSQL race test intentionally removed all synthetic `AppUserRole` memberships and restored them during teardown, but originally reinserted a new random membership ID rather than the original row identity. This allowed state to drift in a module-scoped fixture across repeated / reordered tests. V127 captures the exact deleted `id`, `app_user_id`, and `rbac_role_id` via `DELETE ... RETURNING` in the disposable schema, asserts a single baseline row and restores precisely the original identity in its `finally` section. No real role membership is altered.

## Database identity negative test

The draft `inspect_locked_review_candidate` prototype already rejects non-CI execution and requires `SELECT current_database()='gxp_qlcl_test'`. V127 adds one negative PostgreSQL test which substitutes a synthetic wrong `current_database()` response (`gxp_legacy_rehearsal`) and asserts `BLOCKED=V126_NOT_DISPOSABLE_DATABASE` **before any actor or RBAC SQL is invoked**. This tests the control-flow ordering; it is **not proof of protection against hostile privileged configuration or server impersonation**. It is not a VM query.

The required exact pass count for the combined PostgreSQL lock test module is now **12 PASS / 0 SKIP**. Prior V111–V126 gates and the full test shards remain prerequisites. This is an isolated CI-only prototype and does not provide genuine OIDC token provenance, supervisory approval, document authenticity, ledger authorization or StorageBinding writes.

Keep PR #755 **Draft**. No merge, deploy, migration `0035`, DB grant changes or rehearsal/NAS/StorageBinding access.
