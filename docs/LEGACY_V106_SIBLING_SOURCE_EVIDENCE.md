# V106 — Frozen-source sibling-case evidence triage (read only)

## Established baseline

VM V105 qualification: 1,496 legacy Case owner rows; metadata-only 144 priority Cases, of which 112 exact folder candidates, 29 not found in checked years, and 3 with unavailable year roots. Four Site-token-only folders: two contain another KT code which belongs to **another Case at that same physical Site**; one has a KT code not in the full 1,496-row rehearsal population; one has no KT-style token. The other 25 unmatched Cases contain no Site token. None of these facts proves which historical document belongs to the target Case.

## V106 scope

`tools/audit_legacy_storage_triage_v106_readonly.py` extends V105; it consumes the very same **frozen snapshot** already loaded by V102, the previously selected 1,496-row Case/Outcome/Site read-only SQL projection, and cached bounded SMB metadata. The V102 optional `set_readonly_source` hook passes the source dictionary already used to establish the V93 baseline. It adds **zero SQL queries and zero additional SMB operations** to V105's bounded scan.

For the two other-Case-same-Site pairs, V106 checks only independently derived **source visit period ordering** (before, after, overlapping, or unknown) and **count of recorded decisions per Case** (both, one, neither). A decision count proves only recorded decision metadata, not signed or issued decisions. Source dates are not corrected or used to infer a transfer of folder ownership. V106 does not read any document bytes, signature, nested directory or QĐKT PDF.

For the one KT token not found in the 1,496 Case owner code index, V106 performs a **lexical-only** check whether the token resembles the importer-generated format `KT-<integer>-<GxP-type>`, then whether its parsed integer corresponds to a Case ID in the same pinned `db.ktra` source cohort. This is not an assertion that it is a valid historical identifier, even if that numeric part exists in the source. A legacy VBA source workbook may use codes unrelated to this generated convention; V106 does **not** claim to reconstruct unprovided external folder provenance or reinspection lineage.

## Explicit proof limits

The current `Case` ORM model has no direct parent/original-case foreign key. `InspectionDecision.related_decision_id` describes REPLACES/AMENDS relations **between decisions**, not necessarily a legal or operational parent-child Case lineage. V106 does not assert any such lineage and exports `direct_case_lineage_evidence_observed=false`, `decision_relationship_evidence_observed=false` and `case_to_folder_assignment_authorized=false`.

The tool refuses drift from exactly V105's four Site-only cases, three other KT tokens with exactly two same-site Case owner relationships, and the frozen 112/29/3 population. Outputs include only aggregate classification counts. No legacy IDs, names, KT strings, Case row details, host, share, path, file names, dates, credentials, or document contents are printed. All V102/V103/V104/V105 budget and snapshot gates are inherited. P3 NAS storage remains excluded (748 Cases), though existing Case owner code metadata is already part of the 1,496-row SQL projection.

## Qualification

Require both CI at the pinned candidate and a VM read-only replay matching prior V102–V105 baselines. Use an isolated ephemeral checkout; leave `/opt/gxp/src/GXP-QLCL`, `/etc/gxp/runtime.env` and live database untouched. V106 remains a metadata-only diagnostic; no merge, deploy, historical reconciliation or StorageBinding repair is authorized by a V106 PASS.
