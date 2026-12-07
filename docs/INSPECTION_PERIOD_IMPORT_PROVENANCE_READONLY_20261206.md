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


## Qualified observation — 06/12/2026 (WSL, exact HEAD)

Run at `f972b6ac28b871f6aac707eef32d7158d0c20044`:
**209/209 focused tests PASS**, read-only IAP query PASS,
all baseline populations matched. QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/f972b6ac28b8-focused-a8VoaOru/receipt.json`.

Result: `gxp_legacy_rehearsal` contains 1,496 Cases, 1,496
Outcomes, 1,496 Case legacy mappings and 0 InspectionPeriodSegments.
All **1,496 Cases and 1,496 Outcomes were created on 09/09/2026 UTC**.
Outcome `updated_at` distribution:

| UTC day | Outcomes | Later than created_at + 1 second |
|---|---:|---:|
| 09/09/2026 | 45 | 0 |
| 12/09/2026 | 1 | 1 |
| 13/09/2026 | 1,450 | 1,450 |

`audit_event` has 2 total records, of which one matching
import/migration terminology is `phase2_import_completed` on
09/09/2026, `entity_type=legacy_workbook_snapshot`, count 1.

**Interpretation:** one large later write-touch cohort on
13/09/2026, not evidence of fields changed. GitHub history for
12–13/09 contains source-bound period and semantic schema work,
plus `tools/apply_db_ktra_reconciliation.py`
(commit `de7d18a3e072102190b1a9faedef2341807e59ef`, dated
13/09/2026), whose documented allowed write envelope
**explicitly excludes period fields and segments**. The
implementation records a protected snapshot of
`inspected_on`, `inspected_to_on`, and
`inspection_period_state` to verify they remain unchanged during
the reconciliation apply. Therefore **its mere presence
does not establish it caused 892 scalar conflicts**; the later
`updated_at` timestamp could reflect separate field changes.
The outcome date values must not be blamed on an execution of
the reconciliation tool without an actual invocation receipt
and contradictory field-level evidence.

`tools/run_phase2_import.py` currently points to a local
SQLite artifact; that code path alone cannot attest the
PostgreSQL import event. The August importer expression
`parse_date(bbkt_reference) or parse_date(inspected_at)`
matches all 892 conflicting scalar values on the pinned source
snapshot, but **no import-run SHA/workbook-at-write digest or
subsequent field-level audit has yet been verified**.

**Evidence level:**
- Confirmed: owner created/updated UTC days, aggregate audit event,
  exact population, code-level historical importer and guarded
  reconciliation contract.
- Supported hypothesis: an older bbkt-first import expression
  could explain scalar values; a 13/09 non-period reconciliation
  could explain later Outcome timestamps.
- Not established: causal attribution, execution identity/SHA,
  whether these tools were actually applied to the same database,
  or authorization to modify historical records.

`historical_importer_commit_confirmed=false`,
`scalar_write_root_cause_confirmed=false`,
`write_authorized=false`, `database_mutated=false`.
All 1,007 blocked remain `DO_NOT_MIGRATE`;
PR #754 and #752 remain Draft.
