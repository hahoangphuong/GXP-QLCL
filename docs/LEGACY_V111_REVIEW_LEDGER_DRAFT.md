# V111 — Draft append-only reconciliation review ledger (no runtime activation)

## Baseline / boundary

This is an experimental Draft-PR-only data model and Alembic revision `20261209_0035` (parent `20261125_0034`). **The revision has not been applied to the rehearsal VM or any live database.** V102–V110 remain read-only against the frozen 1,496-source-Case snapshot. V110 qualified 144 scoped P1/P2 Cases: 112 metadata-only candidate folders and 32 unresolved Cases; 748 P3 remain excluded from SMB probing. Metadata classifications do not authenticate a document, Case lineage or permissions.

V111 code adds three **intake-only** tables to canonical SQLAlchemy metadata and a draft migration:

| Draft table | Intent and allowed state |
| --- | --- |
| `legacy_reconciliation_review` | Immutable Case/Site/snapshot/route intake; unique (Case, snapshot); initial status forced to `AWAITING_INDEPENDENT_EVIDENCE`; intake version fixed at 1. This does **not** independently prove Case–Site linkage. |
| `legacy_reconciliation_evidence` | Append-only unverified document/source *reference*, claimed SHA256, evidence kind and recording identity. Verification status is constrained to `UNVERIFIED`. Neither checksum nor source is authenticated by insertion. |
| `legacy_reconciliation_review_event` | Append-only sequenced review-note and rejection events with actor identity and non-empty reason; unique per-review sequence and unique successor reference. Only `INTAKE_RECORDED`, `EVIDENCE_REFERENCED`, `REVIEW_REQUESTED`, `REVIEW_REJECTED`, `REVIEW_NOTE` events are allowed; no approval or migration events. |

PostgreSQL and disposable SQLite migrations include explicit UPDATE/DELETE rejection triggers for all three tables. The downgrade refuses to drop any nonempty ledger. There is **no backfill** and no seed of any historical Case/StorageBinding. This draft never writes `storage_binding`, legacy dates, inspection decisions or files.

## Technical qualification

The V111 tests cover disposable SQLite migration upgrade/downgrade, empty-table creation, CHECK/UNIQUE constraints, fake `APPROVED`/ `VERIFIED` inserts, append-only UPDATE/DELETE denials, sequence conflicts, refusal to drop populated tables, and model metadata registration. SQLite is a test double; it does not establish PostgreSQL trigger behavior until a separately authorized disposable PostgreSQL qualification. The V111 live source-audit module inherits V102–V110 and only appends aggregate design flags; it **does not invoke Alembic or inspect/apply the live schema**.

V111 reports exactly 144 review proposals, 112 metadata candidates, 32 unresolved, zero entries persisted, zero writes/migrations/StorageBinding approvals, zero additional SQL or SMB over V110. Source folder names, paths, Case IDs, Site identifiers, document metadata and decisions are not printed. Use the existing pinned snapshot SHA `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`.

## Independent acceptance requirements not implemented

- Authenticated case and site ownership must be independently established before evidence is accepted. A Case FK and Site FK alone cannot verify the association.
- Real source documents require authorized read, independently recomputed hash, provenance verification, and operator assessment; a claimed digest is never proof.
- Two distinct active authorized operators must perform review and approval with independent roles; existing `manager` or `admin` permissions do **not** imply reconciliation approval. New permissions proposed in V110 are not created or granted here.
- Genuine append-only audit integrity needs an authoritative actor/session, real transaction-scoped monotonic event ordering and cross-review previous-event lineage validation at an approved write boundary; SQL UNIQUE and FK constraints by themselves do not implement the complete workflow.
- A separate transactionally revalidated binding write gate with concurrency checks and a non-repudiable approval record is required for any future write. V111 has no API or service for this.

## Release policy

PR #755 remains **Draft**. Do not apply revision 0035 to `gxp_legacy_rehearsal`, production or `gxp-web-prod` in V111 qualification. Do not merge/deploy or treat the schema, claimed evidence or review labels as authorization. Check CI and disposable test results first; any future migration application requires an independently approved rollout and rollback plan. The migration's direct lineage and naming must be reconciled with `main` at deployment time.
