# V100 — document version metadata versus independently authenticated primary evidence

## Frozen V99 baseline

PR #755 V99 VM qualified 1,496 source Case owners, 892 conflicts, 772 BBKT recorded dates exactly matching source visit end, 114 later, 6 earlier. Prior expression replay matched all 892 historic bbkt-first scalar values. V99 triage: 38 P1 missing a recorded inspection decision, 106 P2 other-offset conflicts with a recorded decision, 748 P3 end-as-start with recorded decision. Zero historical writes.

## V100 independent metadata distinctions

The `inspection_decision` table records source-ordered decision references/dates. `qdkt_issued_document_binding` may link an inspection decision to an externally supplied `document_version` with `recorded_checksum_sha256`. Its model explicitly warns: **a stored checksum is metadata, not independently verified PDF bytes or proof of legal issuance**.

The `inspection_minutes_record` table is a source-ordered record of legacy `B. bản` date/time occurrences with `precision` and `source_format`. It has no independently certified original signed inspection-minutes document. A parsed minutes date, including a perfect agreement with source visit end, does NOT establish either actual onsite visit start/end or a signed primary document.

V100 adds `classify_v100_document_traceability` to the existing read-only owner audit for the exactly 892 V93 conflict cases:
- Decisions: no recorded decision; recorded decision with no issued-document version binding; some recorded decisions with binding metadata; all recorded decisions with binding metadata. Count integrity requires nonnegative ints, binding count <= recorded decision count.
- Minutes: stored source format and precision metadata (still NOT original documents), absent minutes, or not-loaded minutes (synthetic test only). Cardinality and metadata shape are separately verified.
- `v100_document_traceability_disjoint` and `v100_priority_document_traceability_cross_disjoint` must both sum to 892 and reconcile exactly against V99 P1=38/P2=106/P3=748.

**Even one binding per decision does not authenticate a PDF or signature**. Link existence, sha metadata and database timestamps cannot determine whether an amendment superseded a decision, the document was officially issued, actual inspection visits occurred on the parsed days, or the original imported workbook had identical bytes.

The review workflow must separately validate Case/Site/Outcome links, rendered original PDFs via trusted storage, checksum of bytes (not just stored field), digital or physical signatures and document status, decision/amendment sequence, corresponding real-world visit reports and signed minutes. Record the human determination in the separately controlled private review flow; do not copy identifiers or evidence into PR artifacts.

## Release gates

Always false: `v100_document_version_bytes_verified`, `v100_document_signatures_verified`, `v100_minute_visits_authenticated`, `v100_legal_decision_issuance_verified`, `v100_reviewer_adjudication_present`. No automatic repairs, Case-level approvals, migration, or historical writes; PR #755 remains Draft. Re-qualification must be exact SHA, frozen source checksum, rehearsal-only read-only DB and CI success. Current CI status is not assumed from the earlier V99 run.
