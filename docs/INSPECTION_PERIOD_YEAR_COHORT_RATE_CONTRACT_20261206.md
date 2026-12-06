# Inspection periods — year/visit-duration normalized forensic rates

## Baseline thực tế đã xác minh

- WSL source-bound forensic tại commit
  `c5a6480f9d2e61e40f6b79542f80cd77697c1453`:
  **172 PASS**, 772 end-as-start, 120 other-start,
  1.007 blocked; full private manifest hash
  `0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
- 772 hồ sơ: **707** đợt có ngày kết thúc cách ngày bắt đầu **1 ngày**,
  **64** cách **2 ngày**, **1** cách **3 ngày**; 2001–2026 đều có
  trường hợp. Không dùng số ca tuyệt đối theo năm để kết luận
  năm phát sinh lỗi, vì số lượng hồ sơ mỗi năm không đồng đều.

## Định nghĩa mẫu số và tỷ lệ — Batch XXII

Tool `tools/analyze_inspection_period_year_cohorts.py` chạy hoàn toàn
offline, dùng **toàn bộ 1.533 bản ghi** từ manifest đã được verify,
không chỉ 1.007 hồ sơ queue. Với từng năm nguồn:

- `source_start_year`: năm của **ngày bắt đầu đợt theo nguồn**, không
  phải năm import hoặc năm tạo trong DB.
- `known_single_nonzero_source_visits`: mọi hồ sơ nguồn có **đúng một
  visit hợp lệ với end > start**, gồm cả `PENDING_HUMAN_APPROVAL`
  và `DO_NOT_MIGRATE`. Đây là mẫu số có thể biểu hiện
  `scalar start == source end != source start`.
- `end_as_start`: số hồ sơ thuộc nhóm 772 được xác minh cùng mẫu số.
- `end_as_start_rate_pct`: 100 × end_as_start / mẫu số, làm tròn
  hai chữ số thập phân; không tạo tỷ lệ khi mẫu số bằng 0.

Ngoài năm nguồn, công cụ phân tầng **cùng tập mẫu số** theo
`ONE`, `TWO_TO_THREE`, `FOUR_TO_SEVEN`, `OVER_SEVEN`
(khoảng ngày lịch giữa start/end), để tránh suy diễn từ thời lượng
lịch sử chỉ quan sát ở nhóm xung đột. Trong từng năm/thời lượng,
mẫu số được phân rã chính xác:
`end_as_start + candidate + other_blocked`.

Các bản ghi có `source_visits=[]`, nhiều visit, hoặc visit
`start==end` được tính vào bảng loại trừ tổng hợp, **không** nằm
trong mẫu số. Không lấy `source_state` hoặc `scalar` làm nguồn
ngày thay thế. Mỗi bản ghi chỉ đóng góp tối đa một lần.

Công cụ kiểm tra độc lập manifest, receipt, queue và summary; tái
dựng toàn bộ queue từ manifest, xác minh hash và khớp lại phân bố 772
theo năm với forensic trước đó. Báo cáo chỉ có số liệu tổng hợp,
không chứa tên/ID cơ sở hay ngày riêng lẻ; tệp mới quyền 0600
trong thư mục WSL 0700. Không truy cập IAP/PostgreSQL, không
tự sửa owner, không cấp quyền migration.

## Điều kiện diễn giải

Tỷ lệ theo **năm kiểm tra** vẫn không phải bằng chứng xác định
**năm import** hoặc phiên bản importer đã chạy. Không so sánh
trực tiếp tỷ lệ với một bộ nguồn khác nếu không chứng minh cùng
định nghĩa snapshot/owner và nguồn ngày.

Ngay cả tỷ lệ cao cũng không làm thay đổi `DO_NOT_MIGRATE`.
Trước khi quyết định sửa owner: cần audit trail có provenance thật,
phiên bản triển khai và chứng từ nguồn độc lập.

## Trạng thái

Batch XXII mới ở commit trên nhánh
`localqa-inspection-period-20261205`, **chờ QA WSL**.
Các số tỷ lệ theo năm/độ dài thực tế chưa được tính trên dữ liệu
1.533 hồ sơ trong phiên này. Duy trì PR #754 và #752 ở Draft,
không ghi `gxp_legacy_rehearsal`/`gxp_qlcl`, không migration.
