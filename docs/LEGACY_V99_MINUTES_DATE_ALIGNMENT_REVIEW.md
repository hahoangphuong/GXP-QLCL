# V99 — Inspection minutes date alignment & manual evidence priority (READ ONLY)

## Qualified source facts

V98 VM PASS on 1,496 frozen source Cases (snapshot SHA-256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`). All **892** scalar conflicts have a stored `inspection_minutes_record` child. **854** also have one or more `inspection_decision` rows; **38** have a source decision reference but no recorded decision row. The disjoint causes are 772 start=end-of-source and 120 other-start offsets.

V97 source-expressional evidence: all 892 scalar mismatches match the older 09/09/2026 bbkt-first expression, but exact historical deployed importer SHA, original source workbook and subsequent field edit history remain UNKNOWN. BBKT is a *minutes record/source field*, not verified visit dates.

## V99 technical delta

`classify_v99_minutes_coverage` compares the **source visit end day** from the strictly parsed single known source visit with **persisted inspection_minutes_record.recorded_on** dates for only the 892 conflicting Cases. Its disjoint categories are:
- stored minutes recorded date coincides with source visit end (not visit-date proof);
- all stored minutes dates before source visit end;
- all stored minutes dates after source visit end;
- stored minutes dates on both sides of source visit end without equality;
- no stored minutes children;
- minutes children not loaded (synthetic unit-test only; VM audit must use loaded children).

Missing or inconsistent cardinality, duplicate or nonpositive ordinals and invalid recorded dates fail closed. No minutes date, source end date, child ID or case ID is exported. A match does **not** establish a primary PDF, handwritten signature, original inspection visit start or finish, or business authorization.

`classify_v99_review_priority` sorts 892 source-conflict Case reviews into exactly one category:
1. `P1_NO_RECORDED_DECISION`: recorded decision row absent (expected V98: 38);
2. `P2_OTHER_SCALAR_OFFSET_WITH_DECISION`: non-end-as-start scalar conflict has recorded decision;
3. `P3_END_AS_START_WITH_DECISION`: end-as-start scalar conflict has recorded decision.

Disjoint `v99_minutes_source_end_alignment_disjoint`, `v99_review_priority_disjoint` and `v99_priority_minutes_cross_disjoint` preserve all 892 and both marginals. Priority is solely a queue order — P1/P2/P3 does **not** prove source correctness or approve modification.

## Actual documentary verification path

Reuse the pre-existing private source-bound `tools/build_inspection_period_scalar_decision_packets.py` and `docs/INSPECTION_PERIOD_SCALAR_DECISION_PACKETS_20261206.md`; it already creates individual reviews for exactly 892 Cases within the separately qualified 1,533-record QA corpus. **Do not upload the private dossiers into PR #755 or rebuild them from unqualified stale ownership**.

Human review must independently identify the correct Case/Site/Outcome and source workbook revision; inspect signed inspection decision, actual inspection visit records, original signed minutes and any later amendments; distinguish: actual onsite visit start/end, date/time of minutes recording, signature date, decision/approval dates. Check each separate visit ordinal and any conflicting later official documents. The current stored `inspection_minutes_record` only records source-ordered date/time occurrences; it is not itself authentication of a signed source document. No hardcoded inferred date should be proposed from source end or BBKT.

Reviewer conclusions and evidence references must be written manually in a separately authorized, private append-only review workflow and independently requalified against live owner data. No code-level expression match, source text, date equality, queued priority, or private packet confers migration authorization.

## Safety/release gates

Output flags: `v99_minutes_dates_prove_visit_dates=false`, `v99_priority_is_business_approval=false`, `v99_original_documents_verified=false`, `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0`, `database_writes=0`. CI + one pinned rehearsal read-only qualification required. PR #755 remains Draft; no merge/deploy/migration, no historical edits.
