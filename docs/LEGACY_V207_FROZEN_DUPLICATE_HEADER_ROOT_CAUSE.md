# V207 — Root cause: trùng header trong frozen `db.ktra` snapshot

**Ngày 11/12/2026 — evidence/read-only; không cho phép ghi database.**

## Nguồn và phương pháp

- Người dùng cung cấp workbook `Danh sách Kiểm tra GPs(20261211-031558).xlsb`; SHA256: `c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d`.
- Snapshot cũ đã commit `artifacts/phase3c/legacy_snapshot.json`; SHA256: `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`.
- Tập đối chiếu: đúng **1.533** `db.ktra` có ID hợp lệ, không trùng. Dùng giá trị Excel gốc ở vị trí cột vật lý, chuẩn hóa serial ngày sang dạng xuất trước đây, đối chiếu key snapshot cùng ID bằng chuỗi FNV-1a (chẩn đoán không mật mã) và count. Báo cáo đầy đủ aggregate do trợ lý tạo nằm trong file riêng tư `gxp_v207_duplicate_header_root_cause_report.json` người dùng có thể tải về; **không lưu dữ liệu từng hồ sơ vào PR**.

## Phát hiện nguyên nhân (đã đo)

| Tên header trùng | Cột nguồn thực | Số ô không trống theo cột | Key snapshot khớp |
|---|---|---|---|
| `Ngày nộp` | H8 / S19 / V22 | **1.020 / 917 / 179** | **V22 (CAPA lần 2)** |
| `Ngày T. định` | T20 / W23 | **777 / 172** | **W23 (CAPA lần 2)** |
| `Thẩm định HSĐK` | AL38 / AT46 | **1.496 / 1.496** | **AT46** |
| `Cấp CC` | AR44 / BA53 | **1.496 / 1.496** | **BA53** |
| `Cấp ĐĐK` | AS45 / BB54 | **1.496 / 1.496** | **BB54** |

Ở cả năm nhóm, frozen snapshot chỉ chứa **giá trị của cột trùng tên xuất hiện cuối**. Với `Ngày nộp`, key snapshot được importer cũ xem là ngày nộp hồ sơ trong khi giá trị là ngày nộp **CAPA lần 2**; đây là lỗi source-owner nghiêm trọng, khác với khác phiên bản workbook.

Phân loại giao nhau của **cột H (ngày nộp hồ sơ)** với **cột V (ngày nộp CAPA lần 2)**:
- H có ngày, V không có: **851**.
- H không có ngày, V có ngày: **10**.
- H và V đều có ngày nhưng hai ngày khác nhau: **169**.
- Cả hai không có ngày: **503**.
- **Tổng cộng 1.030** ID có giá trị `Ngày nộp` trong snapshot không phản ánh ngày nộp hồ sơ trong workbook; không được suy thành 1.030 DB records sai hoặc 1.030 UPDATE được duyệt.
- Chênh lệch thuần số bản ghi có ngày: **841** (1.020 − 179), **khác** với 1.030 trường hợp bất nhất theo ID.

Đã đối chiếu trên cùng 1.533 ID các trường không trùng: `Ngày thẩm định`, `Kết quả`, `Đ. giá`, `ĐÁNH GIÁ CUỐI`, `Mã hồ sơ` đều trùng digest nội dung sau khi chuyển định dạng ngày của XLSB; không có bằng chứng mất dữ liệu hàng loạt ở 3 trường kết quả. Ngày nộp ID 1455 có thực trong cột H, nhưng snapshot cũ đã lấy cột V trống.

## Hệ quả triển khai

- Cần bảo vệ 3 ngày nộp như **ba business facts**: `CaseApplication.submitted_on`, `CapaCycle(round_no=1).submitted_on` và `CapaCycle(round_no=2).submitted_on`. Không sửa bằng thao tác đổi toàn bộ key `Ngày nộp` thành H vì sẽ làm mất nguồn CAPA2.
- `Ngày T. định` cũng phải giữ riêng theo hai vòng CAPA.
- Những header trùng kiểu `Thẩm định HSĐK`, `Cấp CC`, `Cấp ĐĐK` có thể mô tả trạng thái ở hai bước khác nhau; chưa cho phép gán hai cột vào cùng canonical owner.
- Mã exporter hiện tại `backend/app/domain/legacy_snapshot.py::_core_header_plan` **đã có cơ chế bảo toàn cột vật lý**, còn importer `_validate_snapshot_source_keys` đang fail-close khi gặp nguồn trùng chưa được duyệt. Không xóa rào chắn để import dữ liệu hàng loạt.
- V207 triển khai thêm offline qualification của frozen snapshot và **tùy chọn** read-only rehearsal audit `CaseApplication.submitted_on` vs frozen key CAPA2 và `CapaCycle(2).submitted_on`; trùng ngày chỉ là tín hiệu, **không chứng minh hành vi nhập lịch sử hoặc bản ghi đúng/sai**.
- Trong tương lai phải đối chiếu original workbook H/S/V với DB theo từng legacy ID và row-version; đánh giá bằng chứng chỉnh sửa sau import, approval từng field và rehearsal restore/replay trước UPDATE.

**Trạng thái:** `FROZEN_SNAPSHOT_ROOT_CAUSE_CONFIRMED / LIVE_CASE_EFFECT_UNVERIFIED / NO_WRITE`. 764 Assessment và 561 Outcome đang bảo vệ không thay đổi; 1.397 trường đã phục hồi không tự động hoàn tác. Owner A cho ba trường kết quả vẫn chờ phê duyệt chính thức, độc lập với lỗi ngày nộp.
