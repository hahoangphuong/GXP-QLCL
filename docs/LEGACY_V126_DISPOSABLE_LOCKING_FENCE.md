# V126 — CI-only execution fence for draft RBAC locking assessment

## Prior evidence

On V125 candidate `3f31d2681b0054704bbc0206a8ecc6c33638130f`, `backend-postgres-gates` completed SUCCESS with **9 PostgreSQL grant/role/phantom-lock tests PASS**, **2 V119 idempotency tests PASS**, and **21 V121 read-only identity/RBAC tests PASS**. The complete multi-job workflow had not yet completed; no overall CI SUCCESS was asserted.

## Risk identified

The V122–V125 `inspect_locked_review_candidate` prototype used PostgreSQL `SELECT FOR UPDATE`, which **acquires row locks and cannot run in a read-only transaction**. The service was deliberately non-routed and always returned `allow_write=false`, but accepted *any* PostgreSQL Session connected to *any* database. It could therefore accidentally hold locks on rehearsal if imported and called by other code. Non-routed alone is insufficient isolation.

## V126 protective change

`backend/app/services/legacy_reconciliation_review_lock_v122_offline.py` now refuses execution unless both **`GITHUB_ACTIONS=true`** and **`GXP_V122_DISPOSABLE_POSTGRES=1`** are explicitly set, and checks `SELECT current_database()` in the current transaction for the exact allowed database name **`gxp_qlcl_test`** before reading or locking business actors or grants. Outside that configuration it raises an explicit `BLOCKED=V126_...` exception; no rollback-side application data writes are authorized. The service continues to reject a non-PostgreSQL Session, a session without a caller-owned transaction, a dirty Session, or an untrusted identity context.

Two new parameterized PostgreSQL cases deliberately disable the CI marker or disposable opt-in and assert an immediate refusal. The specialist PostgreSQL gate now requires **11 tests PASS, 0 SKIP**, alongside prior V111–V125 gates. No runtime environment variable has been installed on the rehearsal VM and no API route has been added.

## Important residual limitations

- Environment variables and database name are **safety tripwires, not cryptographic attestations**; privileged process operators could set them. The prototype must remain unrouted, untrusted and deny-all regardless.
- A caller-constructed `AuthenticatedUser` with `auth_mode='google_oidc'` does not prove JWT signature, verified request dependency, independently granted review rights, document provenance, or trusted approval.
- The ability to lock existing permission rows does not close all missing-row/catalogue phantom gaps. The outcome remains `allow_write=false`.
- V126 does not make real schema changes, change `gxp_app` grants, run Alembic `0035` on rehearsal, open StorageBinding, touch Synology, merge PR #755 or deploy. All newly written fixtures reside exclusively in ephemeral GitHub Actions PostgreSQL schemas.

The **current final candidate** must pass the eleven-test PostgreSQL gate plus the full CI workflow before qualification may be recorded.
