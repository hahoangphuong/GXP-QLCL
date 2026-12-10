# V154 — 369 FinalEvaluation coincidences: owner-wide metadata limits

## Direct historical source finding

Inspected `backend/app/domain/phase2_import.py` at `61410361e44d`, `4160bbfcacb2`, and `66bf1dfab0fe` (same blob SHA `5d569aa5ea0b2c8759b2cb1515beed69ed523d17`). The file maps `assessment_result` to both CaseAssessment and InspectionOutcome, but **contains no `final_evaluation` identifier** in any of those three commits. Therefore the importer file does **not** demonstrate that it populated the 369 coincident FinalEvaluation values, and the later writer remains unidentified. This is negative evidence limited to the inspected file and commits, not proof no other writer existed.

## Rehearsal evidence objective

The exact V153 private aggregate SHA is `ca4804d34c05f283c0782009bf1e274cfbf5d9ea55e6221cba476ffa108e321f`. V154 replays V153 on the current 1,496 Case records within **one repeatable-read, read-only transaction** and blocks if any V153 aggregate has drifted. Only then does V154 partition the 456 cases where source `Đ. giá` matches `final_evaluation`: 369 primary Outcome empty, one primary Outcome populated/different (protected), 86 primary Outcome also matches source.

For each group, inspect `inspection_outcome.created_at`, `updated_at` and `row_version` as owner-level metadata, aggregate by UTC creation/update date relationship to 09-Sep and row-version band. Do not expose dates, user IDs, value strings, case UUIDs, paths, SQL connection strings or audit payloads. Row-version >1 and updated_at after original creation do NOT identify which field changed, who changed it, why or what the previous value was. They are triage signals, not evidence sufficient to repair.

Source V143, V151 packet and V153 report remain SHA-pinned. No row-level data on GitHub. Status remains BLOCKED, original execution identity unknown, no update, migration, approval, merge or deployment.
