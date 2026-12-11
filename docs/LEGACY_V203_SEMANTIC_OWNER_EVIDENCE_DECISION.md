# V203 — Hồ sơ đánh giá chứng cứ owner ba trường Legacy db.ktra

**Trạng thái:** `PROPOSED_FOR_BUSINESS_ADJUDICATION` — **chưa phê duyệt; không cho phép UPDATE, rollback, merge, deploy**. Ngày lập 2026-12-11. Phạm vi: rehearsal `gxp_legacy_rehearsal`; chỉ sử dụng chứng cứ đã có trong Git và các báo cáo VM khóa SHA256. Không đưa các giá trị cá nhân hay bản ghi riêng tư lên GitHub.

## 1. Điểm mới sau V202

V202 đã quét 1.969 file Git; 154 file có ít nhất một thuật ngữ. Riêng 42 file thuộc nhóm văn bản/đặc tả hoặc thiết kế được trích ra. Nguồn mạnh nhất không phải tài liệu `DESIGN_ONLY` mà là **báo cáo kiểm tra binding VBA gốc** (`docs/LEGACY_V86_VBA_BINDINGS_AND_OWNER_JOINT_AUDIT.md`) và **bằng chứng nguồn theo hàng thật** (`docs/LEGACY_SOURCE_PARITY_BATCH_XL_20261207.md`). Đây là chứng cứ gián tiếp từ hồ sơ đối chiếu: V203 **chưa tự kiểm lại bytes** các file VBA `MainForm.frm`/`RecordForm.frm` gốc, phiên bản workbook hoặc thời điểm import.

| Cột nguồn | Bằng chứng UI/VBA | Owner đang được importer dùng | Nhận định V203 |
|---|---|---|---|
| `Kết quả` (cột 12) | `edDKKetqua`, nhóm hồ sơ, sau `Ngày thẩm định` và `Người thẩm định` | `CaseAssessment.assessment_result` | **Ứng viên ưu tiên A**, chờ xác nhận chính thức |
| `Đ. giá` (cột 17) | `edKTKetqua`, nhóm kiểm tra thực tế | `InspectionOutcome.outcome_result` | **Ứng viên ưu tiên A**, giữ nguyên cả giá trị không phải A–D |
| `ĐÁNH GIÁ CUỐI` (cột 28) | `edDanhgiaCuoi`, nhóm xử lý tiếp sau kiểm tra/khắc phục | `InspectionOutcome.final_evaluation` | Giữ riêng, không suy diễn CAPA/trạng thái |

Nguồn:
- `docs/LEGACY_V86_VBA_BINDINGS_AND_OWNER_JOINT_AUDIT.md` § Original source evidence: xác nhận `MainForm.SetDataControl` và `DataKTCl`, các cột 12/17/28; cảnh báo source-version chưa được chứng minh.
- `docs/LEGACY_SOURCE_PARITY_BATCH_XL_20261207.md` § A: hồ sơ nguồn ID **1455** có `Kết quả=Đạt`, `Đ. giá=A`, minh họa hai miền giá trị khác nhau. **Lưu ý:** chính tài liệu này nêu `Ngày nộp` nguồn rỗng nhưng màn hình VBA thể hiện ngày; phiên bản nguồn chưa hoàn toàn thống nhất.
- `frontend/qa/UI_FIELD_PARITY_MATRIX.md`: nhãn màn hình Legacy `Kết quả thẩm định` (Assessment), `Đánh giá kết quả` (Outcome), `Đánh giá cuối` (Final).
- `docs/legacy-db-ktra-human-adjudication-and-recovery-readiness.md` §1 và §9: ánh xạ A ở trạng thái **chờ phê duyệt**; đã có xác nhận của người dùng rằng mã xếp loại `A/B/C/D` tương ứng `1/2/3/4` cho token đứng độc lập, **không** cấp quyền sửa lịch sử.
- `docs/INSPECTION_CASE_LIFECYCLE_OWNER_MATRIX.md`: giữ riêng ba owner theo giai đoạn hồ sơ, kiểm tra, đánh giá cuối.
- `docs/DB_KTRA_DOMAIN_CONTRACT_DESIGN.md` và `artifacts/legacy_audit/db_ktra_domain_contract_v1.json`: ánh xạ **B** (`Kết quả → InspectionOutcome`) mâu thuẫn với chứng cứ VBA/Batch XL. Tài liệu tự ghi `DESIGN_ONLY`, không triển khai, không phải quyết định owner được duyệt. **Không xóa tài liệu lịch sử**; ghi nhận xung đột và yêu cầu giải quyết bằng minh chứng/biên bản nghiệp vụ.

## 2. Xếp hạng độ tin cậy (không thay cho phê duyệt)

1. **Cao nhất trong dữ liệu hiện có:** binding từ file VBA gốc **theo báo cáo V86**, với `edDKKetqua` và `edKTKetqua` độc lập. Cần kiểm lại xuất xứ, file hash, phiên bản; không tự biến thành chứng cứ thực thi.
2. **Bổ trợ độc lập:** snapshot ID 1455 và khác biệt miền giá trị; trường `Kết quả` thường là kết luận dạng chữ, `Đ. giá` có A–D và cả văn bản khác. Một bản ghi/miền giá trị không chứng minh mọi hàng.
3. **Bổ trợ cấu trúc:** UI/owner matrix và importer hiện hành. Mã nguồn chứng minh **logic được lập trình**, không chứng minh lệnh import đã chạy và không chứng minh nguyên ý nghiệp vụ.
4. **Mâu thuẫn cần ghi nhận:** `DESIGN_ONLY` cho phương án B. Không dùng một bản thiết kế đơn lẻ để rollback các bản ghi đã có audit; cũng không bỏ qua sự tồn tại của nó.
5. **Không có bằng chứng đủ:** phiên bản workbook lúc import, nhật ký chạy import gắn từng bản ghi, phê duyệt cá thể, xác nhận trực tiếp owner của 3 trường theo biểu mẫu nghiệp vụ gốc.

**Nhận định:** phương án **A là hướng đề xuất đưa cho owner phê duyệt**, không phải một thay đổi đã được duyệt. Phương án B chưa có chứng cứ VBA hỗ trợ tương đương; giữ như giả thuyết cần bác bỏ/xác nhận chính thức.

## 3. Ảnh hưởng dữ liệu đã xác minh

Kết quả VM đã qua qualification:
- V197: 109/109 PASS; 553 Outcome `row_version=2`, 2 Outcome `row_version=3`, sáu hồ sơ phức tạp bổ sung tiếp tục HOLD.
- V198: 120/120 PASS, nguồn 555/555 khớp. Trong 555, 528 token A/B/C, 19 `Kh. Đạt`, 7 chuỗi khắc phục, 1 chuỗi phi cấu trúc (không công bố raw).
- V199: 137/137 PASS, **28 ca ưu tiên không trùng lặp** = 27 non-grade cộng 1 grade version 3. 1 ca non-grade cũng version 3.
- V200: 148/148 PASS; 764 Assessment đã phục hồi từ `Kết quả`, trong đó 555 case giao với Outcome đang HOLD và 209 Assessment-only.
- V201: 160/160 PASS; cả phương án A/B **đều không được phê duyệt**.
- V202: 173/173 PASS; 1.969 Git files, 154 matched, 42 file văn bản/thiết kế được xem xét, 257 định dạng không hỗ trợ và 2 quá lớn.

Báo cáo khóa SHA:
- V201: `dff17bce70c229ed746ded0680365fca8a8ebaa1b4b02a23687bd32bbd05787e`.
- V202: `7737e4ee0fd2eb01512f70f1f231a3034486e4c574332039b06d8dcf7cc8063f`.

Giữ nguyên **1.397 trường đã phục hồi** theo V186/V189; trong đó **764 Assessment có owner nghiệp vụ chờ xác nhận**. Giữ nguyên **561 Outcome đang HOLD**, không chuyển `Kết quả` sang Outcome, không thay bằng `Đ. giá` tự động. Các số lượng 764/555/561 có chồng lấn — không cộng thành số Case độc lập. Tất cả phạm vi đề xuất đều ở chế độ **no-write**.

## 4. Các quyết định nghiệp vụ cần ghi rõ

| Quyết định | Đề xuất để owner xét duyệt | Trạng thái |
|---|---|---|
| 01 | `Kết quả` cột 12 chỉ phản ánh kết quả thẩm định hồ sơ, thuộc `CaseAssessment.assessment_result` | **CHƯA DUYỆT** |
| 02 | `Đ. giá` cột 17 phản ánh kết quả đánh giá kiểm tra thực tế, thuộc `InspectionOutcome.outcome_result` | **CHƯA DUYỆT** |
| 03 | `ĐÁNH GIÁ CUỐI` cột 28 là kết luận cuối khác với hai trường trên, thuộc `InspectionOutcome.final_evaluation` | **CHƯA DUYỆT** |
| 04 | Giữ nguyên literal `Đạt`/`Kh. Đạt`/`Khắc phục`; chỉ chuẩn hóa mã độc lập A–D, 1–4 theo quy tắc được xác nhận, **không dùng để cấp phép UPDATE lịch sử** | CẦN XÁC NHẬN PHẠM VI |
| 05 | Đối chiếu riêng 28 ca đặc biệt và 6 Outcome phức tạp, đặc biệt hai `row_version=3`; không có auto-overwrite | **HOLD** |

Để ghi quyết định: **người phê duyệt**, **chức danh**, **thời điểm**, **định danh nguồn VBA/workbook và hash**, **phạm vi các trường**, **ngoại lệ**, **căn cứ hồ sơ giấy/biên bản**, **biên bản soát xét độc lập**. Không đưa thông tin phê duyệt chưa có vào PR.

## 5. Các gate trước bất kỳ thao tác ghi dữ liệu nào

- Xác minh trực tiếp bytes VBA `MainForm.frm` / `RecordForm.frm` và cột tương ứng của workbook thực tế (không chỉ tài liệu dẫn chiếu).
- Xác định/biện giải phiên bản nguồn, sửa sai khác ngày ở ID 1455 thay vì coi các nguồn đồng nhất.
- Chủ sở hữu nghiệp vụ chấp thuận 3 ý nghĩa trường; hội đồng/phân quyền tương ứng phê duyệt ngoại lệ 28+6.
- Chứng cứ mỗi Outcome hiện hữu: phiên bản/các thay đổi hợp lệ sau import; `row_version=3` cần provenance bổ sung.
- Trước một apply trong tương lai: backup rehearsal + kiểm thử restore, manifest theo trường, owner/site/case identity, optimistic `row_version`, so sánh byte-for-byte old value và SHA source, rehearsal dry-run, abort-on-drift, audit log, reviewer độc lập, rollback có kiểm thử.
- Cho tới khi mọi gate đạt: **0 DB writes, 0 rollback approvals, không merge/deploy forensic PR**.

## 6. Quyết định kỹ thuật V203

**PROPOSED_DIRECTION=A_WITH_DIRECT_VBA_VERIFICATION_PENDING**.

Không ban hành quyết định chính thức thay người phụ trách nghiệp vụ; không kết luận phương án B đã bị bác bỏ bằng chứng thực nghiệm; không khởi chạy migration/repair. Mục tiêu là tránh lặp lại các vòng điều tra một thông tin đã có dấu vết trực tiếp, trong khi vẫn giữ nguyên rào chắn bảo vệ dữ liệu.


## 7. Addendum 2026-12-11 — đã kiểm tra trực tiếp bản VBA do người dùng cung cấp (V204+)

Trong lượt VM V204, six VBA candidates chỉ là test fixtures `tests/fixtures/c5e_certificate_detail`, không chứa ba control. Đây chỉ là giới hạn của VM và **không có nghĩa nguồn VBA gốc không tồn tại**. Bộ `GXP-VBA code(7).zip` đã được tìm lại từ tệp đính kèm của người dùng và kiểm tra trực tiếp trong môi trường phân tích, **không copy byte nội dung VBA lên Git**.

- ZIP SHA256 `6227fb0a6b3d74fa0f4cc655b94b021a40d65a508c2f2eefc62f1724c7b89ff7`.
- `MainForm.frm`: 281,199 bytes, SHA256 `f6d8138658cfcdd3999abbb1d6b08b552efd607df78fda8a10257291386c36b4`.
- `RecordForm.frm`: 153,143 bytes, SHA256 `9c656a194839c5847789f4c12fcae67d392ed64f7053e241426865e527089b1d`.

Đã đối chiếu **hai assignment cụ thể** thay vì chỉ dò tên control:

| Trường | `MainForm.frm` control assignment | Column assignment | Hằng số | Cột tính được (1-based) |
|---|---|---|---|---:|
| `Kết quả` | dòng 862 `DataKT(4)=edDKKetqua` | dòng 877 `DataKTCl(4)=ColDB_HSDK_Ktra+4` | `ColDB_HSDK_Ktra=8` | **12** |
| `Đ. giá` | dòng 863 `DataKT(9)=edKTKetqua` | dòng 878 `DataKTCl(9)=ColDB_NgayKtra+4` | `ColDB_NgayKtra=13` | **17** |
| `ĐÁNH GIÁ CUỐI` | dòng 865 `DataKT(16)=edDanhgiaCuoi` | dòng 880 `DataKTCl(16)=ColDB_DGiaC_Ktra` | `ColDB_DGiaC_Ktra=28` | **28** |

`RecordForm.frm` independently contains the same three baseline constants. The 1-based columns 12/17/28 are therefore **DIRECT_VBA_BINDING_VERIFIED** for this exact user-supplied archive. This replaces earlier limitation "V203 chưa tự kiểm lại bytes VBA" **for this particular archive only**.

Remaining gate **SOURCE_VERSION_AT_ORIGINAL_IMPORT_UNPROVEN**: chưa chứng minh ZIP này là phiên bản VBA/workbook thực tế đã chạy khi import hoặc đã được dùng để ghi các Case trên DB. Việc ghép các control vào semantics người dùng vẫn là kết luận theo vùng màn hình + tài liệu nghiệp vụ; cần owner ký xác nhận. Không thay đổi trạng thái `PROPOSED_DIRECTION=A`, không phê duyệt UPDATE/rollback, không động tới 764 Assessment hay 561 Outcome.
