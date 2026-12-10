# V97 — historical bbkt-first importer expression: independent rehearsal verification

## Source-level evidence already established in this repository

This investigation must not restart from timestamp speculation. Prior specialist QA work in `docs/INSPECTION_PERIOD_HISTORIC_IMPORT_EXPRESSION_20261206.md` established on a separately pinned 1,533-row source/owner manifest that the early importer expression

`parse_date(row.get("bbkt_reference", "")) or parse_date(row.get("inspected_at", ""))`

matched the observed `inspected_on` for **all 772 end-as-start and all 120 other-start mismatches**. All 772 end-as-start rows contained a parseable `bbkt_reference` equal to source visit end. The independent earlier work was 189/189 offline PASS at `281a89ee5fb414802c2e22fb2ea86a92fc8614c8`.

Git history inspection reconfirms that all three commits on the actual 2026-09-09 Case creation day — `61410361e44d`, `4160bbfcacb2`, `66bf1dfab0fe` — set BOTH `InspectionOutcome` constructor and `expected_fields` to the bbkt-first expression and `inspected_to_on=None`. This dates the plausible expression to the actual creation day, rather than merely to August. It does **not** establish which commit was deployed or the original workbook hash.

The older read-only deployment-provenance investigation in `docs/INSPECTION_PERIOD_IMPORT_PROVENANCE_READONLY_20261206.md` found all 1,496 Case/Outcome rows created 2026-09-09 UTC, 1,450 outcome rows updated 2026-09-13 and one 2026-09-12; `phase2_import_completed` on September 9 has no source commit or workbook hash. The bounded receipt search in `docs/INSPECTION_PERIOD_IMPORT_RECEIPT_DISCOVERY_20261206.md` found no original 09/09/2026 execution receipt within checked roots, so the deployment SHA remains UNKNOWN. The guarded `tools/apply_db_ktra_reconciliation.py` is designed to leave period scalar and state unchanged even if it updates other fields, so its existence does not establish a date-field rewrite.

## V97: independent 1,496-row current-PR cohort replay

V97 adds `classify_v97_historic_expression` to the existing V64–V96 **read-only** auditor against the distinct frozen PR #755 snapshot `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296` (1,496 verified Cases). It calls the real `parse_date` importer helper on the frozen `bbkt_reference` and `inspected_at`, reproducing their historic short-circuit precedence. It compares predicted date only with the persisted `inspection_outcome.inspected_on` already fetched in the protected PostgreSQL transaction.

The partition `v97_historic_import_expression_by_mismatch_disjoint` covers exactly the 892 V93 singleton scalar mismatches, further partitioned by historic expression MATCH, DIFFERENT, NULL or observed-start NULL. `v97_bbkt_source_end_relation_disjoint` separately describes precisely the 772 end-as-start subset as BBKT_EQUALS_SOURCE_END, BBKT_PARSED_OTHER or BBKT_NOT_PARSEABLE. Independent marginals must reconcile with each V93 cause and cohort.

This is **expression compatibility** across the contemporary frozen source and current DB, NOT proof of the exact importer run, snapshot that was originally loaded, or subsequent manual edits. Even 892/892 agreement must not authorize restoring dates or creating segments. Earlier independent QA / 1,533-row manifest is source context, not a substitute for V97 rehearsal qualification on PR #755.

## Release safety

Always false: `v97_original_import_execution_sha_proven`, `v97_source_at_original_write_proven`, `v97_expression_match_authorizes_repair`. Historical auto-recovery eligible = 0, historical writes authorized = 0, database writes = 0. PR #755 remains Draft, without merge/deploy/migration or modification of active release.
