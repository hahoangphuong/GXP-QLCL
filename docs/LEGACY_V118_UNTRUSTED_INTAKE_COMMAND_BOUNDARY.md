# V118 — Untrusted intake command boundary (design-only, deny every write)

## Intent and relationship to V110–V117

V110 defined in-memory, untrusted review proposals; V111–V117 introduced a **draft**, not-live SQLAlchemy/Alembic ledger and isolated PostgreSQL integrity/role tests. V116's actual VM read-only audit confirmed that `gxp_app` owns the existing `storage_binding` table and can CREATE in public, while the three ledger tables were not installed in rehearsal. None of the versions is an authenticated evidence writer or a supervisory approval service.

V118 introduces `tools/legacy_reconciliation_intake_v118_offline.py`, a **pure Python input-contract** for a *future* guarded review writer. It defines immutable typed drafts:

- `DraftIntakeCommand`: claimed canonical Case/Site UUIDs, exact frozen snapshot SHA256, one of six permitted audit review routes, claimed actor UUID and idempotency key.
- `DraftEvidenceCommand`: claimed review UUID, one of four reference types, claimed content digest, short source-system identifier and opaque source reference; it **does not read or hash document bytes**.
- `DraftReviewEventCommand`: claimed review UUID, sequential event number, preceding event UUID when applicable, one of five non-approval event kinds, rationale, claimed actor and idempotency key.

`validate_draft` validates **only input syntax and the frozen cohort contract**. It returns a privacy-safe summary indicating explicitly `actor_authenticated=false`, `source_document_verified=false`, `case_site_lineage_verified=false`, `rbac_verified=false`, `ready_for_persistence=false` and zero authorized writes. A key or a claimed UUID is never a verified user identity, approval, lineage or license to mutate.

`fingerprint_draft` computes a deterministic SHA256 of the untrusted command for *offline differential tests only*, not a cryptographic signature, verified source checksum, durable reservation, replay prevention or server-issued idempotency token.

`review_write_decision` **denies all requested mutations**: intake/evidence/event INSERT, UPDATE, DELETE, TRUNCATE, ALTER OWNER, APPROVE, MIGRATE and CREATE STORAGE BINDING. Unrecognized actions raise a fail-closed exception. There is no database connection, API route, permission installation, migration execution, SMB call, StorageBinding interaction or persistent state.

## CI contract

`tests/test_legacy_reconciliation_intake_v118_offline.py` adds positive shape examples and a broad negative matrix across invalid UUIDs, snapshots, physical-site routes, evidence types, caller claims, path-like source references, event chronology, forged approval/migration states and all classes of direct writes. Valid syntax must still yield `ready_for_persistence=false`, and results must not disclose user/Case/Site references. The test does not substitute for integration against an actual identity provider or PostgreSQL service.

V117 isolated PostgreSQL five-test role separation gates remain required and must pass before any downstream runtime write design is considered. V118 is an offline contract only: **not an operational writer**.

## Missing controls for any future authorized service

1. Authenticate an actual actor and session; fetch role and permission grants from independently trusted RBAC, not caller claims.
2. Independently validate Case–Site ownership and source provenance. A claimed digest is not authenticated bytes; document access requires a separately authorized scope.
3. Use transaction-scoped, server-reserved idempotency with replay conflict detection and atomic event sequence enforcement, not client-provided tokens alone.
4. Keep ledger owner/DDL migrator separate from app runtime; expose only narrowly scoped append-only stored procedures with explicit verified identity and audit recording.
5. Obtain genuinely independent reviewer and supervisor approvals. Do not promote pending evidence to verified, grant migration approval, or create StorageBinding through a caller-supplied approval field.

The branch remains Draft PR #755; do not merge, deploy, run migration 0035 against `gxp_legacy_rehearsal`, modify `storage_binding`, change live grants, or access Synology files. V118 generates **zero** historical storage mutations and is not an authorization to begin them.
