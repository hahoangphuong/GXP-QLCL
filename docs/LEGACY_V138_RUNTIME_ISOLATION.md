# V138 — Migration owner fencing and runtime import isolation

V137 baseline 5d7150ea79ae5280b38020f5600475ee12d99276 passed all ten jobs in run 48299502942.

## Findings
The draft 0035 migration previously blocked rehearsal by name and the gxp_app role, but allowed other PostgreSQL database names and did not apply the guard to downgrade. Both directions now enforce the same owner fence before DDL or ledger reads. Only the existing CI database name gxp_qlcl_test is accepted for PostgreSQL, except gxp_app remains denied. Unsupported dialects fail closed; existing SQLite schema-test compatibility is preserved. Database name is not attestation of server identity; this remains a draft and must not be applied operationally.

## Architecture qualification
An AST regression scans backend/app Python sources for direct imports, from-imports and literal dynamic module names referring to experimental reconciliation modules. Only explicitly listed dependencies of four non-routed probe owners are permitted. The schema model remains available for metadata registration. The detector does not prove absence of arbitrary computed dynamic imports, generated code, raw SQL or external clients. Existing disposable PostgreSQL grants/trigger tests remain necessary; no live privilege assurance is claimed.

No new revision, no operational migration, no changes to database privileges, runtime endpoints, ledger, StorageBinding, NAS or deployment. PR remains Draft.
