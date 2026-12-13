# V151 — 764 assessment-result direct evidence review packets

## Source-bound frozen basis

V149 private dossier SHA256 `767057ad79e634d92b21429475b9364d5e619331f1ab7494614bd9f536f000e8` (derived from V147 and V148, SHA-pinned). Exactly **764** source assessments are present where `case_assessment.assessment_result` is missing; historic alternate values in `inspection_outcome` are evidence **leads**, not verified, original source or transferable values. No operator edits can be ruled out merely due to absent AuditEvent.

## Workflow

The offline V151 tool creates exactly 764 **private** per-Case review packets with Legacy/Case/source-row lookup keys, owner-specific review scope, a cross-owner *comparison category* (no raw values), and ten outstanding independent evidence requirements. Every packet begins category `B_IMPORTER_PATTERN_ONLY_UNPROVEN` with empty witness/approval fields and explicit `write_authorized=false`. No packet can be upgraded to A or C by this tool; independently authenticated primary documents, source-at-import mapping, complete field-level change history and current owner concurrency locks are required. An inconsistent or non-original source value should be adjudicated in a separately controlled process, not written back here.

V151 fails closed on SHA drift; a changed upstream schema, record count, duplicate Case ID or Legacy ID, wrong owner, missing packet, incomplete prior evidence, or any write authorization. Stdout is aggregate-only by cohort and presence class. Packets remain in a new mode-0600 file under an existing private mode-0700 directory. **No SQL, write path, migration, merge, deploy or source data in Git.**

If the original 09/09 importer execution/snapshot cannot be proved, the review must stay B/Blocked; the 764 packet batch is *work allocation*, not permission to auto-transfer values from `inspection_outcome` to `case_assessment`.
