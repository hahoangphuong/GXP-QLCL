# V145 — Private reconciliation decision pack (source-bound, no writes)

Input: exact V143 projection SHA `3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f` and V145 private read-only report from rehearsal. The generator reads files on an authorized VM only, has no SQL/network connections, and writes an exclusively new mode-0600 private JSON file. Do **not** upload source, report, or pack into Git.

The input must contain 1,533 distinct source IDs, 1,496 joined Case–Site identities and 37 missing Cases. Independent P390/P199/P197/P128/OTHER counts are pinned to 390/199/197/128/582. All 1,496 joined Cases have missing ordered period segments. The pack records the classification and non-authorized disposition separately for all seven fields, and marks field-level source/import chronology, post-import field history, owner version locks, and human adjudication as not proven.

No inference from absent owner/Case audit events to absence of edits. No migration, no approval, no candidate updates, no automatic correction of scalar dates, no use of `final_evaluation` as a source owner, and no assertion that the historical source version at import is identical to the uploaded workbook. All historical writes remain explicitly prohibited.

VM command, from exact-head checkout: `python -m tools.build_v145_reconciliation_decision_pack --source-projection /PRIVATE/source.json --private-report /PRIVATE/private-review.json --private-output /PRIVATE/new-decision-pack.json`. Output summary only goes to terminal; row-level decisions remain private. The command fails closed on changed source hash, unsupported classifications, wrong population, missing children, and existing output paths. Unit tests: `python -m unittest tests.test_build_v145_reconciliation_decision_pack`.
