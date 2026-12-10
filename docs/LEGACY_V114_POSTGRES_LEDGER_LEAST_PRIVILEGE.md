# V114 — Ledger PostgreSQL least privilege and PL/pgSQL CI repair

## Verified cause of prior CI failure

PR #755 CI at V113 candidate `f7088dd97aefa486707537a0d7ada3870047cac8` **FAILED**. The PostgreSQL job failed at `Validate Alembic upgrade`: SQLAlchemy `sa.text()` altered the PL/pgSQL dollar-quoted `$$` function delimiter when issuing `CREATE FUNCTION legacy_reconciliation_check_chain()`, leaving an invalid `AS $` block. V114 switches both PL/pgSQL function-definition statements to `op.get_bind().exec_driver_sql()` (raw driver SQL); ordinary DDL remains handled through Alembic. This fix has NOT yet received a successful V114 CI result.

## V114 security gate: CI-only separate PostgreSQL role

A third PostgreSQL integration test uses the **existing random test schema** created inside the disposable GitHub Actions PostgreSQL database `gxp_qlcl_test`, and creates a one-off `NOLOGIN` operational role with `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, and `NOREPLICATION`. The fixture grants only schema `USAGE` and `SELECT` on the three proposed ledger tables. It explicitly does **not** grant table INSERT/UPDATE/DELETE/TRUNCATE, schema CREATE, table ownership, trigger control, or role administration. SQL `SET LOCAL ROLE` simulates a normal app role and checks actual `current_user` and `has_table_privilege`.

Under that restricted identity the test must receive PostgreSQL `42501 insufficient_privilege` when it attempts:

- CREATE TABLE in the ledger schema;
- ALTER TABLE to disable triggers or DROP the ledger table;
- INSERT, UPDATE or DELETE ledger data;
- TRUNCATE the ledger table.

Every denied attempt is independently rolled back. The test checks the three ledger tables still exist, then explicitly revokes its temporary SELECT/USAGE grants and drops the one-off CI role. The schema fixture itself remains isolated and is deleted after the tests. The CI gate now requires **exactly three** PostgreSQL tests PASS with zero skips.

## Assurances and limits

This checks **a least-privilege test role**, not production permissions. It does not change `app_user`, canonical application RBAC, runtime DB grants, actual DB owners, `gxp_legacy_rehearsal`, Synology, inspection decisions, or StorageBindings. No live migration or actual reconciliation approval is authorized. A DB owner/superuser can still bypass PostgreSQL triggers. Deploying this schema or granting live privileges requires separate authorization and a privilege audit, with an independently reviewed rollout/rollback procedure.

**PR #755 remains Draft**, and V114 PostgreSQL PASS is pending the latest candidate CI. Do not describe the database as tamper-proof or the evidence references as authenticated.
