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

## 3. Trình tự ra quyết định đề xuất

1. **Phê duyệt chính sách:** người phụ trách nghiệp vụ quyết định ngữ nghĩa ba trường nguồn và ngoại lệ, kèm người phê duyệt, thời điểm, phạm vi, phiên bản nguồn.
2. **Phân xử dữ liệu:** dùng V179 CSV private để đọc, tìm kiếm và đối chiếu; quyết định riêng từng trường; giữ nguyên 555 giá trị Outcome đang khác nguồn nếu chưa có chứng cứ phù hợp.
3. **Chứng cứ import:** đối chiếu phiên bản workbook, snapshot, script import và lịch sử sửa dữ liệu; timestamp giống nhau không đủ chứng minh nguồn gốc nghiệp vụ.
4. **Phục hồi khả nghịch:** backup/restore rehearsal, xác minh khóa Case/Site/Assessment/Outcome, row-version, giá trị gốc, phát hiện các bản ghi mới/đã thay đổi; transaction với abort-on-drift; báo cáo trước/sau; diễn tập rollback trên bản sao.
5. **Thẩm định độc lập:** reviewer khác người triển khai xác nhận các mục được phép sửa. Không dùng CSV/V179 làm input trực tiếp cho UPDATE.
6. **Triển khai từng đợt sau khi được phép:** kiểm tra lại toàn bộ owner và nguồn trong transaction, áp dụng đúng tập phê duyệt, đối chiếu hậu triển khai, lưu audit trail và bằng chứng rollback.

## 4. Những điều chưa đủ điều kiện

- [ ] Chữ ký/phê duyệt owner về ba ánh xạ nguồn.
- [ ] Chứng cứ phiên bản nguồn tại đúng thời điểm import gốc.
- [ ] Phê duyệt theo từng trường và ngoại lệ.
- [ ] Backup rehearsal đã kiểm thử restore và diễn tập rollback.
- [ ] Mã apply mới, tách khỏi Batch 4, qua kiểm thử dương/âm, idempotency, concurrency, abort-on-drift.
- [ ] Phê duyệt triển khai trên database thử nghiệm.

**Tính đến V178:** 0 phê duyệt; 0 UPDATE; các PR #755 và #756 còn Draft. V179 tạo CSV/Markdown riêng tư để review, không ghi database. Nội dung CSV cần giữ trong khu vực hạn chế, không đưa lên GitHub hoặc nhật ký công khai.
