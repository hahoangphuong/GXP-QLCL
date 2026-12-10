# Quyết định nghiệp vụ và phục hồi dữ liệu Legacy db.ktra — CHƯA PHÊ DUYỆT

**Mục đích:** hồ sơ trình người có thẩm quyền thẩm định, không phải tài liệu cho phép chạy SQL. Căn cứ V173–V179 là snapshot kiểm tra kỹ thuật và bằng chứng đối chiếu DB rehearsal; không phải chứng nhận nguồn tại thời điểm nhập gốc.

## 1. Quy tắc ánh xạ cần phê duyệt

| Trường nguồn | Owner dự kiến | Ghi chú |
| --- | --- | --- |
| `db.ktra.Kết quả` | `CaseAssessment.assessment_result` | Kết quả thẩm định hồ sơ, độc lập với xếp loại kiểm tra |
| `db.ktra.Đ. giá` | `InspectionOutcome.outcome_result` | Đánh giá trong hoạt động kiểm tra; có cả mã A–D và văn bản khác |
| `db.ktra.ĐÁNH GIÁ CUỐI` | `InspectionOutcome.final_evaluation` | Giữ riêng, không suy từ một trong hai trường trên |

PR #755 có importer theo quy tắc dự kiến; Batch 4 tháng 9/2026 chứa logic ngược và xóa 764 Assessment, chỉ được giữ làm **bằng chứng lịch sử**, không tái sử dụng để restore.

**Chưa có xác nhận chính thức của owner nghiệp vụ đối với quy tắc và các trường hợp cá biệt.**

## 2. Phạm vi kiểm tra đã có bằng chứng

1.194 `InspectionOutcome.outcome_result` (555 giá trị xung đột đang được bảo vệ; 403 dấu `-`; 236 SQL NULL); 764 `CaseAssessment.assessment_result` SQL NULL cần thẩm định; hợp nhất thành **1.958 sai lệch cấp trường / 1.403 Case**, 555 Case chung hai owner. 37 nguồn có Legacy ID hợp lệ nhưng không ánh xạ Case nằm **ngoài** kế hoạch phục hồi.

Không suy ra rằng toàn bộ 1.958 sai lệch đều được sửa, hoặc rằng 1.403 Case cần các thao tác cấp Case.

## 3. V180 — chứng cứ thực tế về 442 giá trị `Đ. giá` không thuộc mã A–D

V180 đọc file V178 có SHA256 `22a2946821058d83432a9a402aa9ea0a32555075841115ab7b37ff4bace04a10`. Nhóm 442 bản ghi bao gồm **11 giá trị nguồn phân biệt**:

| Dạng dữ liệu nguồn | Số lượng | Cách xử lý hiện tại |
| --- | ---: | --- |
| `Đạt` | 375 | Giữ nguyên văn, không suy thành A |
| `Kh. Đạt` | 50 | Chưa tự mở rộng thành `Không đạt` |
| `Kh. đạt` | 1 | Giữ nguyên chữ hoa/thường |
| `Kh. Đạt (Chờ báo cáo khắc phục)` | 1 | Giữ điều kiện, không cắt lấy kết luận |
| `Khắc phục` | 6 | Không suy diễn trạng thái CAPA |
| `khắc phục` | 4 | Bảo toàn nguyên văn |
| `Khắc phục (Mức độ 2)` | 1 | Giữ thông tin mức độ |
| `Báo cáo khắc phục` | 1 | Giữ nguyên, không tự động gán kết quả |
| `c` | 1 | Mã có thể là C, phải đối chiếu thêm |
| Chuỗi giống tên người | 1 | Chặn tự động; không công bố giá trị định danh |
| `2` | 1 | Chưa rõ ý nghĩa; chặn tự động |
| **Tổng** | **442** | **Không có quyền cập nhật** |

Tổng cộng **427 trường hợp dạng kết luận**, **12 trường hợp liên quan khắc phục** và **3 trường hợp bất thường**. Các loại này chỉ là **phân tích mô tả**, không phải chuẩn hóa nghiệp vụ được duyệt. `Đ. giá` không thể bị ràng buộc sai rằng chỉ có mã A–D. Không chuyển `Đạt` → `A`, `Kh. Đạt` → `C/D`, hoặc `c` → `C` khi chưa có quyết định rõ.

**Ghi chú kiểm tra:** `RESULT_TEXT_REVIEW` do script V180 quy tắc từ khóa phát hiện 427 dòng và `OTHER_TEXT_REVIEW` 14 dòng; không đồng nghĩa 427 dòng đều chắc chắn đã được cơ quan có thẩm quyền phê duyệt là kết luận cuối. 60 mẫu yêu cầu trong script thực tế chỉ in ra 21 dòng vì lấy tối đa 10 mỗi nhóm; dữ liệu tổng hợp vẫn đủ 442/11 giá trị nguồn.

## 4. Trình tự ra quyết định đề xuất

1. **Phê duyệt chính sách:** người phụ trách nghiệp vụ quyết định ngữ nghĩa ba trường nguồn và ngoại lệ, kèm người phê duyệt, thời điểm, phạm vi, phiên bản nguồn.
2. **Phân xử dữ liệu:** dùng V179 CSV private để đọc, tìm kiếm và đối chiếu; quyết định riêng từng trường; giữ nguyên 555 giá trị Outcome đang khác nguồn nếu chưa có chứng cứ phù hợp.
3. **Chứng cứ import:** đối chiếu phiên bản workbook, snapshot, script import và lịch sử sửa dữ liệu; timestamp giống nhau không đủ chứng minh nguồn gốc nghiệp vụ.
4. **Phục hồi khả nghịch:** backup/restore rehearsal, xác minh khóa Case/Site/Assessment/Outcome, row-version, giá trị gốc, phát hiện các bản ghi mới/đã thay đổi; transaction với abort-on-drift; báo cáo trước/sau; diễn tập rollback trên bản sao.
5. **Thẩm định độc lập:** reviewer khác người triển khai xác nhận các mục được phép sửa. Không dùng CSV/V179 làm input trực tiếp cho UPDATE.
6. **Triển khai từng đợt sau khi được phép:** kiểm tra lại toàn bộ owner và nguồn trong transaction, áp dụng đúng tập phê duyệt, đối chiếu hậu triển khai, lưu audit trail và bằng chứng rollback.

## 5. Những điều chưa đủ điều kiện

- [ ] Chữ ký/phê duyệt owner về ba ánh xạ nguồn.
- [ ] Chứng cứ phiên bản nguồn tại đúng thời điểm import gốc.
- [ ] Phê duyệt theo từng trường và ngoại lệ.
- [ ] Backup rehearsal đã kiểm thử restore và diễn tập rollback.
- [ ] Mã apply mới, tách khỏi Batch 4, qua kiểm thử dương/âm, idempotency, concurrency, abort-on-drift.
- [ ] Phê duyệt triển khai trên database thử nghiệm.

**Tính đến V180:** 0 phê duyệt; 0 UPDATE; các PR #755 và #756 còn Draft. V179 đã xuất CSV/Markdown riêng tư để review, không ghi database. Nội dung CSV cần giữ trong khu vực hạn chế, không đưa lên GitHub hoặc nhật ký công khai.

## 6. V181 — kiểm tra ngữ cảnh nguồn cho 15 hồ sơ chưa rõ (chưa có quyết định)

V180 từ V178 xác nhận chính xác **442 bản ghi ngoài mã A–D / 11 giá trị nguồn**. V181 dự kiến ghép với snapshot `db.ktra` và V178 đã khóa SHA; không tự chuẩn hóa, không ghi database:

- **427 trường hợp kết luận dạng chữ:** giữ nguyên `Đạt`, `Kh. Đạt`, `Kh. đạt` và chuỗi điều kiện, không biến đổi A–D và không cắt thông tin chờ khắc phục.
- **12 trường hợp khắc phục:** đối chiếu `Kết quả`, `Đ. giá`, `ĐÁNH GIÁ CUỐI`, tên biểu mẫu, biên bản và cột liên quan. `Khắc phục` không mặc nhiên là CAPA đã đạt hoặc chưa đạt.
- **3 trường hợp bất thường:** giá trị chữ thường `c`, một chuỗi giống tên người, và `2`. Phải kiểm tra ngữ cảnh gốc, cột trùng nội dung, bằng chứng nhập liệu và hồ sơ giấy trước khi quyết định. Không công bố giá trị giống tên người trong tệp version control.

**Bằng chứng cần chốt để phân xử:** tên trường gốc; văn bản ở các trường lân cận; Case/Outcome owner và `row_version`; nguồn workbook/phiên bản VBA; thời điểm và người có thẩm quyền cập nhật; đặc biệt không coi sự trùng giá trị giữa hai cột là bằng chứng nhập nhầm tự động.

V181 tạo báo cáo tư nhân riêng cho đúng 15 hồ sơ; kết quả ra terminal phải được ẩn giá trị giống tên người. **Dữ liệu V181 không thể trực tiếp làm lệnh UPDATE.**

## 7. V181B — kết quả kiểm tra 15 hồ sơ (đã qualification)

**VM qualification:** chính xác 72/72 `unittest` PASS; chương trình V181 kiểm tra nguồn thực tế PASS. Candidate `f6fc557a746a0581af4b3aed128a21cfc56f9f3d`, báo cáo riêng tư `v181b-source-context-20261210T085952Z-1798452.json`, SHA256 `0f68fc81cdcc0110dfd321f650b83de4aa9f129cc68aa122921c0b54fe71edcf`. Tập nguồn: 442 non-A–D, 11 giá trị nguồn, 427 dạng kết luận, 12 liên quan khắc phục, 3 bất thường.

| Nhóm | Legacy ID | Quan sát nguồn được xác minh | Trạng thái quyết định |
| --- | --- | --- | --- |
| Chữ thường `c` | 507 | Không có cột nguồn khác trùng `Đ. giá` | Xem hồ sơ gốc; không tự đổi `C` |
| Chuỗi giống tên người | 1146 | `Đ. giá` **trùng chính xác cột `B. bản`** ở cùng hàng | Nghi vấn sao chép/nhập sai cột; không kết luận chắc chắn, giữ nguyên dữ liệu nguồn |
| Khắc phục | 1241, 1275, 1277, 1304, 1314, 1318, 1319, 1328, 1329, 1330, 1351, 1352 | Không có cột khác trùng chính xác `Đ. giá` | Đối chiếu `Kết quả`, `ĐÁNH GIÁ CUỐI`, hồ sơ CAPA/BBKT; không tự suy CAPA trạng thái |
| Số `2` | 1387 | Không có cột khác trùng chính xác `Đ. giá` | Chưa rõ ý nghĩa; không coi là mã A–D |

**Giới hạn:** kiểm tra bằng nhau không chứng minh ý định nhập liệu; không tìm thấy cột khác trùng không chứng minh giá trị đúng. Chưa có phê duyệt owner, không có UPDATE/merge/deploy. Trong bản phát hành tài liệu công khai, **không đưa giá trị dạng tên người** vào PR.

## 8. V181C — đối chiếu ba cột nghiệp vụ của 15 hồ sơ (read-only)

Đối chiếu trên báo cáo riêng tư V181B SHA256 `0f68fc81cdcc0110dfd321f650b83de4aa9f129cc68aa122921c0b54fe71edcf` (không truy vấn lại database). Các giá trị dưới đây lấy từ bản ghi nguồn, không chứng minh ý nghĩa cuối cùng hoặc trạng thái hiện tại trong hệ thống.

| Nhóm | Legacy ID | Số |
| --- | --- | ---: |
| `Đ. giá` thuộc nhóm khắc phục; `Kết quả=Đạt`; `ĐÁNH GIÁ CUỐI=Đạt` | 1275, 1277 | 2 |
| `Đ. giá` thuộc nhóm khắc phục; `Kết quả=Đạt`; đánh giá cuối rỗng hoặc `-` | 1241, 1304, 1319, 1328, 1351 | 5 |
| `Đ. giá` thuộc nhóm khắc phục; `Kết quả` rỗng; đánh giá cuối `Đạt` | 1318 | 1 |
| `Đ. giá` thuộc nhóm khắc phục; cả `Kết quả` và đánh giá cuối rỗng | 1314, 1329, 1330, 1352 | 4 |
| **Tổng** | | **12** |

Tổng 12: 7 `Kết quả=Đạt`, 5 `Kết quả` rỗng; 3 đánh giá cuối `Đạt`, 9 đánh giá cuối rỗng hoặc `-`. **Không tự động ghi đè `Đ. giá` bằng `Kết quả` hoặc kết luận đánh giá cuối**; không tạo/trạng thái hóa CAPA dựa duy nhất trên chuỗi khắc phục.

Ngoại lệ:
- ID 507: `Đ. giá=c`, `Kết quả=-`, đánh giá cuối `Đạt`. Chưa phê duyệt quy đổi chữ thường `c` sang mã C.
- ID 1146: `Đ. giá` trùng chính xác `B. bản`; `Kết quả=Đạt`, đánh giá cuối `Đạt`. Nghi vấn nhập nhầm cột/copy, chưa có kết luận. Không công bố raw value dạng tên người.
- ID 1387: `Đ. giá=2`; `Kết quả=Đạt`, đánh giá cuối `Đạt`. Không suy đoán ý nghĩa số 2 nếu thiếu chứng cứ.

**Quyết định tạm thời:** giữ nguyên nguyên văn 427 kết luận dạng chữ; giữ 12 hồ sơ khắc phục và 3 bất thường ở trạng thái review-only. Duy trì 0 field approvals, 0 database writes; PR Draft, chưa merge/deploy. Kết luận cuối cần kiểm tra biên bản gốc và người có thẩm quyền xác nhận.

## 9. V182 — người phụ trách nghiệp vụ xác nhận xếp loại A–D và 1–4

**Quy tắc nghiệp vụ đã được người sử dụng xác nhận (2026-12-10):** xếp loại đánh giá có bốn mức `A/B/C/D`, tương ứng `1/2/3/4`. Có thể chuẩn hóa về `A/B/C/D`.

| Giá trị nguồn đứng độc lập | Giá trị chuẩn |
| --- | --- |
| `A`, `a`, `1` | `A` |
| `B`, `b`, `2` | `B` |
| `C`, `c`, `3` | `C` |
| `D`, `d`, `4` | `D` |

**Giới hạn chặt:** chỉ áp dụng cho token đứng độc lập sau khi loại bỏ whitespace hai đầu, tại owner `InspectionOutcome.outcome_result` nhận `db.ktra.Đ. giá`. `Đạt`, `Kh. Đạt`, `Khắc phục (Mức độ 2)`, văn bản tự do và `Kết quả`/đánh giá cuối **không tự động chuyển thành mã**. Không gán trạng thái CAPA từ chuỗi đánh giá.

Đã cập nhật **đường import mới** để ánh xạ mã đơn về A–D ở cả expected-fields và entity-create, với utility đơn chức năng `backend/app/domain/inspection_grade.py`. Giữ nguyên dữ liệu Legacy gốc. Khi import vào database có bản ghi hiện hữu, kiểm tra collision vẫn chặn việc ghi đè trái phép. Quy tắc này **không mở quyền sửa lịch sử**. ID 507 `c` → `C` và ID 1387 `2` → `B` **chỉ là kết quả quy tắc chuẩn hóa của nguồn**, không phải xác nhận đã thực hiện UPDATE.

**Trạng thái kỹ thuật:** V182 chưa kiểm thử VM exact-head. Sau khi kiểm thử, cần đo số bản ghi nguồn mã 1–4/a–d và ảnh hưởng thực tế trước khi thiết kế migration riêng. Việc chuẩn hóa mã không thay thế phê duyệt phục hồi 1.958 sai lệch lịch sử.

## 10. V182 — qualification mã chuẩn trên 1.533 Legacy ID (đã PASS)

V182 chạy VM trên chính xác candidate `bd8f7e795307e5968146d32eb3d1ba39ca9323fb`: **82/82 unittest PASS**; SHA-pinned source kiểm kê đủ **1.533** ID hợp lệ. Tập kết quả:

| Nhóm | Số |
| --- | ---: |
| Giá trị đã đúng chuẩn A–D | 752 |
| Cần chuẩn hóa mã | 2 |
| Giá trị trống | 226 |
| Giữ nguyên nguyên văn các giá trị khác | 553 |
| **Tổng** | **1.533** |

Chỉ có 2 thay đổi canonical token hiện diện trong snapshot: Legacy ID 507 `c → C`, ID 1387 `2 → B`. Không có quyền thay đổi trực tiếp dữ liệu cũ, không gán CAPA từ văn bản.

**Việc cần xác minh tiếp:** 553 `PRESERVE_LITERAL` bao gồm 442 non-A–D đã xác minh trong V178/V180 và **113 giá trị còn lại** ngoài tập review đó. Chưa suy ra 113 dòng này là bất thường hay cần UPDATE; phân tích nguồn và độ phủ trước khi đưa ra kết luận.


## 11. V183 — phân ranh dữ liệu chưa nằm trong hồ sơ review

**Làm rõ phép giao:** Trong 442 dòng source non-A–D của V178, có chính 2 token `c` và `2` nay được chuẩn hóa bởi V182. Vì vậy, chỉ 440 dòng trong tập V178 vẫn thuộc 553 `PRESERVE_LITERAL`. Nhóm bên ngoài tập V178 có **553 − 440 = 113 dòng**, không phải 111.

`tools/audit_legacy_grade_source_coverage_v183.py` sẽ kiểm kê toàn bộ 1.533 Legacy ID dựa trên nguồn đã khóa SHA256, đối chiếu chính xác V178, và lưu giá trị 113 dòng ngoài review vào JSON riêng tư trên VM. Terminal chỉ hiển thị giá trị trong danh sách sentinel không nhạy cảm, các giá trị khác được gộp thành `[REDACTED_OTHER]`. Không tạo quyết định hoặc lệnh UPDATE. **V183 đang chờ qualification VM.**
