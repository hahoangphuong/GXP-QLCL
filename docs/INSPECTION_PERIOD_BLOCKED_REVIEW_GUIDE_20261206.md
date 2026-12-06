# Inspection periods — rà soát nghiệp vụ 1.007 hồ sơ bị chặn

**Mục đích:** sắp xếp việc rà soát của người có thẩm quyền, không tự
sửa ngày, không thay trạng thái nguồn, không mở quyền migration.

## Nguồn bằng chứng đã xác nhận

- Snapshot: `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`.
- Review dossier: 1.533 hồ sơ, 526 ứng viên, 1.007 hồ sơ chặn,
  532 segments. Manifest canonical SHA-256
  `0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
- Lượt QA `1c86f32ff4cb071c6999b653921c1790b6899540`:
  148 PASS, `private_dossier_integrity=VERIFIED`. Shadow PostgreSQL
  526/532, idempotency và rollback đã được xác minh tại commit trước.
- Kết quả mới ở đây **chưa được chạy WSL**.

## Thứ tự xử lý đề xuất (không tự đánh giá đúng/sai)

| Ưu tiên | Nhóm | Số hồ sơ theo baseline | Hướng rà soát |
|---|---|---:|---|
| 1 | `MULTI_SCALAR_CONFLICT` | 6 | Đối chiếu từng đợt kiểm tra với scalar đang có. Không tạo khoảng bao trùm từ ngày đầu tới ngày cuối |
| 2 | `SCALAR_SOURCE_CONFLICT` | 892 | Đối chiếu ngày kiểm tra nguồn với scalar đang lưu; ghi lại chứng cứ giải quyết khác biệt |
| 3 | `SOURCE_DATE_UNRESOLVED` | 109 | Tìm chứng cứ ngày thực tế; khi chưa có, giữ nguyên trạng thái không đủ điều kiện |
| | **Tổng bị chặn** | **1.007** | **DO_NOT_MIGRATE** cho tất cả |

Trong nhóm `SCALAR_SOURCE_CONFLICT`, bộ phân loại đã có
`scalar_conflict_morphology` khi nguồn hỗ trợ. Đây chỉ là **mô tả sự
khác nhau** (ví dụ scalar start trùng source end), tuyệt đối không cho
phép sửa tự động. Không gán morphology cho hồ sơ thiếu dữ liệu.

## Tệp đầu ra riêng tư

`tools/build_inspection_period_blocked_review_queue.py` hoạt động
**offline** trên manifest và receipt đã xác minh; gọi bộ
`verify_inspection_period_decision_dossier.py` trước. Nó không truy
cập IAP, không tạo kết nối database, không thực hiện SQL ghi dữ liệu.

- `blocked-review-queue.json`: toàn bộ 1.007 hồ sơ bị chặn, có legacy
  ID, Case/Outcome nếu có, source visits, scalar quan sát, nhóm xử lý,
  mức ưu tiên, hướng kiểm tra, `review_state=UNREVIEWED`,
  `migration_decision=DO_NOT_MIGRATE`, `auto_resolved=false`.
- `blocked-review-summary.json`: chỉ số lượng theo nhóm, số lượng
  morphology đã có và SHA-256 của queue; không chứa ID, UUID hoặc
  ngày nguồn.

Bắt buộc lưu tại thư mục WSL riêng quyền 0700; file quyền 0600.
Không `git add`, không upload vào PR, không chuyển lên cloud.
Không mở file riêng tư trong công cụ đồng bộ dữ liệu công khai.

## Quy trình quyết định nghiệp vụ

Với mỗi hồ sơ, người rà soát xác nhận **chứng cứ nguyên bản** về ngày,
số đợt, tên cơ sở và quan hệ Case/Outcome. Mọi phán đoán phải có nguồn,
vị trí chứng cứ, người rà soát và thời điểm rà soát; cần phân biệt ngày
kiểm tra thực tế với ngày biên bản hoặc ngày quyết định.

Có ba kết quả nghiệp vụ nên ghi vào một hồ sơ quyết định **riêng**:
(1) chứng cứ đủ và nhất quán để đề xuất điều chỉnh owner đúng quy trình;
(2) chứng cứ mâu thuẫn, giữ chặn; hoặc (3) chưa đủ chứng cứ, cần bổ sung.
**Không sửa trực tiếp file queue để biến `DO_NOT_MIGRATE` thành candidate**.
Các sửa đổi hợp lệ phải được thực hiện tại owner/source tương ứng và
chạy lại toàn bộ planner, digest, regression và shadow QA trên bằng
chứng mới; không giữ nguyên ba hash cũ để hợp thức hóa thay đổi.

Việc lựa chọn ưu tiên 1→3 nhằm sắp xếp công việc, không phải kết luận
nhóm ít hồ sơ nguy hiểm hơn hoặc đủ chứng cứ hơn.

## Điều kiện an toàn

- Không cho phép tạo queue nếu manifest bị chỉnh sửa, thiếu file,
  quyền truy cập không riêng tư hoặc nguồn/owner khác baseline.
- Tất cả 526 ứng viên đã xác minh vẫn nằm ngoài queue; không được
  lẫn với 1.007 hồ sơ bị chặn.
- Queue mặc định không được ghi đè và không có bất kỳ lệnh
  `--apply`, `--approve` hoặc SQL nào.
- PR #754/#752 vẫn Draft. Không ghi rehearsal/production hay cấp
  phép migration dựa vào queue.


## Batch XIX — Kết quả WSL thực tế đã xác nhận

Lượt chạy chính xác trên commit `536c78de7e2dc042864d6844aef97e7c03b4f6d2`:

- **158/158** focused regression PASS.
- Tạo queue riêng tư thành công tại
  `/home/phuong/gxp-inspection-review.Q9haysrw/blocked-review-queue.json`,
  cùng tệp tổng hợp `blocked-review-summary.json`.
- **1.007** hồ sơ bị chặn, `reviewed_count=0`,
  `migration_authorized=false`, `source_dossier_integrity=VERIFIED`.
- Nhóm: `MULTI_SCALAR_CONFLICT=6`,
  `SCALAR_SOURCE_CONFLICT=892`, `SOURCE_DATE_UNRESOLVED=109`.
- Trong 892 hồ sơ `SCALAR_SOURCE_CONFLICT`:
  `SCALAR_START_EQUALS_SOURCE_END=772` (86,55%),
  `SCALAR_START_DIFFERENT_END_NULL=120` (13,45%).
- Queue digest:
  `702d6cb32a0ab919fae48cfaf16f6b842c8692bceb0d9bec80475523dc52d1de`.
- Source manifest digest:
  `0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
- QA receipt ở WSL:
  `/home/phuong/gxp-qa-receipts/inspection-period/536c78de7e2d-focused-slyd2u1M/receipt.json`.

**Hướng nghiên cứu nghiệp vụ tiếp theo:** cần xác minh bằng chứng
nguồn của nhóm 772 trường hợp `scalar start == source end`, tìm
nguyên nhân lặp lại ở owner/import lịch sử và loại trừ ngoại lệ.
Tỷ lệ lớn **không** có nghĩa dữ liệu scalar tự động sai hoặc đã
đủ chứng cứ để sửa; toàn bộ 772 vẫn `DO_NOT_MIGRATE`.
Nhóm 120 hồ sơ khác ngày và 6 hồ sơ multi/scalar vẫn phải được
đánh giá riêng. Không có giao dịch ghi DB nào được cấp phép.
