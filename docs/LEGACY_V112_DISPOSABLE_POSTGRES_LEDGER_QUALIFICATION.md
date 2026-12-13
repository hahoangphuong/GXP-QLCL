# V112 — Disposable PostgreSQL ledger integrity qualification

## Isolation and executable guard

This V112 slice tests the **V111 Draft migration 20261209_0035 only**, never deploys it to rehearsal, production, or the VM. It uses the disposable GitHub Actions PostgreSQL 16 **service database** `gxp_qlcl_test` on `127.0.0.1:5432`, password-checked CI identity, and requires `GITHUB_ACTIONS=true` together with `GXP_V112_DISPOSABLE_POSTGRES=1`. No other PostgreSQL URL is accepted. Within that service the test creates a **random isolated schema** with synthetic parent tables for Case, Site, User and exercises the exact Alembic `upgrade()`/ `downgrade()` operations in that namespace. It deletes that schema with CASCADE after testing. No `alembic upgrade head` is invoked by the V112 test on any application or rehearsal database.

The CI workflow has a dedicated explicit `pytest` step after the existing disposable PostgreSQL service upgrade; it must report **exactly two tests passed with zero skipped/deselected**. Full-suite default collection skips these tests unless the CI-only guard is present.

## Critical integrity properties

- Three intake-only tables retain append-only UPDATE/DELETE triggers on PostgreSQL and on disposable SQLite. The audit cannot be modified in place or silently deleted via ordinary DML.
- `legacy_reconciliation_review_event` has a unique (review, sequence), unique predecessor successor and a composite FK for (review, predecessor) to prevent cross-review linkage. A new BEFORE INSERT trigger checks that the predecessor's sequence is **exactly one less**, so jumps/gaps and cross-review predecessor references are rejected. Event 1 must be `INTAKE_RECORDED`; that event type is disallowed for later events.
- The concurrency test uses **two independent SQL connections and threads** attempting the same (review, sequence) and predecessor. One succeeds; one must fail or time out due to conflict. Exactly one event must remain after the race. This establishes uniqueness for this particular competing scenario, not a general authorization or idempotent business service.
- PostgreSQL rejects fake `APPROVED` review events and `VERIFIED` evidence status, and the real trigger rejects updates/deletes. The downgrade refuses any nonempty ledger. A separate rollback-only transaction tests empty downgrade and re-upgrade, with no persistent change to the isolated schema.
- The V111 read-only snapshot qualification remains **1,496 source / 144 scoped / 748 P3 not probed**, six review routes, 112 folder-name matches, 32 unresolved, no verified documents and no authorized writes.

## Boundaries and open acceptance requirements

This is **database integrity qualification**, not evidence authentication. It does not compute cryptographic digests on source files, open documents, write StorageBindings, establish RBAC or independent reviewer/approver identity, authorize a migration, or apply revision 0035 on a live database. It does not guarantee a global monotonic review ledger, prevent a privileged DB owner from disabling triggers, or authenticate a submitted Case/Site association. These remain explicit future owner-controlled gates.

**PR #755 remains Draft**. V112 CI must finish successfully before claiming PostgreSQL integrity PASS. Do not merge/deploy or grant migration/StorageBinding permissions from this test alone.
