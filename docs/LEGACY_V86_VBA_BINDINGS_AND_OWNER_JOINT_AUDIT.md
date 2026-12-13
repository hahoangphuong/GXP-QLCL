# V86 — independent legacy VBA binding and disjoint cross-owner audit

## Original source evidence (private, not committed)

Read-only inspection of operator-provided VBA export `MainForm.frm` and `RecordForm.frm`, without copying the VBA package, source row values or private evidence to GitHub:

| VBA control / binding | 1-based db.ktra column | Meaning |
|---|---:|---|
| `edDKNop` / `ColDB_HSDK_Ktra` | 8 | Dossier submitted date |
| `edDKMaHS` | 9 | Dossier code |
| `edDKThamdinh` | 10 | Assessment date |
| `edDKNguoiTD` | 11 | Assessor |
| `edDKKetqua` | 12 | Dossier assessment result — **Kết quả** |
| `edKTNgay` / `ColDB_NgayKtra` | 13 | Visit dates |
| `edKTQD` | 14 | Inspection decision text |
| `edKTBienban` | 15 | Inspection minutes text |
| `edKTNguoi` | 16 | Inspectors |
| `edKTKetqua` | 17 | Inspection result; distinct from dossier assessment |
| `edDanhgiaCuoi` / `ColDB_DGiaC_Ktra` | 28 | Final evaluation |

The first five and subsequent mappings come from `MainForm.SetDataControl` and its `DataKTCl` assignments. `RecordForm` independently reads the submission date from `ColDB_HSDK_Ktra`, visit dates from `ColDB_NgayKtra`, and decision text from `ColDB_NgayKtra + 1`.

**Source-version limitation:** these VBA column coordinates do not independently prove the version, row values, named-range offsets, or effective workbook state when the frozen V1 snapshot was taken. They do not authorize repairing the source-date discrepancy or any historical Case.

## Independent six-field owner parity

Keep the existing `FACT_OWNERS` and source-specific mapping. V86 adds only `cross_owner_joint_evidence_disjoint`: a mutually exclusive joint partition between:

- source `Kết quả` coinciding with a missing assessment value's alternate `inspection_outcome.outcome_result`;
- source `Đ. giá` coinciding with a nonmatching outcome's `final_evaluation`.

The matrix is **not** a remapping or auto-repair rule. Its four valid-Case categories plus `CASE_OWNER_NOT_UNIQUE` must sum to the full 1,496-Case source cohort. Both alternate-owner marginal counts must match the preexisting V70/V71 independently measured counts or the audit stops.

The previous 764 and 370 are **marginals**, not disjoint Case populations. V86 is necessary to determine the true overlap and avoid falsely claiming 1,134 distinct Cases require an update. No historical writes, migration, automatic source authority or implied human approval are introduced.

## Qualification / decision gate

CI must be tied to the new exact HEAD, not V85's successful run. Qualification of the protected rehearsal snapshot should use the already proven read-only auditor, pin commit and frozen snapshot SHA, retain active release unchanged, and report only aggregate counts. Check `cross_owner_joint_evidence_disjoint`, marginal consistency, cardinality and existing V85 sentinel/decision gates together. Historical correction or migration remains prohibited pending source-version reconciliation and operator-approved review.
