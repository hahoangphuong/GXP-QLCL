# V123 — Actor deactivation, role revocation and permission edits under PostgreSQL locks

## Verified earlier gate evidence

In V122 run `48272403906`, prior to cancellation, its dedicated `backend-postgres-gates` log had the receipt `V122_DISPOSABLE_GRANT_LOCK=PASS` (three real disposable PostgreSQL test cases), as well as `V121_READONLY_SUBJECT_RBAC=PASS` and `V119_DISPOSABLE_IDEMPOTENCY=PASS`. The workflow was ultimately **cancelled** when later commits arrived; this is **not a full CI SUCCESS** and must not be represented as one.

## V123 additions

The non-routed service `backend/app/services/legacy_reconciliation_review_lock_v122_offline.py` remains an **untrusted candidate assessment**, not an authorization guard. It refuses unverified contexts, non-PostgreSQL and absent caller transactions, and always returns `allow_write=false`. V123 fixes a reporting precision issue: `permission_rows_locked_in_caller_transaction` is now **false** if zero matching grants were locked, `role_membership_rows_locked_in_caller_transaction` reflects membership presence, and `explicit_grant_rows_observed` is an exact redacted count. No nonexistent lock is represented as protective evidence.

Three additional PostgreSQL CI-only scenarios were added to `tests/test_legacy_reconciliation_v122_disposable_grant_lock_postgres.py`:

1. **Account deactivation race:** a transaction holding the `AppUser` row lock prevents a concurrent update to `is_active=false` (expected SQLSTATE `55P03` on bounded timeout). After the lock is released, deactivation commits, and the next assessment denies the inactive subject. The synthetic user is restored for fixture isolation.
2. **Role membership revocation race:** a transaction holding `AppUserRole` rows prevents concurrent deletion. After release, the role assignment is deleted, and a new assessment reports no role membership, no grant and no write authority. The synthetic membership is restored.
3. **Permission code change race:** a transaction holding the joined `RbacPermission` and `RbacRolePermission` rows prevents concurrent permission-code rebinding. After release, a committed code change causes fresh assessment to return no review grant and no write authority. The synthetic permission and grant are restored.

These are intentionally **locking reads** inside PostgreSQL test transactions: not compatible with the VM's separate `SET TRANSACTION READ ONLY` privilege inventory and not invoked on rehearsal. They do not prove authentication of a Google OIDC JWT or ownership of source evidence. An `AuthenticatedUser` object remains constructible by arbitrary code; no service is allowed to use this assessment to authorize event writes.

CI now requires exactly **six** PostgreSQL grant/actor-lock cases PASS with no SKIP, in addition to V117–V121 tests, the broader backend shards, and rehearsal-candidate CI. Any failed, pending or cancelled run blocks qualification. Keep PR #755 Draft. No real database role changes, Alembic 0035, release deployment, StorageBinding writes, SQL business-state writes, real OIDC adapter or Synology access have been performed.

## Limitations before any live writer

Even transaction-level row locks cannot by themselves prove an identity from a verified request; they also do not lock nonexistent permission rows or prove independence of a supervisor. A future approved event-writer service needs verified request provenance, trusted Case–Site lineage and document bytes, explicit server-side RBAC, transactional append/idempotency guarantees, separately authenticated supervisory checks and a dedicated database writer role without DDL or table ownership powers.
