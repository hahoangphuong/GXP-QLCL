# V105 — Read-only Case–Site ownership cross-check for 4 Site-token folders

## Evidence and boundaries

V104 VM qualification on snapshot SHA256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296` confirmed 144 P1/P2 cases: 112 exact folders with direct metadata observed; 29 not found in source-approved years; 3 unavailable. Within the 29, four Case candidates had **exactly one** directory bearing the Site token but not the required Case KT token; three of those directories contained a *different* parenthesized `(KT-...)` token and one contained none. The 25 other unmatched Cases had no Site token. These do not prove a Case-to-folder relationship.

## Technical implementation

`tools/audit_legacy_storage_triage_v105_readonly.py` inherits V104 → V103 → V102's pinned snapshot, source-vs-import V93 (772+41+53+24+2) and V99 (38/106/748) gates, 1,496-row Case/Outcome/Site projection, repeatable-read PostgreSQL `READ ONLY` and known Alembic revision. An optional `set_readonly_owners(owners)` hook supplies **the same 1,496 already-read rows** to V105 after the SQL transaction ends; no new query or additional data source.

For the four Site-only folders, V105 scans the **in-memory source-year directory cache only**. It uses the literal `(KT-...)` token extracted from the one Site-only folder and cross-checks that code against the full already-selected Case population. Only aggregate, disjoint categories are returned: no KT token, multiple different KT tokens in folder, code not in the rehearsal Case population, code belonging to multiple distinct Cases, code associated with another Case at the same Site, or code associated with a Case at another Site.

The code index stores distinct `(legacy_case_id, legacy_site_id)` pairs, so duplicate codes on the same site remain ambiguous. A code belonging to another Case at the same Site is **not** evidence that its folder belongs to the target Case. Code associations with other Sites are also review-only. No existing Case is reparented, and no lookup in 748 P3 Cases' NAS folders occurs. The index includes P3 Case **SQL identifiers** solely because the 1,496-row SQL population was already authorized and scanned in V102/V103; this does not authorize NAS probes for P3.

V105 requires precisely four Site-only and three different-KT cases, preserves V104's 112/29/3 and 4/25/3 partitions, and exports no actual IDs, code strings, names, dates, years, paths, filenames or credentials. No document stream, signature, checksum, directory recursion, SMB extra call, database update, storage binding or release deployment.

## Qualification

Run the pinned candidate from an isolated temp checkout on gxp-web-prod with `PYTHONDONTWRITEBYTECODE=1` and the established read-only snapshot and runtime. Validate grouped output, unchanged 144/748 scope, no side effects and that active release git head/status/diff are unchanged. The qualification is metadata-only. PR #755 remains Draft until newest SHA CI succeeds and the VM V105 qualification is reviewed.
