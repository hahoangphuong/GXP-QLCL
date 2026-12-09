# V113 — PostgreSQL TRUNCATE-resistant append-only ledger (draft)

## Why the V112 gate needed hardening

PostgreSQL `TRUNCATE` does **not** fire row-level DELETE triggers. A table with only `BEFORE UPDATE OR DELETE` triggers can still lose all its review history if the database role is allowed to truncate it. That is inconsistent with the intended V111/V112 append-only evidence ledger. V113 closes this **specific DML bypass**.

The draft revision `20261209_0035` now creates one `BEFORE TRUNCATE FOR EACH STATEMENT` trigger on each of `legacy_reconciliation_review`, `legacy_reconciliation_evidence`, and `legacy_reconciliation_review_event`. They reuse the existing `legacy_reconciliation_reject_mutation()` function. The empty-only downgrade drops those triggers before removing the function. Disposable SQLite tests still check the six row-level UPDATE/DELETE triggers plus the event-chain insert trigger; SQLite has no TRUNCATE statement.

## Qualification

The GitHub CI V112 PostgreSQL-only integration now also verifies all three TRUNCATE blockers exist in the isolated schema and that attempted TRUNCATEs raise `LEGACY_RECONCILIATION_APPEND_ONLY`. Its migration roundtrip no longer uses TRUNCATE as a shortcut on the populated test schema; instead it creates a separate **empty random schema** in the same CI disposable database, executes upgrade/downgrade/reupgrade there, then drops that test schema. The populated schema must retain its synthetic events, including the concurrent writer test.

The V112 negative scenarios still cover duplicate review-event sequence, cross-review predecessor rejection, source event order, disallowed `APPROVED` or `VERIFIED` assertions, row-level UPDATE/DELETE blockers, and failure to downgrade any nonempty ledger. CI must report exactly two PostgreSQL integration tests passing without skips.

## Explicit limits

No write APIs, document authentication, role permissions, StorageBinding migrations, real data backfill or real DB upgrade are enabled. A sufficiently privileged DB administrator can still disable triggers or modify schema; enforce least privilege and an external tamper-evident audit ledger before any actual business rollout. V113 does **not** assert approval or tamper-proof operation, merely a tighter append-only database integrity contract.

Do **not** apply migration 0035 to rehearsal or production for qualification. PR #755 remains Draft until the latest candidate CI completes successfully and separate owner approval authorizes any future runtime rollout.
