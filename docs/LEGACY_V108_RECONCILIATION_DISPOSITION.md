# V108 — Evidence-based reconciliation disposition (V102–V107)

## 1. Identity, source and authorization boundaries

Source: pinned `artifacts/phase3c/legacy_snapshot.json`, SHA256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`; rehearsal database `gxp_legacy_rehearsal` at required schema revision. All evidence in V108 comes from the complete **V107 bounded read-only replay**, not an independent document authentication exercise. The 144 selected Cases are **P1 38 and P2 106** out of 1,496 source Cases; **748 P3 are excluded from NAS probing**. An exact filename token is *not* a legally authenticated inspection file or evidence of formal acceptance.

V108 invokes `tools.audit_legacy_storage_reconciliation_v108_readonly.ReconciliationDispositionProbe`, which inherits V102–V107 checks, and applies a strict in-memory aggregate disposition. It adds **no SQL query, no SMB operation, no file open** over V107. It exports no Case, Site, KT, QĐKT, filename, path, credential or per-Case evidence.

## 2. Conservative evidence classes

| Class | Number | Evidence observed | Disposition / independent gate |
| --- | ---: | --- | --- |
| Exact-identity folder, direct metadata only | 112 | Exactly one folder named with current Case KT and Site token in approved year roots; direct-child filename/extension metadata only | **Candidate only.** Requires independent document authentication, Case ownership verification and explicit human authorization before any StorageBinding work |
| Other Case KT, same Site | 2 | A different Case owns KT token under the same Site; two distinct Case owner references; V107 found one pair with both decisions without cross-Case decision link, and one pair with only one decision | **Manual conflict/review.** Requires independent original/reinspection lineage and decision owner evidence; do not reuse another Case's folder |
| Site only, other KT not in frozen owner cohort | 1 | Folder token has plausible KT syntax whose numeric segment falls outside frozen 1,496 IDs; no matching code owner | **Unresolved.** Obtain approved external historical repository provenance; numeric syntax cannot create a new Case identity |
| Site token, no KT syntax | 1 | One Site-only folder entry with no parenthesized KT-style token | **Unresolved.** Independent source-to-document Case identity required |
| Neither token in source-approved year folders | 25 | Approved year directories were enumerated and not empty, but no exact Site token appears in the folder population | **Unresolved; absence not proven.** Requires approved additional source-year anchor or documentary provenance; no arbitrary source-year expansion |
| One or more source-year roots inaccessible | 3 | All approved year roots for each Case unavailable/incomplete | **Unresolved due to access.** Restore approved access and requalify under same privacy boundaries, not infer that no document exists |

The six disjoint classes total exactly **144**. All cases remain non-actionable for mutation because filename/metadata observations have not authenticated content, site ownership, decision execution or legal status.

## 3. Mandatory release/acceptance criteria

A V108 PASS means only that the **classification and evidence-gate report** is coherent with V107. It does **not** authorize:
- migration or correction of legacy inspection dates, certificates, or decision history;
- auto-assignment of any historical document or folder to a Case or Site;
- opening original files, signatures, attachments or nested NAS directories;
- expanding searches into arbitrary directories or additional years;
- reclassifying a missing or inaccessible folder as absent or granting document authenticity from a prefix such as `4.` or `9.`.

The report must contain:
- **0** proven reconciled Cases, **0** ready for migration, **0** actionable StorageBindings, **0** date corrections, **0** Case lineage reassignments;
- total **112** metadata candidates; 2+1+1+25+3 unresolved review classes;
- checked invariants 1,496 source Cases, 144 included, 748 P3 not probed, V102 112/29/3 and V105/V106/V107 disjoint evidence;
- read-only transaction and bounded query replay; no additional SQL/SMB beyond V107;
- no credential, path, Case ID, KT code, QĐKT number, date, filename or document contents emitted.

If evidence changes, a prior frozen evidence class changes, a forbidden flag becomes true, or a source count drifts, qualification **must fail closed** rather than silently altering the disposition totals.

## 4. Workflow / next approved evidence

The six `required_next_evidence` action categories in the JSON output give evidence *requirements*, not approval to collect private documents. Only authorized operators with an explicit privacy/scope decision can authenticate documents and Case ownership. Resulting individual Case adjudications must be persisted, if approved, by a separate controlled workflow with audit trail and operator review. V108 itself writes nothing.

The PR remains Draft until current candidate CI and read-only VM qualification PASS and project owner reviews the gate. Even after PASS, **do not merge, deploy or mutate history on the strength of a metadata reconciliation report**.
