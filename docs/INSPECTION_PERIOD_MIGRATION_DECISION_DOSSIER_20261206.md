# InspectionPeriodSegment — hồ sơ xem xét trước khi quyết định migration

**Trạng thái:** read-only decision preparation. **Không phê duyệt ghi dữ liệu.**

Nguồn đã đối chiếu trong phiên QA ngày 06/12/2026: snapshot
`234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`,
đối chiếu `gxp_legacy_rehearsal` qua IAP READ ONLY và ba SHA-256 trong
`docs/inspection-period-rehearsal-baseline-20261206.json`.
Bản chạy đã xác nhận: 127 focused PASS, 2 real PostgreSQL PASS,
526 ứng viên/532 segment trên schema tạm, idempotency 526/526,
rollback thành công kể cả khi gây lỗi giữa cohort.

## 1. Phân loại cố định

| Status của planner | Số hồ sơ | Quyết định ở bước lập hồ sơ |
|---|---:|---|
| `CANDIDATE_SINGLE_SOURCE_VERIFIED` | 520 | PENDING_HUMAN_APPROVAL |
| `CANDIDATE_MULTI_SOURCE_VERIFIED` | 6 | PENDING_HUMAN_APPROVAL |
| `CONFLICT_SCALAR_DATE` | 892 | DO_NOT_MIGRATE |
| `BLOCKED_SOURCE_UNRESOLVED` | 109 | DO_NOT_MIGRATE |
| `BLOCKED_MULTI_WITH_SCALAR` | 6 | DO_NOT_MIGRATE |
| **Tổng** | **1.533** | **526 chờ duyệt, 1.007 bị chặn** |

Các tình huống `CONFLICT_SCALAR_DATE` không được tự động diễn giải
sai/đúng từ nguồn, không được thay ngày scalar theo mong muốn và không
được chuyển trạng thái nhờ taxonomy/morphology.

## 2. Hồ sơ riêng tư chỉ lưu tại WSL

`tools/build_inspection_period_decision_dossier.py` tạo hai file mới
(mặc định không ghi đè). Cả hai file phải ở cùng thư mục riêng có quyền
0700, bản thân file quyền 0600:

- `private-manifest.json`: **1.533 bản ghi** phân chia chính xác;
  với mỗi bản ghi ghi legacy ID, owner Case/Outcome, status, ngày nguồn,
  scalar quan sát, các visit theo ordinal và quyết định
  `PENDING_HUMAN_APPROVAL` hoặc `DO_NOT_MIGRATE`.
- `aggregate-receipt.json`: số lượng theo status, ba SHA-256 chủ chốt,
  hash canonical của cohort ứng viên và hash canonical của toàn
  `private-manifest`; không chứa danh sách ngày hay UUID.

Công cụ phải đọc file snapshot nguyên vẹn và IAP READ ONLY trước khi
ghi hai file; mọi digest và counts phải trùng baseline đã khóa.
Các file không được `git add`, tải lên PR, gửi chat hay email.
Sự tồn tại của manifest **không có hiệu lực cấp quyền migration**.

### Một lần chạy read-only ở WSL

Từ detached exact-HEAD clone và Python QA virtualenv:

```bash
umask 077
OUT="$(mktemp -d "$HOME/gxp-inspection-review.XXXXXXXX")"
chmod 700 "$OUT"
python -B -m tools.build_inspection_period_decision_dossier \
  --snapshot /mnt/d/GXP-QLCL/.local-audit/inspection_case_lifecycle_legacy_snapshot.json \
  --baseline docs/inspection-period-rehearsal-baseline-20261206.json \
  --private-output "$OUT/private-manifest.json" \
  --receipt-output "$OUT/aggregate-receipt.json"
```

Hàm sinh manifest không có SQL INSERT/UPDATE, không có kết nối SQLAlchemy
đến rehearsal, không có tùy chọn `--apply`.

## 3. Điều kiện phải quyết định riêng trước mọi migration tương lai

1. Xác minh lại snapshot và workbook, ba hash candidate/owner/all-plan
   tại thời điểm dự định thực hiện. Nếu khác một byte hoặc tổng hợp
   khác baseline, **BLOCK**.
2. Người có thẩm quyền phê duyệt rõ cohort theo ID, mục tiêu nghiệp vụ,
   bằng chứng và lịch thao tác. `PENDING_HUMAN_APPROVAL` **không phải**
   phê duyệt ngầm.
3. Những case có conflict/missing source, multi với scalar, sai Case/
   Outcome lineage, segment trùng hoặc thiếu, drift state hoặc scalar
   đều phải giữ nguyên. Một ca bị chặn không được tự động cứu bằng
   suy đoán từ scalar, biên bản hoặc ngày quyết định.
4. Phải xác nhận bản sao lưu/khả năng khôi phục, phân quyền, cửa sổ
   giao dịch, kiểm soát writer đồng thời, quy trình quan sát post-write,
   rollback theo toàn giao dịch và đối chiếu số lượng.
5. Nếu DB owner thay đổi sau khi manifest tạo: khóa owner, tái lập
   plan nguồn dưới khóa và **dừng toàn bộ** nếu khác. Không sử dụng
   manifest cũ như dữ liệu ghi đáng tin cậy.
6. Chỉ sau khi có quyết định cụ thể và kế hoạch vận hành riêng
   mới xem xét xây dựng runner apply. Hiện repository **chưa cung cấp
   đường chạy migration được phép thực hiện**.

## 4. Post-write và rollback gate (chỉ là thiết kế)

Nếu một migration được phê duyệt ở giai đoạn sau: phải đối chiếu đúng
532 segment nguồn theo `(Outcome, ordinal, start, end)`, 526 Case;
xác minh scalar một đợt khớp ngày nguồn, nhiều đợt không lấy envelope,
trạng thái KNOWN; không sửa 1.007 hồ sơ bị chặn; không phát sinh
duplicate và rollback nếu bất kỳ bất biến nào sai.

Các điều kiện này **chưa được kiểm chứng trên rehearsal có ghi**,
chỉ được chứng minh trên schema WSL tạm được tạo từ owner evidence
read-only. Không merge PR #754/#752 chỉ vì receipt PASS.
