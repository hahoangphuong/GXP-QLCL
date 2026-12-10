# V98 — inspection-date evidence review boundary for 892 conflicting Cases

## Why V98 is a decision-support batch, not historical date repair

The exact-HEAD V97 VM qualification for PR #755 reproduced **892/892** scalar conflicts via the historical `parse_date(bbkt_reference) or parse_date(inspected_at)` expression and confirmed **772/772** source end matches BBKT. These findings strengthen expression compatibility, but the **actual 09/09/2026 importer run SHA and snapshot-at-write digest remain unproven**. V97 recorded no historical writes and authorized none.

The repository already contains independent prior evidence and review workflows:
- `docs/INSPECTION_PERIOD_HISTORIC_IMPORT_EXPRESSION_20261206.md` verified the earlier expression on a 1,533-row manifest, including all 772+120 conflicts;
- `docs/INSPECTION_PERIOD_IMPORT_RECEIPT_DISCOVERY_20261206.md` investigated a bounded inventory of import execution reports; no verified 09/09/2026 original-run receipt was found in the checked scope, so its execution SHA is still UNKNOWN;
- `docs/INSPECTION_PERIOD_SCALAR_DECISION_PACKETS_20261206.md` already defines **private, source-bound, 892-case human review packets**, with individual source/owner dates and document pointers stored outside Git. No row-level dossier should be recreated or committed by this batch;
- `docs/INSPECTION_PERIOD_MIGRATION_DECISION_DOSSIER_20261206.md` records 1,007 blocked vs 526 possible candidates in a separate 1,533-row corpus. Those statuses cannot be imported as approvals for the 1,496-Case current PR #755.

## V98 audited review-context matrix

`tools/audit_legacy_business_facts_readonly.py` reuses the already-verified, read-only V93 892-case mismatch cohort and calculates two *aggregate-only* disjoint matrices:

- `v98_document_pointer_presence_disjoint`: all 892 Cases, partitioned into the presence of `recorded_decision_count` vs source-only `decision_reference` vs no observed reference; and stored `minutes_child_count` vs source-only `bbkt_reference` vs no observed reference.
- `v98_mismatch_document_pointer_cross_disjoint`: partitions the same 892 by V93 mismatch cause and document-pointer presence; both marginals are checked independently.

Both counts are **metadata pointers only**. Neither a textual `bbkt_reference` nor a persisted `inspection_minutes_record` is conclusive evidence of actual onsite visit dates; an inspection decision's date and minutes issue date must not be equated to visit dates. A stored record does not prove the scanned primary document is authentic or corresponds to the correct legal Case/Site and ordinal visit.

The classifier fails closed if record counts are missing, nonintegral, negative or boolean. Tests cover source-only and persisted combinations, absent evidence, malformed counts, two independent mismatch causes, unaffected rows and zero historical mutation.

## Business adjudication gates (no action authorized)

Before *any separately approved* change to an affected historic Case, a qualified reviewer must:
1. Establish correct Case/registered Site/InspectionOutcome lineage and the source workbook at the original run; preserve all hashes/receipts.
2. Inspect contemporaneous **signed inspection decision, inspection minutes, direct visit record, formal amendments and subsequent changes**. Confirm each visit's actual start and end dates and whether there were disconnected visits; never infer from `B. bản` or a source/target similarity score.
3. Resolve contradictory documentary evidence; document reviewer identity, rationale, signed evidence references and approval status in a separate private and authorized review system.
4. Recheck live owner values, row version and concurrency immediately before any later authorized operation. An old audit report, private packet, or reviewer conclusion alone does **not** authorize a write.
5. Preserve existing populated values, unreviewed Cases and all protected multi-visit/unknown-source cohorts. Any later write proposal must have an explicit per-Case business decision, transaction rollback and post-write independent QA.

Output flags are always `v98_primary_document_authenticity_verified=false`, `v98_human_adjudications_verified=false`, `v98_execution_receipt_verified=false`, `v98_migration_authorized=false`, `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0`, `database_writes=0`.

## State and qualification

V98 is limited to Draft PR #755. No merge, deploy, backfill, change to rehearsal Case/Outcome/segment, or exposure of private worksheets. One SHA-pinned aggregate read-only rehearsal VM qualification is required in addition to CI; *do not call the batch qualified until both have passed*.
