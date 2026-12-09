# V90 — legacy audit-event scope reconciliation (READ ONLY)

## Verified original importer marker semantics

The original source importer in `backend/app/domain/phase2_import.py` calls `_ensure_audit_event` to persist a **single migration-workbook marker**, when enabled:

- `action = phase2_import_completed`
- `entity_type = legacy_workbook_snapshot`
- `entity_id = Danh sach Kiem tra GPs.xlsb`
- `actor_type = MIGRATION`

This is *not* one audit_event per Case or assessment/outcome child. Hence the V88 VM result (zero observed events for each child UUID across all 1,496 Cases) is consistent with source behavior, not a proof of no modifications. Other runtime actions may emit Case or child events; absence from this table does not establish a complete field history.

## Added evidence scopes

The V90 auditor obtains a matching event count by Case UUID, as well as existing child owner UUID counts, in one bounded source-scoped read-only SQL query. It also checks the exact workbook import marker signature **as an aggregate** in the same read-only repeatable-read transaction. No event payloads, actors, Case IDs, dates, source values or individual event content are exported.

The new `audit_scope_reconciliation_disjoint` matrix maps each independent V86 owner-overlap cohort to:
- `CASE_EVENT_PRESENT`, `NO_CASE_EVENT_OBSERVED`, or `CASE_ID_MISSING`;
- `CHILD_EVENT_PRESENT` or `NO_CHILD_EVENT_OBSERVED`.

The disjoint matrix sums to 1,496, and each cohort marginal must match the previously qualified V86 partition. Separate `workbook_import_marker_events` (integer count, including zero) reports the independently observed workbook marker. This is **not** per-Case evidence. Test-only `CASE_NOT_QUERIED` is never a valid completed VM result.

The unchanged read-only recovery barriers explicitly report `historical_auto_recovery_eligible=0` and `historical_writes_authorized=0`.

## V89 baseline

The V89 rehearsal run passed with 1,496 Cases and disjoint review barriers: 763 missing assessment values with alternate-owner coincidence, 21 missing grade values with final-evaluation coincidence, 348 populated different outcomes protected, 1 overlapping protected case, 363 without either alternate-owner signal. V85–V89 regressions passed, database writes zero, active release unchanged.

## Limitations / next evidence

Audit event existence is not a field-level edit proof. The workbook marker does not demonstrate which importer version actually ran, which rows it wrote, or whether operators edited particular fields later. Any recovery proposal must rely on source-version-bounded importer history, immutable field-level change records, record-version validation and approval.

No backfill of assessment_result, outcome_result, inspection_period_segment or historical decision/minutes data is authorized. This V90 branch remains draft, with no migration or deployment.
