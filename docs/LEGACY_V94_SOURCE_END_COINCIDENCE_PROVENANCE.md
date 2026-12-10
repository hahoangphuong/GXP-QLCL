# V94 — source-end coincidence provenance limitations

## Baseline from qualified V93

V93 CI and rehearsal read-only qualification passed for 1,496 Cases. Of 1,424 source-known visit rows, 892 have mismatching singleton scalars, of which **772** have `inspection_outcome.inspected_on` equal to the **source visit end date** instead of the start date. Other scalar offsets: 41 at 1–7 days, 53 at 8–31 days, 24 at 32–366 days, 2 over 366 days. No historical data was changed.

## Independent importer code evidence

The exact PR base `49f49d6416f58e0fad1142c26962368f5e1931de` of `backend/app/domain/phase2_import.py` assigns `inspected_on = inspection_period[0]` and `inspected_to_on = inspection_period[1]`, where `inspection_period` is the source parser's ordered single-visit start/end. Thus **the inspected-on=end coincidence is not explained by this code version alone**. Do not claim an importer root cause until the exact deployed historical importer and immutable original write records can be established. Distinguish the confirmed unrelated old `assessment_result` versus `outcome_result` mapping defect from this still-unattributed date issue.

## V94 read-only technical change

`v94_source_end_coincidence_disjoint` partitions exactly the V93 `START_EQUALS_SOURCE_END_REVIEW` cohort, never the rest of the 892 or 1,496. It uses the existing strict source parser to categorize the actual source interval duration as one day, two-to-three days, four-to-seven, eight-to-thirty-one, or over thirty-one days. It independently records whether canonical end scalar is present (but never exports dates), and whether `inspection_outcome.row_version` is `1` or `>1`. A missing version is a test-only `VERSION_NOT_LOADED` category; database qualification should obtain real versions for all corresponding owners.

`row_version` is optimistic-locking metadata, not immutable field-level audit history. **Version 1 does not prove an unchanged record or an intact audit log.** Higher versions likewise do not identify which field was modified. Source end coincidence is not an instruction to change the persisted start date.

The V94 matrix must sum exactly to V93's end-date coincidence count. Invalid `row_version` values fail closed. Regression covers source durations, present/absent end scalar, version 1 and higher, nonmatching/multiple/child-present cases, wrong types, and preservation of zero write authorization.

## Privacy/safety/release

The report exports only aggregate class counts; no Case IDs, source dates, historical values, filenames of private individual records, event actors, or edit payload. Both `v94_end_coincidence_proves_importer_cause=false` and `v94_row_version_proves_no_edits=false`. No recovery, migration, merge, deployment, or change to frozen source and active release; PR #755 remains Draft.
