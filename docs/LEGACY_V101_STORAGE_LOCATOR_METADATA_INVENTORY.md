# V101 — bounded metadata inventory of historic inspection document locations

## Purpose and fixed baseline

V100 VM qualified 1,496 frozen source Cases; exactly 892 scalar inspection-date conflicts. All 892 have stored B. bản minute rows. Exactly 854 have recorded inspection decisions without any `qdkt_issued_document_binding`; 38 have no recorded decision. This says **nothing** about whether documents exist on Synology, another digital archive or on paper.

Repository storage contract `docs/FILE_STORAGE_CONTRACT.md` says actual file binaries live on Synology; database stores metadata and bindings. `document_version` exact locator (root, relative path) is distinct from a `storage_binding` folder-level reference. `storage_resolution_log` is lookup attempt evidence, not a verified file listing. Querying DB metadata must never be described as a NAS scan.

## V101 read-only audit

The existing SHA-pinned rehearsal auditor adds aggregate per-Case metadata for exactly the same 892 conflicting Cases:
- number of `storage_binding` rows tied directly to the Case;
- number of Case-owned `document` rows;
- number of their `document_version` rows, with count of complete root/path locators and separately count of stored checksum fields;
- number of `storage_resolution_log` rows tied directly to the Case.

These are read by left-lateral bounded SQL aggregate queries within the preexisting PostgreSQL REPEATABLE READ READ ONLY transaction. It does **not** access filesystem roots, NAS/SMB, signed PDFs, payloads, document filenames, storage relative paths, folder labels, row IDs or personal metadata in report output.

`v101_case_storage_locator_evidence_disjoint` partitions the 892 into folder-binding metadata, lookup-attempt-only metadata, or no observed folder locator, crossed with presence of Case-owned documents and whether any version has an exact storage locator. `v101_priority_storage_locator_cross_disjoint` crosses this partition with V99's P1 (38), P2 (106) and P3 (748) priority buckets. Both partitions must sum to exactly 892 and reconcile both marginals.

The audit checks nonnegative integer counts, no more located/hashed versions than version rows, and a version count cannot be positive without an owning Case document. Missing synthetic fixture fields are explicitly marked `STORAGE_METADATA_NOT_LOADED`, not counted as no stored file. Real VM qualification must reject this synthetic-only state.

## Interpretation and next authorized workflow

- `NO_CASE_FOLDER_LOCATOR_OBSERVED` means only that no Case-specific `storage_binding` or lookup log was found in the database. It **does not** mean the NAS folder is absent or all possible Case variants have been indexed.
- `NO_CASE_DOCUMENT_ROW_OBSERVED` does not mean no external PDF, paper or other uploaded document exists.
- `CASE_DOCUMENT_VERSION_LOCATOR_METADATA` does not mean file binary was opened or its checksum independently verified.
- A document may be related to another entity (site, certificate, approval), or be discoverable through source folder naming rather than a directly tied Case document row. Such possibilities remain **UNKNOWN** in this audit.
- Distinguish three outcomes in all manual worklists: an authorized, independently checked absence of file; confirmed physical/digital file that is not linked; and storage location unknown/uninspected. **This audit can only establish metadata observations, never the first two outcomes.**

A later separately authorized, privacy-preserving discovery pass may use existing `StorageBindingLookupService` to resolve Case storage keys under a controlled storage root; however, that is **not performed by V101**, and a missing result must still be qualified as UNKNOWN unless a complete inventory and retention scope are verified.

## Safety

Outputs always set `v101_external_storage_scanned=false`, `v101_document_binaries_checked=false`, `v101_absent_record_proves_document_missing=false`, `v101_physical_paper_inventory_verified=false`, alongside all prior no-authorization flags. No historical database writes, no migration, merge, deployment, exposure of private case detail or paper-document adjudication. PR #755 remains Draft and active release unchanged. Qualification requires both CI and one separately executed exact-SHA VM read-only audit.
