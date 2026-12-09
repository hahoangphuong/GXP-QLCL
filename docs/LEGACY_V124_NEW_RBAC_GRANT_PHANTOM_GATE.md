# V124 — New-grant phantom and permission-catalog locking (disposable PostgreSQL only)

## Prior V123 status

V123 candidate `2ac1355214fe9785cbf133db51cd443973f99f91` had the PostgreSQL specialist gate, both completed backend shards (0/1), frontend, hygiene, cross-head, and B6 PostgreSQL jobs marked **SUCCESS**, but full CI was **not yet complete** while backend shard (2) was in progress. Passing individual gates never implies an overall CI success.

## Identified read-consistency gap

V122–V123 locked the currently matching `AppUserRole`, `RbacRolePermission` and `RbacPermission` rows while inspecting a claimed Google OIDC identity in the test database. However, when a role had **no matching grant**, a query over joined grants returned zero rows, so it locked no permission rows. Another transaction could attempt to **insert a new grant** referencing the existing `RbacPermission` row. A missing grant row is not protected merely by `SELECT FOR UPDATE` of existing joined grants.

V124 adds a separate locked `SELECT` of the **existing catalogue rows** for the two proposed review permissions, before the grant join. Under PostgreSQL foreign key enforcement, concurrent INSERT of a new `RbacRolePermission` referencing the locked permission row needs a key-share lock, which conflicts with the transaction's `FOR UPDATE`. This is explicitly tested with SQLSTATE `55P03` on a short lock timeout, followed by successful INSERT after release and fresh assessment observing the newly committed grant. All inserted rows exist only in the randomly named GitHub Actions service schema and are removed.

## Honest guarantees and limitations

The redacted assessment reports:
- `permission_rows_locked_in_caller_transaction` true only when actual joined grants existed;
- `explicit_grant_rows_observed` and `known_permission_catalog_rows_locked` as counts of real observed rows;
- `catalog_insertion_gap_still_possible=true`, because an **absent catalogue permission** cannot be locked, independent role changes may use different SQL patterns, and this is not a general serializable authorization protocol;
- `allow_write=false`, zero authorized ledger/StorageBinding writes, `trusted_request_dependency_verified=false` and no authenticated supervisor/document verification.

This change does **not** lock imaginary grants, does not solve all forms of phantom insert or privilege escalation, and does not authenticate JWTs or create an event-writer service. The test now establishes missing-grant conditions independently of other tests and restores the original fixture grant for repeatability.

CI `backend-postgres-gates` now requires exactly **seven** V122–V124 PostgreSQL lock tests PASS with zero skips, in addition to the prior V111–V121 gates and full CI. Nothing in this experiment authorizes actual `GRANT`, `REVOKE`, Alembic revision 0035 execution, live OIDC changes, StorageBinding updates or NAS access.

PR #755 stays Draft, no merge/deploy, and no change to `gxp_legacy_rehearsal` or `gxp_qlcl`.
