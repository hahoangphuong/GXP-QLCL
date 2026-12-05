# UI field parity matrix

This matrix compares the observed control/field with its web owner. The component and binding columns identify the Case/Site/Certificate view used by the current web code. A MATCH means a matching control purpose and source in the cited state. It does not certify identical edit or read behavior across all cases. An EXACT label may be visually shortened by the original form. For VBA textboxes where edit evidence is absent, whether an edit is available remains UNKNOWN. `EXTRA` includes misplaced data without a corresponding default control. `MISMAPPED` includes wrong source, ownership or grouping. See [source IDs, all 17 routes, and evidence gaps](LEGACY_UI_GROUND_TRUTH.md).

## MainForm — Tra cứu / lịch sử

Nguồn gốc R0/R1–R6, M 4199–4209, A. Web owner FacilityTable / HistoryTable.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| # | Bảng trên, 1 | danh sách đọc | context_code | MATCH | Giữ ngoại lệ web đã chốt |
| Tên cơ sở | Bảng trên, 2 | danh sách + lọc | facility_name | MATCH | Giữ |
| Phạm vi | Bảng trên, 3 | danh sách + lọc | certificate_scope_summary | MATCH | Giữ |
| Tỉnh/thành | Bảng trên, 4 | danh sách đọc | province_name | MATCH | Giữ ở master |
| Ktra gần nhất | Bảng trên, 5 | danh sách đọc | last_inspection_on | MATCH | Giữ ngoại lệ web; mốc tổng hợp cấp dòng |
| Trạng thái gần nhất | Bảng trên, 6 | danh sách đọc | current_state | EXTRA | Giữ theo quyết định bảo toàn master đã duyệt |
| Các đợt kiểm tra tại cơ sở | Trái, Loại / Tiêu chuẩn / Ngày | danh sách chọn | history event_type / standard / event_on | MATCH | Giữ ba cột và context hiện có |
| Thay đổi | Dưới lịch sử | checkbox | Không có đối ứng được xác minh | MISSING | Giữ ngoại lệ lịch sử đã chốt |
| Tất cả dây chuyền | Dưới lịch sử | checkbox | Không có đối ứng được xác minh | MISSING | Cần hợp đồng truy vấn cấp Site |
| Hồ sơ xử lý / Hồ sơ phụ trợ | Dưới lịch sử | nút | documents theo context | UNKNOWN | Kiểm tra mode workbook trước khi ánh xạ |

## MainForm — Thông tin chung

Nguồn gốc R0, A. Web owner FacilitySummary.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| Phạm vi chứng nhận | Trái, 1 | textbox nhiều dòng, đọc | certificate_scope_summary | MATCH | Giữ |
| Tiêu chuẩn dưới nhãn phạm vi | Trái, 1 | ô đọc | current_certificate_standard | MATCH | Giữ |
| Giới hạn | Trái, 2 | textbox nhiều dòng, đọc | placeholder; summary chưa có binding | MISSING | Giữ vị trí, chờ contract |
| Số chứng nhận | Trái, 3 | textbox đọc | current_certificate_number | MATCH | Giữ |
| Ngày cấp | Trái, 4 | textbox đọc | current_certificate_issue_date | MATCH | Giữ |
| Hết hạn | Trái, 5 | textbox đọc | current_certificate_expiry | MATCH | Giữ |
| Tình trạng chứng nhận | Trái, dưới phạm vi | ô màu theo tình trạng | current_certificate_status | MATCH | Giữ trạng thái; màu runtime cần thêm ca |
| Tình trạng cơ sở | Trái, dưới tình trạng chứng nhận | ô đọc | facility_current_status | MATCH | Giữ |
| Tên cơ sở | Phải, 1 | textbox đọc | facility_name | MATCH | Giữ |
| Địa chỉ cơ sở | Phải, 2 | textbox nhiều dòng | address | MATCH | Giữ |
| Tên công ty | Phải, 3 | textbox đọc | company_name | MATCH | Giữ |
| Trụ sở | Phải, 4 | textbox nhiều dòng | company_legal_address | MATCH | Giữ |
| Lãnh đạo | Phải, 5 | textbox | company_leader | MATCH | Giữ |
| PT chuyên môn | Phải, 6 | textbox và nút | professional_responsible_person | MATCH | Giữ dữ liệu; nút liên quan CCHN cần runtime |
| ĐBCL | Phải, 7 | textbox và nút | quality_assurance_person | MATCH | Giữ dữ liệu; nút liên quan CCHN cần runtime |
| Thông tin liên hệ | Phải, 8 | textbox nhiều dòng | contact_information | MATCH | Giữ |
| Chuyên viên | Phải, 9 | textbox | assigned_specialist | MATCH | Giữ |
| Nước ngoài | Phải, 10 | textbox | company_foreign_investment | MATCH | Giữ |
| — (Tỉnh/thành ở master) | Phải, dòng thêm của web | textbox đọc | province_name | EXTRA | Ẩn tại Thông tin chung |

## MainForm — Hồ sơ đăng ký

Nguồn gốc R1, M 854–855, 4212–4216. Web owner CaseApplicationWorkspace / CaseProcessingWorkspace assessment.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| Ngày nộp | Trái, 1 | textbox / nháy đúp | application.submitted_on | MATCH | Giữ |
| Mã hồ sơ | Trái, 2 | textbox / nháy đúp | application.dossier_code | MATCH | Giữ |
| Ngày thẩm định | Trái, 3 | textbox / nháy đúp | processing.assessed_on | MATCH | Giữ |
| Người thẩm định | Trái, 4 | textbox / nháy đúp | processing.assessor_name | MATCH | Giữ |
| Kết quả thẩm định | Giữa | textbox nhiều dòng | processing.assessment_result | MATCH | Giữ |
| B. bản thẩm định | Phải | nút mở tài liệu | ContextualDocumentSection: assessment | MISMAPPED | Giữ danh mục được phân quyền, cần chứng minh nút tương đương |
| — (Người nộp hồ sơ trên web) | Web application detail | textbox sửa | application.submitted_by_name | UNKNOWN | Cần ảnh trạng thái sửa và ánh xạ RecordForm |

## MainForm — Kiểm tra thực tế

Nguồn gốc R2, M 856/871/2610–2625/4217–4221; A. Web owner CaseInspectionWorkspace.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| Quyết định kiểm tra & ngày | Trái, 1 | textbox / nháy đúp | plan_decision_reference; plan_decision_date | MISMAPPED | Cùng nhóm; giữ 2 editor và owner hiện hành |
| Ngày kiểm tra | Trái, 2 | textbox / nháy đúp | inspection_period_segments; cột cũ chỉ dùng đối chiếu nguồn | MISMAPPED | Hiện từng đợt được xác minh; hồ sơ chỉ có cột cũ cần backend hòa giải |
| Ngày viết báo cáo | Trái, 3 | textbox / nháy đúp | minutes_recorded_on, cột 15 B. bản theo reconciliation | MATCH | Khôi phục nhãn gốc, tách giờ |
| Thanh tra viên | Phải, 1 | textbox nhiều dòng / sửa | team_display_text và InspectionTeam | MATCH | Giữ |
| Tiêu chuẩn áp dụng | Phải, 2 | textbox | case_summary.applicable_standard | MATCH | Giữ |
| Đánh giá kết quả | Phải, 3 | textbox / nháy đúp | outcome_result | MATCH | Giữ |
| QĐ kiểm tra | Cột tài liệu, 1 | nút | inspection workflow_step; document/version | MISMAPPED | Giữ danh mục hợp lệ |
| Kế hoạch k.tra | Cột tài liệu, 2 | nút | inspection workflow_step; document/version | MISMAPPED | Giữ danh mục hợp lệ |
| Biên bản đ. giá | Cột tài liệu, 3 | nút | inspection workflow_step; document/version | MISMAPPED | Giữ danh mục hợp lệ |
| Báo cáo đ. giá | Cột tài liệu, 4 | nút | inspection workflow_step; document/version | MISMAPPED | Giữ danh mục hợp lệ |
| — (QĐKT legacy) | Web phần bổ sung | textbox đọc | outcome_decision_reference_compatibility | EXTRA | Ẩn |
| — (Biên bản legacy) | Web phần bổ sung | textbox đọc | bbkt_reference | EXTRA | Ẩn |
| — (Thời điểm thực hiện) | Web phần bổ sung | textbox đọc | executed_on | EXTRA | Ẩn |
| — (Giờ biên bản) | Web phần bổ sung | time input sửa | minutes_recorded_time | EXTRA | Đóng mặc định; cần cho ràng buộc lưu/xóa ngày |
| — (Từ ngày kế hoạch) | Web kế hoạch | date input sửa | plan_start_on | EXTRA | Đóng mặc định |
| — (Đến ngày kế hoạch) | Web kế hoạch | date input sửa | plan_end_on | EXTRA | Đóng mặc định |
| — (Tên bảng kế hoạch) | Web kế hoạch | textbox sửa | planning_sheet_name | EXTRA | Đóng mặc định |
| — (Gợi ý tài liệu legacy) | Web kế hoạch | textbox đọc | decision_document_hint | EXTRA | Ẩn |

## MainForm — Báo cáo khắc phục / Xử lý tiếp / scope

Nguồn gốc R3/R4, M 4222–4237, A. Web owner CaseRemediationWorkspace / CaseProcessingWorkspace / EvaluationScopeWorkspace.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| Số CV đến | R3 Lần 1/2, 1 | textbox | cycles[].incoming_reference | MATCH | Giữ từng vòng |
| Ngày nộp | R3 Lần 1/2, 2 | textbox | cycles[].submitted_on | MATCH | Giữ nguồn, web ghi Ngày nhận |
| Ngày thẩm định | R3 Lần 1/2, 3 | textbox | cycles[].assessed_on | MATCH | Giữ từng vòng |
| Người thẩm định | R3 hàng dưới vòng 1/2 | textbox | cycles[].assessor_name | MATCH | Giữ |
| Ngày giám sát | R3 phải, 1 | textbox | Không xác minh được owner | MISSING | Không lấy ngày thẩm định thay thế |
| Báo cáo g. sát | R3 phải, 2 | textbox | Không xác minh được owner | MISSING | Chờ nguồn |
| Người giám sát | R3 phải, 3 | textbox | Không xác minh được owner | MISSING | Không lấy assessor thay thế |
| Đánh giá CAPA 1 / 2 | R3 cột tài liệu | nút | tài liệu chọn theo capa_cycle_id | MISMAPPED | Giữ danh mục theo vòng |
| Đánh giá cuối | R4 trái, 1 | textbox / nháy đúp | inspection.final_evaluation (editor Kiểm tra) | MISMAPPED | Khôi phục dòng đọc tại Xử lý tiếp; giữ editor |
| Hạn kiểm tra tuân thủ | R4 trái, 2 | textbox / nháy đúp | inspection.compliance_due_on | MISMAPPED | Khôi phục dòng đọc tại Xử lý tiếp; giữ editor |
| Số phiếu trình PCT & ngày | R4 trái, 3 | textbox / nháy đúp | approval_submissions PCT reference/submitted_on theo vòng | MISMAPPED | Khôi phục dòng đọc, giữ từng vòng có dữ liệu |
| Số phiếu trình CT & ngày | R4 trái, 4 | textbox / nháy đúp | approval_submissions CT reference/submitted_on theo vòng | MISMAPPED | Khôi phục dòng đọc, giữ độc lập với PCT |
| Đánh giá rủi ro / Phiếu trình PCT / Phiếu trình CT | R4 cột phải | nút tài liệu | document bindings theo hành động/đợt | MISMAPPED | Giữ dẫn xuất tài liệu đã xác minh |
| Ghi chú | Dưới khu vực công đoạn | textbox dùng chung | Chưa xác minh owner ghi chú cấp sự kiện | MISSING | Không dùng ghi chú đánh giá hay CAPA thay |
| Phạm vi đánh giá | Tab dưới, 1 | textbox nhiều dòng | evaluation_scope.summary_text | MATCH | Giữ scope và điều kiện sửa |
| Phạm vi chứng nhận GPs | Tab dưới, 2 | textbox nhiều dòng | liên kết scope chứng nhận | MATCH | Giữ độc lập nguồn đánh giá |

## MainForm — Cấp và xem Giấy chứng nhận GPs

Nguồn gốc R5/R8; workspace notes §3. Web owner CaseCertificateIssueWorkspace / GxpCertificateDetailFields.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| Mã số Chứng chỉ / Số GCN | R5 trái 1 / R8 phải 1 | textbox | certificate_number | MATCH | Giữ từng version |
| Ngày cấp | R5 trái 2 / R8 phải 2 | textbox | issue_date | MATCH | Giữ |
| Ngày hết hạn / Hết hạn | R5 trái 3 / R8 phải 3 | textbox | expiry_date | MATCH | Giữ |
| QĐ cấp CC / Chứng chỉ GPs | R5 phải | nút | workflow document/version | MISMAPPED | Giữ document workspace |
| Tiêu chuẩn | R8 hàng đầu phải | textbox vàng | applicable_standard | MATCH | Giữ |
| Tên cơ sở | R8 phải, dưới header | textbox | facility_name | MATCH | Giữ |
| Địa chỉ cơ sở | R8 dưới tên | textbox nhiều dòng | address | MATCH | Giữ |
| Tên công ty | R8 dưới địa chỉ | textbox | company_name | MATCH | Giữ |
| Trụ sở | R8 dưới công ty | textbox | company_legal_address | MATCH | Giữ |
| Phạm vi chứng nhận | R8 giữa | textbox nhiều dòng | scope_summary | MATCH | Giữ phạm vi phiên bản |
| Giới hạn | R8 dưới phạm vi | textbox nhiều dòng | limitation_text | MATCH | Giữ |
| Cơ quan cấp | R8 dưới trái | textbox | issuing_authority | MATCH | Giữ |
| Tình trạng | R8 dưới phải | ô màu | status | MATCH | Giữ |
| Nguồn gốc | R8 dưới tình trạng | textbox và nút | source_description / Case binding | MATCH | Giữ nguồn hợp lệ |

## MainForm — Cấp và xem Giấy chứng nhận ĐĐK

Nguồn gốc R6/R9; workspace notes §4. Web owner BusinessEligibilityWorkspace / BusinessEligibilityDetailFields / Case ĐĐK.

| Nhãn gốc hoặc ô được audit | Vị trí/nhóm | Control và hành vi đã thấy | DTO / binding tại owner trên | Trạng thái baseline | Xử lý |
| --- | --- | --- | --- | --- | --- |
| Số GCN | R9 phải, đầu 1 | textbox | certificate_number | MATCH | Giữ |
| Ngày cấp | R9 phải, đầu 2 | textbox | issued_on | MATCH | Giữ |
| QĐ cấp | R9 phải, đầu 3 | textbox | decision_reference | MATCH | Giữ |
| Cấp lần | R9 phải, đầu 4 | textbox vàng | issuance_sequence_text | MATCH | Giữ |
| Tên công ty | R9 phải, dưới header | textbox | company_name | MATCH | Giữ |
| Trụ sở | R9 dưới công ty | textbox | company_legal_address | MATCH | Giữ |
| Tên cơ sở | R9 dưới trụ sở | textbox | facility_name | MATCH | Giữ |
| Địa chỉ cơ sở | R9 dưới tên cơ sở | textbox | address | MATCH | Giữ |
| PT chuyên môn | R9 khối chuyên môn, 1 | textbox + nút | professional_responsible_person_name | MATCH | Giữ |
| Trình độ | R9 khối chuyên môn, 2 | textbox | professional_qualification_text | MATCH | Giữ |
| CCHN và ngày | R9 khối chuyên môn, 3/4 | textbox | professional_license_number / issued_on | MATCH | Giữ |
| ĐBCL | R9 dòng hai người phụ trách | textbox + nút | quality_assurance_person_name | MATCH | Giữ |
| Trình độ ĐBCL | R9 dòng hai kế tên | textbox | Owner thứ hai chưa xác minh | UNKNOWN | Tránh dùng trình độ người thứ nhất |
| CCHN ĐBCL và ngày | R9 dòng hai bên phải | textbox | Owner/license binding chưa xác minh | UNKNOWN | Không nhận mặc định từ PTCM |
| Hoạt động kinh doanh | R9 dưới nhóm chuyên môn | textbox | business_activity_text | MATCH | Giữ |
| GMP/GLP/GSP/GDP và tiêu chuẩn | R9 khu vực phạm vi | tab + textbox | source groups khi projection cung cấp | MISMAPPED | Chỉ hiện nhóm có bằng chứng |
| Tình trạng | R9 gần cuối phải | ô trạng thái | current_status_text | MATCH | Giữ |
| Thay thế | R9 cuối phải, trái | textbox | replaces_certificate_number | MATCH | Giữ |
| Bị thay thế bởi | R9 cuối phải, phải | textbox | replaced_by_certificate_number | MATCH | Giữ |
| HS đề nghị | R9 dưới danh sách trái | textbox | application_dossier_reference | MATCH | Giữ |
| Người xử lý | R9 dưới HS đề nghị | textbox | handled_by_name | MATCH | Giữ |
| Chứng nhận GPs làm căn cứ để cấp ĐĐK | R9 góc dưới trái | danh sách | basis certificates, exact relation | MATCH | Giữ |
| Giấy ĐĐK đã cấp căn cứ GCN GPs này | R6 trái trong stage | danh sách | Case-linked eligibility records | MATCH | Giữ phân biệt Facility |
| Cấp ĐĐK | R6 dưới danh sách | nút | Case read-only theo quyết định hiện hành | MISSING | Chờ hợp đồng ghi đã duyệt |

## Auxiliary forms and web routes

| View | Original control/group | Type / behavior | Web owner / binding | Status | Action |
| --- | --- | --- | --- | --- | --- |
| RecordForm / ExtRecordForm, D | Contextual document checklist within selected inspection | List, starts workflow-specific actions | ContextualDocumentSection, exact workflow step / document and version | MISMAPPED | Preserve existing access and commands. Obtain runtime per file mode before matching geometry. |
| SelectFile, D | File selection | List/choose; statically observed file selection | Existing document detail/version selection | UNKNOWN | Collect runtime and approval for picker equivalence. |
| FilterForm, D/A | Conditions outside master columns | Legacy filters | FacilityTable inline name/scope filters only as approved | MISSING | Intentional operator exception. |
| CtyMoiForm / ChonCtyCsofrm, D | Company/Site selectors and editors | Form mode/geometry incomplete | CompanySiteCreationDialog and profile correction flows | UNKNOWN | Verify runtime before field removal or placement changes. |
| DCForm, D | Dây chuyền mới | Form mode/geometry incomplete | PhysicalLineCreationDialog | UNKNOWN | Preserve existing selected Site/GxP write authority. |
| TTVForm / AddTTVForm, D | Inspector choice and profile create | Form mode/geometry incomplete | InspectionTeamSection | UNKNOWN | Verify authorized desktop modes and actual labels. |
| Certificate selection and CCHN forms, D | SelectCC/SelectDDK/ChonPTCM and issuance helpers | Static triggers, incomplete runtime | GxP/ĐĐK workspaces and linked identities | UNKNOWN | No replacement based on the name of a VBA procedure. |
| Public, admin, aliases and other web-only routes | No exact legacy field counterpart | See route inventory | See [ground truth](LEGACY_UI_GROUND_TRUTH.md#route-inventory) | UNKNOWN as legacy parity | Keep existing approved web behavior. Review operator presentation by each route's own requirements. |

See [extra-field decisions](UI_EXTRA_FIELDS_AUDIT.md) and [date lineage and missing fields](UI_MISSING_FIELDS_AUDIT.md).
