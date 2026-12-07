# Điều tra 772 trường hợp scalar start = source end

**Trạng thái:** phân tích nguyên nhân, chưa kết luận root cause và chưa
đề xuất sửa tự động bất kỳ bản ghi nào.

## Bằng chứng đã xác minh

Ở WSL, commit `536c78de7e2dc042864d6844aef97e7c03b4f6d2`
đạt **158/158 offline PASS** và tạo queue `1.007` hồ sơ bị chặn,
với source dossier integrity `VERIFIED`. Nhóm xung đột scalar ngày
gồm `892` hồ sơ; morphology `SCALAR_START_EQUALS_SOURCE_END=772`
và `SCALAR_START_DIFFERENT_END_NULL=120`.

Queue SHA-256:
`702d6cb32a0ab919fae48cfaf16f6b842c8692bceb0d9bec80475523dc52d1de`.
Hồ sơ riêng tư tại
`/home/phuong/gxp-inspection-review.Q9haysrw`.

## Đối chiếu đường import hiện tại

Đã đọc `backend/app/domain/phase2_import.py` trên nhánh QA:
đối với `db.ktra`, mã chuẩn hóa `inspected_at` qua
`parse_legacy_inspection_periods`. Chỉ khi đúng một visit, biến
`inspection_period` gồm
`(inspection_segments[0].started_on, inspection_segments[0].ended_on)`.
Mã dựng `InspectionOutcome` sử dụng
`inspected_on=inspection_period[0]` và
`inspected_to_on=inspection_period[1]`; với multi-visit/unresolved,
hai scalar không được tự suy diễn thành khoảng bao trùm.
`InspectionEvent.INSPECTION_EXECUTED` cũng được tạo từ
`inspection_period[0]` đối với single-visit.

**Suy luận có giới hạn:** nhóm 772 không phù hợp với kết quả kỳ vọng
nếu chạy *đúng logic importer hiện tại* từ cùng nguồn cho single-visit.
Chưa có bằng chứng xác định thời điểm tạo bản ghi, phiên bản mã đã chạy,
các cập nhật tiếp theo, thao tác nhập tay, hoặc dị biệt snapshot lúc import.
Không được gọi đó là lỗi importer cũ đã chứng minh.

## Gói phân tích offline tiếp theo

`tools/analyze_inspection_period_end_as_start.py` chỉ đọc manifest
và queue đã khóa SHA-256, chạy lại verifier, không kết nối IAP/PostgreSQL.
Đối với 772 trường hợp, báo cáo phân bố theo năm bắt đầu theo nguồn,
độ dài đợt kiểm tra (ngày lịch), và các nhóm thời lượng. Với 120
trường hợp còn lại, báo cáo vị trí scalar với khoảng nguồn và chênh
lệch tới source end. Nó kiểm tra lại chính xác quan hệ ngày của
từng bản ghi (không chỉ tin taxonomy), tổng nhóm và dấu vân tay.

**Lưu ý:** báo cáo này chưa chạy trên WSL ở commit mới; chưa biết
phân bố thực tế theo năm hoặc thời lượng. Không suy đoán giá trị.

## Câu hỏi nghiệp vụ phải xác minh bằng chứng

1. Mẫu 772 tập trung ở năm hoặc giai đoạn import nào? So sánh với
   toàn bộ corpus để tránh suy luận sai từ riêng tỷ lệ xung đột.
2. Các hồ sơ 772 có đợt kiểm tra 2–3 ngày hay kéo dài hơn?
   Nếu cùng dạng, đây là dấu vết cần điều tra, không chứng minh
   logic `end_as_start` đã được cố ý sử dụng.
3. Tìm commit/deployment/ETL đã thực sự nhập hoặc thay `inspected_on`
   ở thời điểm tạo Case. Đối chiếu job logs, audit event, backup và
   nguồn Excel cũ trước khi quy trách nhiệm.
4. Đối chiếu mẫu chứng từ có ngày bắt đầu/kết thúc độc lập: kế hoạch
   kiểm tra, quyết định, biên bản, báo cáo; không tự lấy ngày ký làm
   ngày kiểm tra.
5. Nếu chứng cứ quyết định rằng owner dữ liệu có lỗi, sửa ở **owner
   layer** theo quy trình phê duyệt riêng, lập baseline mới và QA lại;
   không dùng morphology hoặc thống kê để tự mở migration.

Toàn bộ 772/120/6/109 vẫn `DO_NOT_MIGRATE`.
PR #754 và #752 vẫn Draft; không ghi rehearsal/production.


## Batch XXI — fail-closed bugfix after WSL regression failure

User's exact-head WSL run at `8b9699cac4a891fafbdd6797c58ec153b4933562`
returned **170 passed, 1 failed**; forensic report was NOT generated.
The failed negative regression:
`test_forensic_input_drift_fail_closed[manifest_hash-FORENSIC_MANIFEST_HASH_DRIFT]`.
The fixture changed `queue.source_manifest_sha256` and recomputed
`summary.private_triage_sha256`. The previous analyzer only compared
queue/summary to a receipt field, without an independent manifest
anchor. Two self-consistent altered fields therefore bypassed the
negative test. This is a verification-boundary defect, not a source
or importer root-cause finding.

The fix enforces two separate gates **before** any aggregate report
is written: (1) hash the actual previously verified private manifest
and require it equal the receipt and queue/summary source identity;
(2) deterministically rebuild the entire expected blocked review
queue and summary from that independently verified manifest using
`build_triage_queue` and compare their canonical digests to the
supplied queue/summary. An attacker cannot change a visit, scalar,
status, ID, or source hash and merely recompute dependent queue hashes.

New tests preserve the original failing negative case and include
a combined forged queue+summary with rehashed totals, negative
owner-date tampering, private file output and no-overwrite checks.
This bundle is **pending exact-HEAD WSL focused regression and one
offline forensic generation**. Historical source, queue and manifest
files remain unchanged on WSL; no IAP, database write, or migration
authorization is permitted.


## Batch XXI — WSL verification result (06/12/2026)

Exact checked commit `c5a6480f9d2e61e40f6b79542f80cd77697c1453`:
**172/172 focused tests PASS**, including the earlier failing
manifest-hash negative test and the forged queue+summary regression.
The full offline source-bound forensic report was successfully created
at `/home/phuong/gxp-inspection-review.Q9haysrw/end-as-start-forensics.json`;
QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/c5a6480f9d2e-focused-mEfDTOnj/receipt.json`.

The report confirms manifest hash
`0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`
and triage queue hash
`702d6cb32a0ab919fae48cfaf16f6b842c8692bceb0d9bec80475523dc52d1de`
as matching the pinned source lineage. It reports 1,007 blocked records,
772 end-as-start and 120 other-start cases:

- 772 source visits: **707** have elapsed start-to-end difference
  **1 day**; **64** have **2 days**; **1** has **3 days**. The
  percentages are 91.58%, 8.29%, and 0.13%, respectively. These
  measure elapsed calendar days, *not* an asserted inclusive count
  of working/inspection days.
- All 772 occurred across source start years **2001–2026**. The largest
  raw yearly counts are 2023=75, 2022=74, 2020=73; this is NOT a
  rate comparison, because the per-year denominator has not been
  calculated.
- Among 120 other-start cases, scalar start is **after source end
  for 114** and **before source start for 6** (none inside).
  Absolute delta-from-end bands: 0–7 days=42, 8–31=52,
  32–90=21, 91–365=3, over 365=2.

**Interpretation gate:** This is verified date morphology only.
Root cause is NOT confirmed, 0 cases were auto-resolved,
`migration_authorized=false` and `database_mutated=false`.
Historical importer version, prior post-import manual edits and older
source snapshots must be independently investigated before any owner
correction. Future comparisons should normalize by yearly source
cohort counts; raw year peaks alone are not evidence of an incident.


## Batch XXII — normalized denominator follow-through (pending WSL)

The full cohort snapshot was already verified with 172 PASS and
`end_as_start_count=772` at commit
`c5a6480f9d2e61e40f6b79542f80cd77697c1453`.
Raw year peaks alone do not identify a historical importer change.
New offline tool
`tools/analyze_inspection_period_year_cohorts.py`
uses all 1,533 verified source rows, including the 526 pending
candidates and 1,007 blocked, to calculate source-year and elapsed
day-band denominators. It deliberately excludes unknown source,
multi-visit and zero-duration visits from **the rate denominator**,
while accounting for each in the population partition.

All queue/receipt/manifest SHA boundaries must pass and the original
772 source-year partition must be reproduced. Output contains only
aggregate counts and percentages, not owner IDs or private dates.
Its `root_cause_confirmed` and `migration_authorized` remain
false. Additional negative tests cover spoofed queue, duplicate
source IDs, source date modifications, disconnected multi-visit
ranges and the denominator for longer visits.

Full contract: `docs/INSPECTION_PERIOD_YEAR_COHORT_RATE_CONTRACT_20261206.md`.
**Awaiting local WSL offline regression and private output**, no
rehearsal/production writes, no PR merge.
