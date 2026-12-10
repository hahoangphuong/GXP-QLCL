# V103 — Bounded metadata triage of V102's 144 priority Cases

## Source and verified baseline

V102 VM qualification (candidate `0523a7d463dfa342f182f9d9cbe4eadfdd159bd9`) completed a metadata-only direct SMB listing, in a protected read-only rehearsal database transaction, against the frozen 1,496-case snapshot SHA256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`.

The 144 P1/P2 Cases were partitioned: **112 exact identity folders with direct metadata observed**, **29 no exact folder in checked source years (not absence proof)**, **3 year roots unavailable/incomplete**. P1: 29/7/2; P2: 83/22/1. V102 enumerated 22 distinct source-year roots, 1,750 year entries and 1,869 immediate child entries: 1,213 Word, 412 PDF, 7 Sheets, 143 other files, 94 direct child directories. No binary was opened.

## V103 scope and guarantees

`tools/audit_legacy_storage_triage_v103_readonly.py` runs via exactly the same V102 `main()` path: the source hash, V93 mismatch 772+120, V99 priority 38/106/748, 1,496 distinct Case owner rows, exact `o.id AS outcome_id` projection, database/revision assertions, `READ ONLY` transaction and SMB configuration are all shared. The V103 subclass is injected only at the bounded metadata scanner. V102 remains directly runnable.

**No expansion:** same exact 144 P1/P2 Cases, same source-only candidate years, at most 40 distinct year roots, 3,000 direct entries per root, 120 immediate children per exact folder; never descend into a nested folder. If any V102 status category is different from 112/29/3, `V102_REPLAY_DRIFT` stops the report. Do not manually change source years, root, match tokens or size limits to make counts pass.

V103 additionally reports, as aggregate-only disjoint classifications:

- For the 29 unmatched Cases: site token appears without matching code, inspection code appears without site token, the two tokens occur in separate directory entries, both tokens occur only on a non-directory item, or neither literal token is present. This is a *source-year folder-name diagnostic*, not a new identity match and not proof of document absence.
- For the 3 incomplete Cases: count of unavailable year references and whether an exact match was seen in another selected year. No individual year, host, directory name or identity is exported.
- For the 112 folders: per-folder exclusive direct-child metadata shape (Word and PDF, Word only, PDF only, neither), additional counts with uninspected nested directories, and presence of the literal numeric filename prefix `1.` through `10.` among immediate *files*. These are **syntax-level indicators only**. A filename resembling `9.` or ending in `.pdf` does not prove a valid certificate, signed minutes or authentic content.

V103 never prints Case IDs, site IDs, folder names, file names, path segments, UNC host/share, credentials, dates or row-level observations. It does not open PDFs, Word documents, Excel workbooks or nested directories; does not call storage-binding lookup owners, SQL update/insert or NAS write methods.

## Qualification and disposition

Run the V103 probe from a pinned PR #755 candidate in a private ephemeral checkout, using the active VM Python and read-only environment file, and redact stderr before showing output. Verify immutable V102 status partition and V103 diagnostic marginal counts. A private output with unexpected structure fails closed; no SQL or NAS changes are allowed.

The result is **metadata triage**, not historical date correction, source-document validation or permission to migrate. Preserve all V102 unknown/negative distinctions. PR #755 stays Draft until CI and VM qualification have been separately reviewed.
