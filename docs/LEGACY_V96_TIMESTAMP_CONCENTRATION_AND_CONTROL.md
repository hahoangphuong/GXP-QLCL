# V96 — UTC write-window concentration, independent control cohort (read only)

## Baseline

V95 VM qualified 1,496 legacy Case records; **772** have start scalar equal to source end, absent end scalar, version 2 and updated timestamp 1–7 days after created timestamp. The remaining 120 V93 singleton start-only offset cases (41+53+24+2) form a **comparison cohort**; they are not a clean control proving absence of other edits. The GitHub V95 workflow was not yet complete when V96 began; do not infer CI status from VM PASS.

## V96 classification

The V96 auditor compares *UTC* created and updated time concentration, separately for exactly 772 end coincidences and the 120 independent start-only offset cases. It computes source-cohort membership using the existing frozen snapshot parser; it never supplies a start/end correction.

For each cohort, V96 reports only:
- number of source Cases having loaded comparable timestamps;
- number of distinct UTC created days and hours; number of distinct UTC updated days and hours;
- highest number of records within any single created or updated day/hour;
- highest number within any identical (created day, updated day) pair and within any (created hour, updated hour) pair.

It never exports timestamp keys, exact times/dates, time zones, Case IDs, field values, actor identifiers or individual event data. Because these are maximum-count statistics, **same-day/hour concentration cannot establish a common SQL transaction, batch run, actor, or edited field**. The separate control cohort provides context only.

The auditor fails closed for timestamps of incorrect types or incomplete timezone-aware pairs; existing pure synthetic tests with no loaded timestamps get explicitly counted in `v96_timestamp_not_loaded`, while the rehearsal VM qualification must require zero missing windows for both 772 and 120.

## Code-path evidence and limits

The PR base importer `backend/app/domain/phase2_import.py` assigns `inspected_on` from the first source segment start, `inspected_to_on` from its end, and materializes source-ordered segments. The observed historical values are therefore **not explained by the base importer implementation alone**. `InspectionOutcome` uses SQLAlchemy `VersionedMixin` with optimistic versioning and `TimestampMixin` with `updated_at` on ORM update. Without an immutable historical release identifier, complete change log or DB statement evidence, these mechanics do not attribute the 772 date differences to any particular writer.

Follow-up investigation should use any retained, authenticated migration manifest/DB migration execution log/deployment image digest and bounded audit-log correlation as independent evidence. Do not invent them when missing.

## Release barriers

`v96_concentrated_windows_prove_common_writer=false`, `v96_historical_write_operation_proven=false`, `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0`, and `database_writes=0` unconditionally. No migration, backfill, merge or deployment; PR #755 remains Draft and active release untouched.
