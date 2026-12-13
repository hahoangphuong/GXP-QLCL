# V104 — Zero-additional-IO classification of unresolved Synology folder identity

## Confirmed V103 source evidence

VM V103 run on frozen snapshot SHA256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296` returned: 112 exact Case folder matches with immediate child metadata, 29 unmatched in approved source-years, 3 Cases whose year roots were unavailable or incomplete. Within 29: 4 found only Site token, 25 found neither token. 22 source-year roots, 1,750 year entries, 1,869 child entries. The direct-folder documents are filename and file-extension observations, not authenticated original records. V103 preserved P1 38, P2 106, P3 untouched 748.

## V104 strictly smaller analysis boundary

`tools/audit_legacy_storage_triage_v104_readonly.py` subclasses the V103 probe. After V103's complete bounded metadata listing and all of its population, privacy, priority and source-baseline gates, V104 **only re-examines the in-memory cached directory entries**. No additional SMB request is issued. There are no new source years, no alternate roots, no fuzzy search, no file-content or nested-directory read, no database write and no storage-binding lookup.

The four unmatched Cases having some Site-token folder are grouped in two separate disjoint summaries: (1) presence of exactly one versus multiple Site-token folder entries, (2) whether a Site-token entry also has a *different parenthesized KT-style token*, has the expected inspection code *as plain text but not its exact parenthesized token*, or has neither syntax hint. These counts **never** authorize auto-matching or changing Case-to-Site linkage. Text fragments, path names, codes and legacy IDs are not emitted.

The 25 unmatched Cases with neither token are classified as: the permitted source-year folders were nonempty but contained no exact Site token, or all accessible year-folder listings were empty. The three incomplete Cases are separated into some approved years available versus all unavailable. **Unavailable must remain unknown**, not absence evidence. V104 refuses a result unless site-only cases = 4, neither-token = 25, inaccessible cases = 3 and V103's 112/29/3 baseline is unchanged.

The output contains only grouped aggregate counters and the same read-only invariants V103 provided. The tool does not recover file contents, validate signatures, adjudicate site identity, infer alternate years or authorize migration. The PR remains Draft. Qualification requires a pinned Git SHA and private, redacted runtime output, with no deployment or changes to active VM files.
