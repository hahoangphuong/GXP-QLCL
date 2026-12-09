# V122 — PostgreSQL locking assessment for canonical Google subject and current RBAC

## Prior qualification

On V121 candidate `484e0cb49dabd76a80d81100880da9acf89f759f`, the following CI jobs were **SUCCESS** when checked: `backend-postgres-gates`, `b6-postgres-integration`, `cross-head-integration`, `frontend`, `hygiene`, `backend-pytest-shard (0)`, and `backend-pytest-shard (1)`. Shard (2) was still running; no overall CI SUCCESS should be inferred.

## Intent

V121 introduced a non-routed read-only subject/role assessment using `AuthenticatedUser` and canonical `AppUser` and RBAC tables. V122 adds **transactional freshness/locking on PostgreSQL only**, with no production writer. It is a design probe: the caller-constructed `AuthenticatedUser` remains forgeable and an `auth_mode='google_oidc'` string by itself **does not authenticate a token or grant permissions**.

`backend/app/services/legacy_reconciliation_review_lock_v122_offline.py` defines `inspect_locked_review_candidate`. It requires a **clean**, caller-owned SQLAlchemy Session already in a PostgreSQL transaction. It rejects non-PostgreSQL sessions, absent caller transaction, non-Google-OIDC contexts, missing subject/email, inactive/ambiguous subject mappings and mismatched canonical email.

Within that external transaction, the service:

- selects the one active `AppUser` by exact stable `external_subject` using `SELECT FOR UPDATE` to stabilize actor status/email;
- locks matching `AppUserRole` rows;
- fetches only **explicit** current `AppUserRole → RbacRolePermission → RbacPermission` grants for `legacy_reconciliation.evidence_review` or `legacy_reconciliation.supervisory_approval`, locking matching grant rows `FOR UPDATE` until the caller closes the transaction;
- returns a **redacted status**, and **always** `allow_write=false`, zero ledger/StorageBinding writes, no claim to have cryptographically verified OIDC, no trusted request provenance, no verified original evidence, no independent supervisory approval and no Case–Site reconciliation authority.

**Important:** `SELECT FOR UPDATE` is a locking read, and PostgreSQL cannot execute it in a `READ ONLY` SQL transaction. The service contains no INSERT/UPDATE/DELETE, but must be used only in an isolated CI transaction for now. In particular, do **not** run it against rehearsal to treat a caller-supplied identity as trusted, and do not add it as an HTTP route or authorization guard.

## New disposable PostgreSQL qualification

`tests/test_legacy_reconciliation_v122_disposable_grant_lock_postgres.py` builds five canonical RBAC tables with synthetic identities inside a randomly named schema of the local GitHub Actions PostgreSQL service `gxp_qlcl_test`. Three tests demonstrate:

1. With assessment holding a grant-row lock, a second PostgreSQL transaction attempting to revoke/rebind that grant gets SQLSTATE `55P03` (lock timeout). Once the first transaction closes, the change commits and a fresh assessment sees the grant is absent. No event is written.
2. Header-stub, IAP context, forged subject and mismatched email all fail closed.
3. No caller-owned transaction or a Session containing pending ORM mutations fails closed before executing authorization SELECTs.

The random schema is destroyed at teardown. No production data, application roles, StorageBinding, migrations or Synology files are accessed. GitHub CI must report **exactly three V122 PostgreSQL tests PASS, 0 SKIP** as well as all V117–V121 gates and full backend shards on the same final candidate.

## Remaining trust/rollout barriers

This design is not a complete transactional writer, OIDC verifier or independent approval flow. A future approved implementation must connect the already-verified Google OIDC request dependency to a server-controlled actor/session boundary, prevent replay and concurrent stale authorization, enforce independent reviewer/supervisor and evidence provenance, and use database ownership isolation. **Do not merge PR #755, apply migration 0035, GRANT/REVOKE on rehearsal, change StorageBinding or expose a write endpoint** without a separate explicit approval and successful qualifications.
