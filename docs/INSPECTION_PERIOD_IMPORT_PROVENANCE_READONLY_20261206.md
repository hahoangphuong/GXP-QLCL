# Inspection period importer — provenance audit, read-only

**Purpose:** distinguish historical code-expression compatibility from actual
database write provenance, without modifying any owner data.

## Verified inputs and source findings

- Verified WSL commit `281a89ee5fb414802c2e22fb2ea86a92fc8614c8`
  produced **189 PASS** and 1,533-row audit. The August legacy
  importer expression matched all **772 end-as-start** and all **120
  other-start** scalar conflicts. Specifically all 772 had parseable
  `bbkt_reference` matching the source inspection end.
- This provides strong expression compatibility, **NOT actual import
  execution/actor/deployment proof**.
- A repository history read confirmed `phase2_import.py` at
  `80e9fb643b5a88953c9eb1fb390de32922078c24` and
  `198717de44119ac6d2dcce6911d54a99e7e53b27` uses
  `parse_date(bbkt_reference) or parse_date(inspected_at)`.
  By `519741de4690fa6ba5860d4f0e51eaeb469e58de`, its
  single-visit parser maps source start/end.
- `tools/run_phase2_import.py` currently targets local SQLite
  `artifacts/phase2/staging_readonly.db`, **not proof of which importer
  wrote the rehearsal PostgreSQL database**.

## Batch XXIV — aggregate timestamp and audit evidence

`tools/audit_inspection_period_import_provenance_iap.py` reads only
`gxp_legacy_rehearsal` through a PostgreSQL transaction opened
`READ ONLY`, with `statement_timeout=30s` and `lock_timeout=5s`.
It requires the exact database name and a `READ_ONLY_CONFIRMED`
attestation; calls neither INSERT nor UPDATE, nor other DML/DDL.

The probe retrieves counts and UTC-day histograms only for the
`case` and `inspection_outcome` creation and
`inspection_outcome` update timestamps, plus a grouped count by
day/action/entity_type of `audit_event` rows whose action or
entity_type mentions `import` or `migration`.
No per-case UUID, personal actor, raw audit payload, old/new values
or document content is included.

Every result must match pinned baseline owner cardinalities:
**1,496 Cases, 1,496 Outcomes, 1,496 Case legacy mappings,
0 period segments**. Row/time/audit histogram sums must match total
row counts. If database, baseline or grouping differs, fail closed;
do not reinterpret as success.

### How to interpret the receipt

- Large owner creation batches on particular UTC days indicate
  **when records were stored or replayed**, not which SHA or
  spreadsheet produced them.
- `updated_at > created_at + 1s` indicates a later timestamp,
  **not what field changed**. Timestamp mixins are not a substitute
  for field-level event provenance.
- An audit action of type `import` / `migration` is a potential
  lead, not a trustworthy code revision marker. No matching audit
  event does not prove that importing did not happen.
- Import execution commit, source workbook SHA and API user action
  remain **unconfirmed** until cross-checked with independent
  deployment receipts / job logs / revision metadata or signed
  manifests from the execution time.
- The probe is not designed to and does not replace the independently
  verified 1,533-row source/owner manifest. Its timestamp-only
  evidence has a separate validity boundary.

## Safety and status

Batch XXIV needs one WSL combined offline test run followed by one
IAP read-only aggregate probe. Only the aggregate JSON should be
shared for discussion, not original raw rows or private files.
`historical_importer_commit_confirmed=false`,
`scalar_write_root_cause_confirmed=false`, `write_authorized=false`,
`database_mutated=false`. 1,007 cases stay
`DO_NOT_MIGRATE`; 526 candidates still require human approval.
PR #754/#752 remain Draft. No migration or DB correction is
authorized by this evidence.
