# db.ktra duplicate-header source recovery (business-priority batch)

## Proven original source

The newly supplied authoritative `Danh sách Kiểm tra GPs.xlsb` has SHA256 `c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d` and 1,533 positive unique `db.ktra.ID` rows. In the source XLSB, the three identical `Ngày nộp` headers are physical Excel columns H (8: dossier submission), S (19: CAPA round 1 submission), and V (22: CAPA round 2 submission). Columns H/S/V have 1,020 / 917 / 179 populated cells respectively. Of the 1,533 source IDs: 851 have H populated and V empty (lost in the old last-column-wins V1 projection), 169 have both H and V populated (V1 contains the CAPA2 value rather than dossier submission), and 10 have H empty but V populated (false nonblank registration in V1). The committed V1 contains 179 nonblank \`Ngày nộp\` cells, exactly the V column count, confirming the overwrite across the full source cohort. The 1,020 registration-positive source rows are NOT 1,020 authorized data writes. Case ID 1455, `468/TT47`, has H=Excel serial 45903 (2025-09-03), while S and V are empty. The *committed V1 frozen snapshot* instead has `Ngày nộp=""`, consistent with duplicate-key overwrite in old extraction; this is NOT an original-VBA source date missing.

## Fix

`legacy_snapshot._core_header_plan(..., sheet_name="db.ktra")` now enforces the exact repeated header positions (8,19,22), maps only the known registration column 8 to the canonical key `Ngày nộp`, and retains both CAPA columns as `Ngày nộp [excel_column=19]` and `Ngày nộp [excel_column=22]`. The source duplicate-column manifest is retained. All other ambiguous duplicate headers and sheets continue to have physical-column-qualified names, not guessed aliases. Position drift blocks extraction rather than swapping semantics silently.

## Existing snapshot and operations

The historical V1 snapshot (SHA256 b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296) MUST remain immutable for provenance, as must the existing private review campaign. The corrected extractor is for an explicitly versioned NEW snapshot, separately rehashed, independently compared with the original workbook and run through import/parser regression; it does not change the prior 1,496-Case rehearsal cohort by itself. Never mix V1 and new snapshot sources in a single implicit auto-repair.

No database/storage writes, no migration/approval/certificate changes, no merge/deploy. Draft PR only.
