# V117 — Separate migration actor, immutable ledger owner and runtime access

## Baseline and user-facing risk

V116 read-only qualification on the real rehearsal instance reported `gxp_app` has `CREATE` on `public`, is the current owner of `storage_binding`, and has all six catalog-reported write/management privileges on that table. The three *draft* ledger tables do not exist in rehearsal (`NOT_INSTALLED_DRAFT_ONLY`). **Do not revoke permissions, transfer existing table ownership or apply migration 0035 on rehearsal as part of V117.**

## Draft migration guard

Revision `20261209_0035` now runs `require_separate_migration_actor` **before issuing any table DDL**:

- On PostgreSQL, `current_database() = gxp_legacy_rehearsal` is rejected, even for a migration administrator.
- `current_user = gxp_app` is rejected on every PostgreSQL database. The live application role must not create and therefore own these ledger tables, triggers and functions.
- The disposable GitHub Actions database `gxp_qlcl_test`, under an independent migration actor, is eligible for qualification. Disposable SQLite tests retain their original migration fixture.

This is a fail-closed **identity/database fence**, not a complete migration authorization protocol. Other unsafe database roles are not authenticated or approved by this guard. Any future approved rollout needs explicit separate migration credentials and an operator-controlled change plan.

## CI-only role separation

The V117 integration test works on the isolated PostgreSQL 16 GitHub Actions service DB and its randomly generated disposable schema. It creates four unique, `NOLOGIN` roles for **owner**, **reader**, **prospective writer**, and **migration actor**. They are non-superuser, cannot create DBs/roles or replicate, and cannot inherit roles. Only the owner role owns the three ledger tables and both trigger functions; a separate role simulates read access through SELECT. Prospective writer and migration actor are **not granted direct ledger DML/DDL**.

The test asserts each non-owner role cannot create structures or execute ledger INSERT/UPDATE/DELETE/TRUNCATE/TRIGGER actions, and validates owner identity via PostgreSQL catalogs. It also tests that the application role `gxp_app` is rejected **before executing migration DDL**. Teardown returns ownership only on this test schema to the CI admin, revokes ephemeral grants, and drops ephemeral roles. The test does not create runtime users, change installed application privileges, or grant any business approval.

A PostgreSQL administrator exercising `SET LOCAL ROLE` is used to validate effective privileges, **not as proof of real login authentication**. A future production gate must use real independent accounts, locked-down migration credentials and separately verified role membership/ownership. PostgreSQL superusers and owners can still bypass certain trigger protections. A true evidence-review *writer service* is intentionally not implemented.

## Qualification requirements

- Two original PostgreSQL integrity and downgrade tests plus the V114 role test plus two V117 tests: **5 real PostgreSQL tests PASS, 0 SKIP**, verified in CI.
- Pure negative tests reject prohibited rehearsal or `gxp_app` migration identity before DDL; the existing V111/V112 and V116 read-only contracts remain unchanged.
- CI must complete successfully for the **latest pinned candidate**. V116 read-only VM qualification previously PASSED; **do not repeat V116** because V117 does not change its catalog inspection contract.
- PR #755 remains Draft. **No merge, deploy, live ALTER OWNER, GRANT/REVOKE, StorageBinding write, or migration on rehearsal.**
