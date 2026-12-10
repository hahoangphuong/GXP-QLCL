# V87 — disjoint target provenance and inspection-period storage audit

## Scope / provenance boundary

Derived from independently observed V86 read-only cohort of 1,496 Cases:
- 763 Cases: only source `Kết quả` present in alternate `outcome_result`;
- 369 Cases: only source `Đ. giá` present in alternate `final_evaluation`;
- 1 Case: both conditions;
- 363 Cases: neither condition.

The 1,133 union count is **evidence for review**, not a count of proven historical importer defects. The old importer mapping is known to be incorrect, but equality in the current database is not proof of when/how a persisted row was edited.

## Additional V87 dimensions

The new `owner_target_provenance_disjoint` table splits each V86 cohort by the independent status of the correct target owner:
- missing child owner;
- source-present/target-empty;
- exact source value;
- source-present/target-different;
- other source/target relationships as returned by the shared `classify_text`.

`owner_evidence_by_visit_storage_disjoint` independently cross-tabs each V86 cohort with:
- source visit date not KNOWN;
- source visit KNOWN, segments already present;
- source visit KNOWN, no segments and both scalar dates;
- source visit KNOWN, no segments and only one scalar;
- source visit KNOWN, no segments and no scalar.

All three matrices are partitions, never migration instructions. Each sums to the source Case scope and the V87 marginals are verified against V86 owner overlap and the preexisting source-known visit-storage buckets. Neither source-date segments nor assessor/final evaluation is derived from a different owner. These classes can inform a human-review queue without authorizing synthetic historical values.

## Source binding independent confirmation

In the separately supplied private VBA export `MainForm.frm`, `SetDataControl` binds `edDKKetqua` at `DataKT(4)` to column `ColDB_HSDK_Ktra+4` (12), `edKTKetqua` at `DataKT(9)` to `ColDB_NgayKtra+4` (17), and `edDanhgiaCuoi` at `DataKT(16)` to `ColDB_DGiaC_Ktra` (28). Thus the three displayed values are **distinct editable original controls**. The VBA source is operator-provided private evidence and must not be committed; these control bindings do not prove whether a given Case was edited after the snapshot.

## Qualification and safety

Regression covers all four combinations of alternate-owner evidence crossed with four visit storage shapes; separate tests preserve populated-but-different grade and missing canonical owner. The auditor must be run against pinned frozen snapshot and rehearsal database with read-only transaction and should emit **aggregate-only** tables. Do not change `inspection_period_segment`, `case_assessment`, `inspection_outcome`, or `final_evaluation` as part of V87.

No PostgreSQL writes; no historical migrations; no case-specific fixes; no automatic human review decision; PR remains Draft.
