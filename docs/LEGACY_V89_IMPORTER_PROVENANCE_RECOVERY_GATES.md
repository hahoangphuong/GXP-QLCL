# V89 — historical importer provenance and recovery closure

## Exact historical source comparison (code evidence)

At base `49f49d6416f58e0fad1142c26962368f5e1931de`, `backend/app/domain/phase2_import.py` assigned **`row.get("assessment_result")`** to both `CaseAssessment.assessment_result` and `InspectionOutcome.outcome_result`. The current Draft PR #755 changes the latter assignment to `row.get("outcome_result")` — the independent `db.ktra.Đ. giá` source field. This establishes a historical **importer mapping defect**, not a per-Case attribution of subsequent DB values or a mandate to update the live DB.

The private VBA export supplies independent source control bindings: `edDKKetqua` at column 12, `edKTKetqua` at column 17, and `edDanhgiaCuoi` at column 28. Control binding is not an immutable source version or row-value witness.

## Qualified read-only cohort (V87 and V88)

Of 1,496 canonical Cases:
- 764 have source `Kết quả` in alternate `inspection_outcome.outcome_result` while the intended `assessment_result` owner is empty.
- 370 have source `Đ. giá` matching `final_evaluation` with a nonmatching primary outcome: **21 empty** and **349 populated/different**.
- Only 1 Case overlaps, so 1,133 distinct Cases show at least one alternate-owner symptom.
- Source KNOWN visits total 1,424; none have canonical `inspection_period_segment` in V87; 269 have both scalar dates, 1,148 partial, and 7 no scalar. No historical segments may be materialized without review.
- V88's read-only `audit_event` query by assessment/outcome child UUID observed no matching events for any of 1,496 Cases. That is **not proof of no edits**; events might be recorded at Case scope, without complete field history, or outside the audit source.

## V89 read-only recovery barriers

The `historical_recovery_review_barriers_disjoint` audit result partitions all Cases into disjoint review buckets:
- `ASSESSMENT_EMPTY_REVIEW_PROVENANCE`: source assessment found at alternate owner but true assessment owner is empty; still needs immutable importer + post-import history proof.
- `GRADE_EMPTY_REVIEW_PROVENANCE`: source grade found in `final_evaluation`, while true outcome owner is empty; does not prove `final_evaluation` is the original grade owner.
- `GRADE_POPULATED_PROTECT_CURRENT`: source grade found at alternate owner but true outcome owner holds a different value; no overwrite.
- `NO_*_ALTERNATE_SIGNAL`: no such indication; do not imply field parity.
- `BLOCKED_CASE_OWNER_NOT_UNIQUE`: owner missing or duplicated; requires independent reconciliation.

The cardinality is checked against 1,496 source Cases, 764 assessment and 370 grade alternate-owner marginal counts. The audit explicitly reports `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0` and `historical_recovery_gate=CLOSED_FIELD_LEVEL_PROVENANCE_AND_SOURCE_VERSION_UNPROVEN`.

These constants are **policy guards**, not data findings. Even empty targets cannot be automatically populated. A future human-approved recovery would require: immutable source row and version; evidence of the original import write to that owner; field-level post-import edit coverage (including non-Case audit paths); current record version/collision check; and explicit per-field authorization. This PR does not create a migration tool or human review ledger entries.

## Qualification

Pin the exact candidate and V1 frozen snapshot SHA, use temporary checkout and rehearsal-only read-only auditor, run V85–V89 regression checks and assert unchanged active release. Report only the aggregate disjoint barrier counts, not Case IDs, raw source values, dates, or audit actors. Keep PR Draft.
