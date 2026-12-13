# V116 — Read-only runtime database privileges, corrected draft migration contract

## V115 CI diagnosis

The V115 candidate `755ece80753bd670287959ed5828cbd8a5286027` **FAILED** overall CI. Its PostgreSQL ledger gate had **2 PASS, 1 FAIL**: the role test attempted `SET ROLE postgres` on a superuser-authenticated CI connection, which does not simulate authenticating as a restricted role and can succeed even after `SET LOCAL ROLE`. The V116 test removes that invalid assertion, verifies the temporary role is `NOSUPERUSER` and is not a member of `postgres`, and retains checked `42501` denial of DDL/DML/TRUNCATE/trigger changes on all three ledger tables.

The full backend shards also failed widely because the SQLAlchemy model's `previous_event_id` was inferred as `VARCHAR`, while its composite FK referenced the native PostgreSQL UUID `id`. The model now explicitly uses `UUID_TEXT_SAFE` for the predecessor, matching both columns; PostgreSQL must validate this through a clean schema build. A small number of older schema/deploy contract tests still asserted the old head `20261125_0034`; they now explicitly expect the *branch draft* head `20261209_0035`. This does **not** authorize a live migration or change the deployed VM revision.

## Read-only catalog inspection

`tools/audit_legacy_reconciliation_privileges_v116_readonly.py` reads only PostgreSQL catalog metadata under a read-only transaction. It reuses the project's guarded `/etc/gxp/runtime.env` parser and enforces **exact database `gxp_legacy_rehearsal`, account `gxp_app`, local database host, and current Alembic revision `20261125_0034`**. If those assumptions differ, the audit blocks rather than searching other databases or applying migrations.

It inspects effective role attributes (superuser, role/database creation, replication, bypass-RLS), CREATE privilege on the public schema, and the presence, ownership and effective SELECT/INSERT/UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER permissions on the three *draft* ledger tables and the existing StorageBinding table. The output is a bounded JSON aggregate of risk flags/counts; **no role name, password, URL, path, Case/Site identifier, document, folder or individual grant** is exported. The code never issues DML, GRANT, REVOKE, migration commands, SMB requests or document reads.

For the unchanged rehearsal head `0034`, ledger tables are *expected not to exist*. They are classified as `NOT_INSTALLED_DRAFT_ONLY` rather than `SECURE`, and a partial schema would be flagged for investigation. Existing StorageBinding INSERT/etc permissions are reported as a count for review and **not** reinterpreted as permission to perform historical reconciliation.

## Qualification

V116 synthetic tests exercise all role attribute flags, 3×6 table privilege risks, owners, absence/partial presence, strict revision/database/read-only fencing and rejection of malformed grants. One-shot SSH qualification script is `scripts/qualify_legacy_reconciliation_v116_readonly.sh`. It runs only from a pinned ephemeral Git checkout; validates the frozen source snapshot digest, runs syntax and pytest if installed, queries only the guarded rehearsal catalog, prints redacted results, and confirms the active release Git HEAD/status/diff did not change. No SQL write or Alembic operation is executed.

The revised branch still awaits successful **current-candidate CI** and separate VM V116 audit. PR #755 remains Draft: no merge, deploy, runtime permission changes or real migration `0035`. A future separately approved rollout must audit actual runtime application, migration, and ledger owner identities and test with a true least-privileged login or trusted authorization boundary, not merely a superuser's `SET ROLE` simulation.
