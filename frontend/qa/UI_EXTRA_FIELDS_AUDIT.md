# Fields and controls beyond original workflow views

Evidence definitions and the complete route inventory are in [ground truth](LEGACY_UI_GROUND_TRUTH.md). An `EXTRA` in a specific view can still be valid business information at a different workflow step. `UNKNOWN` means the evidence is insufficient.

| Area | Existing web field/control | Why it appears | Finding and treatment |
| --- | --- | --- | --- |
| Kiểm tra thực tế | QĐKT legacy (chỉ đọc) | Compatibility mirror of outcome decision reference | EXTRA in R2. Remove from the form. Keep structured plan reference/date. |
| Kiểm tra thực tế | Biên bản legacy (chỉ đọc) | Holds imported workbook evidence | EXTRA duplicate. Remove. Keep report date from the existing date projection and document access from its own section. |
| Kiểm tra thực tế | Thời điểm thực hiện | Timestamp from an execution event | EXTRA in R2. Remove from the form. Keep event data and the existing event timeline. |
| Kiểm tra thực tế | Gợi ý tài liệu legacy (chỉ đọc) | Import hint on `InspectionPlan` | EXTRA. Remove as a field. Keep canonical document actions and existing storage owner. |
| Kiểm tra thực tế | Từ ngày, Đến ngày | Editable plan range | EXTRA in the default R2 form. Existing plan editor stays behind its collapsed plan heading. Dates remain planning dates. |
| Kiểm tra thực tế | Tên bảng kế hoạch | Editable plan field used by planning workflow | EXTRA in R2. Same collapsed plan group. Exact Excel planning-edit geometry remains UNKNOWN. |
| Kiểm tra thực tế | Giờ biên bản/report | Separate write field, date/time dependency | EXTRA in R2. Existing time editor stays in the collapsed minutes group to preserve the date dependency and corrections. Label `Giờ biên bản`. |
| Kiểm tra thực tế | Hạn tuân thủ/tái kiểm tra | Outcome-owned supported write | MISMAPPED placement. R4 shows it under Xử lý tiếp. Keep the existing editor collapsed until its placement can move without breaking ownership/focus/recovery. |
| Kiểm tra thực tế | Numbered period editing | Repeatable period aggregate | A approved semantics, R2 shows one read field. Keep the existing editor. Show a single primary summary and reveal dates per period only when editing. |
| Thông tin chung | Tỉnh/thành | Duplicates Master province column | EXTRA in R0 detail. Remove from detail only. |
| Hồ sơ đăng ký | Người nộp hồ sơ | Case application submission flow | UNKNOWN. R1 does not show it in this captured form state. Keep existing edit pending confirmation of equivalent edit flow, including VBA `RecordForm`. |
| Hồ sơ đăng ký | Case metadata in optional context header | Current web context on some routes | UNKNOWN as original field placement. No new default fields. |
| Case workflow | Bước xử lý tiếp theo, PCT/CT and certificate handoff | Existing web readiness, identity-aware navigation | Web controls. Move below the stage form. Preserve alerts, focus routing and authorization. |
| Phạm vi đánh giá | Raw copy about legacy text and canonical aggregate | Implementation explanation | EXTRA in R1–R6. Replace with an operator-facing read-only notice where the existing contract indicates it. |
| Xử lý tiếp | Timestamped event table, filters and raw event disclosure | Existing audit/history projection | Web extension. Keep available below the four evidenced R4 fields. Remove implementation terms from the count. |
| Facility GPs/ĐĐK | Version tables, identity/source evidence, lifecycle events | Version integrity and provenance workspaces | Web extension. Assess individually against existing approvals, e.g. versions for choosing signed/current records. R8/R9 alone do not prove these details belong in the default view. |
| Reports, work queues, registries and admin | Technical codes, auth metadata, URLs/identifiers, exports | Web-only navigation and audit requirements | See route inventory. Review operator labels and exact access scope separately. Keep technical metadata in the administrative route and authorized recovery flows where needed. |

This patch does not migrate fields, change validation, add permissions, or infer document identities. The plan/minutes disclosures reuse the existing editors; neither becomes a technical catch-all.
