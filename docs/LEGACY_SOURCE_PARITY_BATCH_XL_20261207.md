# Batch XL — legacy source-field correction (07 Dec 2026)

## Status and scope

This patch corrects two **proven incorrect contracts** only. It does not write to the rehearsal database, backfill historical inspection periods, adjust certificate/state logic, collapse Search contexts, or authorize a production cutover.

### A. Actual inspection result vs dossier assessment

The original `db.ktra.Kết quả` column represents the **actual inspection result**, while dossier assessment is a separate business fact. The original VBA screenshot of Imexpharm 1.2B / dossier `468/TT47` shows a dossier assessment of `Đạt` and an inspection evaluation of `A`; therefore they cannot both be populated from one scalar. `phase2_import` previously wrote the `Kết quả` cell to both `CaseAssessment.assessment_result` and `InspectionOutcome.outcome_result`, and the regression test wrongly demanded equality.

For new source imports, `Kết quả` now populates only `InspectionOutcome.outcome_result`; `CaseAssessment.assessment_result` is NULL because no independently proven source has been connected in this importer. This is **not a recovery** of dossier assessment. Existing persisted contaminated rows are untouched. On a re-import of existing rows, the importer's existing collision guards must remain fail-closed; do not clear values implicitly. The source column `Thẩm định HSĐK` requires VBA/row-level semantic evidence before assigning a typed destination.

### B. Extra field in legacy dossier screen

The original dossier screen does not show `Người nộp hồ sơ`. The web `CaseApplicationWorkspace` previously displayed an editable `applicant_name` field, although the historical importer always sets it to NULL. The field is now omitted **from this screen only**. The API/data model are not deleted, preserving unrelated workflows and compatibility. UI tests are adjusted to enforce original form ordering and absence of this field. `Ngày nộp`, `Mã hồ sơ`, `Ngày thẩm định`, `Người thẩm định`, and dossier assessment remain separate owners.

## Not solved by this patch

- 1,418 scalar-only historical inspection dates vs zero canonical period segments (05 Dec read-only observation); a separate approved source-bound reconciliation is mandatory before historical writes.
- Missing historical submission/assessment values, inspector roster and historical state contamination on Imexpharm 1.2B: first prove original row coordinates, imported persisted values, and current workspace readback.
- Search result duplication of unlinked facility-wide contexts with numbered canonical/legacy production lines: no generic prefix collapsing is authorized. Prove physical-line identity and ChangeRequest linkage before changing `CatalogReadService`.
- Prior importer inference `CaseState.CERTIFIED` based on `Kết quả` or `B. bản` remains flagged as suspect, not repaired in this narrow patch. Certification must be evidenced by Certificate owner; historical state updates require an independent plan.
- The original workbook and private audited inspection-period snapshot are not bundled in this PR. Screenshots of one Case are acceptance examples, not safe authorization for bulk updates.

## Validation

- Regression: `tests/test_phase2_import.py::test_db_ktra_result_populates_only_actual_inspection_outcome_not_dossier_assessment`.
- Frontend: `CaseApplicationWorkspace.test.tsx`, `CaseRegistrationWorkspace.test.tsx`; TypeScript typecheck/build.
- No database migrations or rehearsal writes. Do not auto-merge until CI and cross-head checks succeed.

## DB-only evidence probe (strictly read-only)

The new `tools/audit_legacy_case_parity_readonly.py` joins persisted Case, Site,
Application, Assessment, Outcome, Plan, Team and actual period segments for a
caller-selected dossier and its same-Site Case contexts. It does not connect to
Excel and explicitly reports `READ_ONLY_DB_EVIDENCE_NOT_SOURCE_PARITY`. It
requires the exact `gxp_legacy_rehearsal` database and Alembic
`20261125_0034`, asserts `transaction_read_only = on` before queries, bounds
all results, and does not use migration or workflow APIs. It never prints a
database URL or password.

From an authorized local VM shell with the **existing** runtime DB settings
already exported in the environment (no credentials pasted into chat):

```bash
cd /opt/gxp/src/GXP-QLCL
/opt/gxp/current-venv/bin/python -m tools.audit_legacy_case_parity_readonly --dossier-code '468/TT47'
```

This command is **not yet valid on a checkout without this PR** and must not be
used as a substitute for authenticated source V2 provenance or authorization to
modify any historical row.
