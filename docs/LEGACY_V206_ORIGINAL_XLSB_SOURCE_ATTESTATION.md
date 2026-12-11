# V206 — Direct original XLSB source attestation (2026-12-11)

**Status:** `DIRECT_XLSB_SOURCE_OBSERVED / HISTORIC_IMPORT_PROVENANCE_UNRESOLVED`; owner mapping direction A remains **proposed**, without field approval, any UPDATE, rollback, merge or deploy. This note contains **aggregate/structural evidence only** and no uploaded workbook bytes or named-person cell contents.

## Source file identity

The user has supplied `Danh sách Kiểm tra GPs(20261211-031558).xlsb`, SHA256 **`c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d`**, file size 3,284,315 bytes. A previously supplied copy `Danh sách Kiểm tra GPs(10).xlsb` has **identical SHA256**, proving the two uploaded copies have byte-for-byte identical file contents. Identical uploads do not attest the workbook that ran during the original September 2026 import.

Direct XLSB inspection: `db.ktra` sheet, actual header row **Excel row 4**, actual first data row **Excel row 5**. Exactly **1,533 unique positive integral legacy IDs**, corresponding to the prior committed snapshot's eligible ID count. The source has 32 accessible sheets; physical rows may contain formula/extraneous/non-ID content and must not all be counted as cases.

| Semantic source | Physical Excel column | Header at row 4 | Nonempty non-sentinel source ID rows |
|---|---|---|---:|
| Initial dossier assessment | L (12) | `Kết quả` | **764** |
| Actual inspection evaluation | Q (17) | `Đ. giá` | **1,284** |
| Final evaluation | AB (28) | `ĐÁNH GIÁ CUỐI` | **1,294** |

These physical XLSB positions **independently agree** with direct archived VBA control bindings in V203: `edDKKetqua → 12`; `edKTKetqua → 17`; `edDanhgiaCuoi → 28`. This proves structure for these precise supplied files; semantic authorization is still a human business decision.

## Presence matrix (three fields across all 1,533 source records)

| Kết quả present | Đ. giá present | ĐÁNH GIÁ CUỐI present | Rows |
|---|---|---|---:|
| No | No | No | 85 |
| No | No | Yes | 45 |
| No | Yes | No | 26 |
| No | Yes | Yes | 613 |
| Yes | No | No | 86 |
| Yes | No | Yes | 33 |
| Yes | Yes | No | 42 |
| Yes | Yes | Yes | 603 |
| **Total** | | | **1,533** |

Sentinels excluded from presence: null, blank, `-`, `???`, and literal `\\`. Preserve exact literal text in later review; presence classification is not normalization or permission to update.

## Material source divergence — ID 1455

Direct workbook row for Legacy ID **1455**, dossier `468/TT47`, contains:
- `Ngày nộp`: Excel serial **45903**, representing **2025-09-03** (Excel 1900 date system, no time).
- `Kết quả`: `Đạt`.
- `Đ. giá`: `A`.
- `ĐÁNH GIÁ CUỐI`: empty.

The existing `docs/LEGACY_SOURCE_PARITY_BATCH_XL_20261207.md` had observed `Ngày nộp` missing in the **committed snapshot** but 2025-09-03 displayed on the original VBA form. The newly supplied XLSB resolves **whether the supplied workbook contains this date**: yes. It does **not** yet resolve **why the committed snapshot lacks the date**: possible snapshot/extraction path, differing export, or source version. Do not treat that discrepancy as disproven or automatically backfill dates.

## Boundaries / follow-up

1. **Physical header confirmation is direct**, unlike the V205 tool's JSON key-order diagnostic, which by itself cannot prove Excel coordinates.
2. The XLSB supplied today is not independently attested as the exact workbook file imported into the rehearsal database in September 2026.
3. The **committed** `artifacts/phase3c/legacy_snapshot.json` is pinned at SHA `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`; a byte-for-byte/full field-level comparison to this XLSB is **not yet completed**. Do not claim full value parity based on matching 1,533 valid ID counts.
4. The 764 recovered Assessments and all 561 HOLD Outcomes are unchanged. V201 private 764-case matrix SHA `dff17bce70c229ed746ded0680365fca8a8ebaa1b4b02a23687bd32bbd05787e` remains the protection baseline, with 555 overlapping Outcomes and 209 Assessment-only.
5. Before remediation, independently compare full source rows, prioritize material differences and provenance of `Ngày nộp` ID 1455; obtain affirmative, scoped business owner mapping approval and individual Outcome exceptions, historic importer execution evidence, row-version preflight, backup/restore rehearsal rehearsal and reviewed rollback plan.
6. Do **not** commit XLSB files or private row values to GitHub; keep any detailed comparison in a mode-0600 evidence file.

**Current direction:** `A_VBA_AND_XLSB_STRUCTURE_SUPPORTED / HISTORIC_SOURCE_PROVENANCE_AND_APPROVAL_PENDING`; **zero database writes / zero field approvals**.
