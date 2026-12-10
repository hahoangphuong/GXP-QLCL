# V131 — In-memory-only four-actor canonical DB/RBAC assessment

V130 qualified predecessor, once complete, is the sole basis for this V131 work. V131 does not alter production paths.

This adds a **non-routed, SQLite `:memory:`-only** assessment of four caller-supplied actor candidates against canonical `AppUser`, `AppUserRole`, `RbacRolePermission`, and `RbacPermission` rows and distinct proposed role permissions. Each candidate must have one active subject match, an exact canonical user ID and case-insensitive canonical email, plus an **explicit** role-to-permission mapping in the synthetic current database. Role claims in the request are ignored. An in-memory database gate forbids evaluating rehearsal/production PostgreSQL.

Four proposed permissions are `legacy_reconciliation.intake_submit`, `legacy_reconciliation.evidence_review`, `legacy_reconciliation.supervisory_approval` and `legacy_reconciliation.source_verify`. These are **synthetic test catalog entries only**; no application role is granted or provisioned.

Exactly **32 isolated memory-DB cases** cover four matching account/grant rows, 4 each wrong subject/email/user ID/inactive actor/role membership revoked/permission grant revoked/permission code changed, plus 3 pending-ORM-session cases. Regardless of all four matches and grants, output is untrusted and **always** denies ledger writes/approval and StorageBinding. No real Google OIDC token, independent human or original evidence is authenticated here.

V131 gate requires **32 PASS, 0 SKIP** alongside all V111–V130 gates. No APIs, migration 0035 on rehearsal, real DB role changes, storage ownership changes or deployment. PR #755 stays Draft.
