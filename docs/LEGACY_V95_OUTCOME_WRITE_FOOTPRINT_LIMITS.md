# V95 — historic inspection_outcome write footprint review (READ ONLY)

## Qualified baseline and what the old importer does / does not prove

V94 rehearsal VM passed for 1,496 Cases; in the 772 source-end coincidences, **707** source intervals are one day wide and **65** are two–three days wide. All 772 have absent `inspection_outcome.inspected_to_on` and `inspection_outcome.row_version > 1`. This is not proof a migration flipped source start/end.

The exact PR base importer `backend/app/domain/phase2_import.py` takes source parsing's `inspection_period[0]` for `inspected_on` and `inspection_period[1]` for `inspected_to_on`; for known single visits it expects ordered `inspection_period_segment` children. Re-running on existing rows uses collision guard `_assert_fields_match`, so this code is **not evidence that this version produced current legacy discrepancies**. Provenance of the actual earlier deployed importer build remains unverified.

## V95 evidence collection

The read-only parity auditor adds **only** `inspection_outcome.created_at` and `updated_at` to the existing source-cohort query (alongside already fetched `row_version`). Within the exact V94 772-case subset, the `v95_write_footprint_disjoint` aggregate partitions:
- Version 1, 2, 3–5 and >5 (each explicitly marked *not field-level proof*).
- Whether updated_at equals created_at, precedes it (data inconsistency review), is later by less than one day, by 1–7 days, 8–31 days, over 31 days, or has not been loaded.

Only aggregate labels/counts leave the read-only transaction: no Case IDs, event payloads, source dates, exact timestamp, actor or field values.

**Critical limitation:** ORM `TimestampMixin.updated_at` is a SQLAlchemy on-update timestamp, not an immutable, complete DB write audit. It can be affected by SQL operations outside the ORM or historical migrations. `row_version` is optimistic-lock metadata, not the number of authenticated field edits. Neither equality of timestamps nor a high version proves how or why `inspected_on` was populated, or whether it was edited by an operator. The old importer commit is not evidence of the exact originally deployed image.

## Gates

The V95 matrix must sum to the 772 already-qualified V94 source-end coincidence cases. Tests cover 0/positive/negative timestamp gaps, version cohorts, invalid version types, timestamp type and timezone mismatch, false-positive exclusion for source multivisit and persisted children, and the zero-writes contract.

Always emit `v95_timestamps_prove_field_edit=false`, `v95_qualified_importer_build_proven=false`, `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0`, `database_writes=0`. No historical edits, migrations, auto-backfills, merge or deploy. PR #755 remains Draft.
