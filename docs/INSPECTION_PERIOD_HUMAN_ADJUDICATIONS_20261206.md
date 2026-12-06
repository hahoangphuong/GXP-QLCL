# Batch XXIX — ghi nhận và kiểm tra kết luận nghiệp vụ (offline)

**Trạng thái:** Chỉ xây dựng sổ ghi nhận, không phê duyệt và không sửa dữ liệu.

## Baseline đã xác minh

- Commit nguồn đã chạy trên WSL: `96be2353757e418275074a7fe724ac530dfadbe6`.
- **259/259 regression PASS**; đã tạo đúng **892** phiếu riêng tư.
- `END_AS_START = 772`, `OTHER_START = 120`.
- Biểu thức lịch sử khớp `892/892` scalar, nhưng đây không phải bằng chứng ngày kiểm tra nghiệp vụ.
- Digest phiếu riêng tư:
  `16fb59ebf77951032e532ca44adc45559c4b90872192e1d7817427005ab860c0`.
- Chưa có trường hợp nào được rà soát: `reviewed_count = 0`.
- Không ghi rehearsal/production và không cấp quyền migration.

## Phạm vi triển khai

`tools/verify_inspection_period_human_adjudications.py` tạo một sổ
quyết định riêng tư **rỗng** (`--initialize-empty`), không ghi đè
file cũ. File có quyền 0600 trong thư mục WSL 0700. Công cụ
xác minh các kết luận được nhập sau đó bằng `--human-decisions`,
chỉ trả số lượng và SHA-256; không xuất ID/UUID, reviewer,
nội dung chứng cứ hoặc ngày kiểm tra ra stdout.

Nguồn phiếu chính xác được khóa theo ba digest đã được WSL
xác minh: private packets SHA-256, source manifest SHA-256,
source snapshot SHA-256. Tự sửa nguồn rồi tính lại checksum
không vượt qua được CLI gate.

Mỗi entry là một **kết luận của người rà soát**, tách khỏi
`InspectionOutcome`. Có 4 mã kết luận:

| Mã | Ý nghĩa |
|---|---|
| `SOURCE_PERIOD_SUPPORTED` | Chứng cứ nghiệp vụ được người rà soát ghi nhận là hỗ trợ khoảng ngày theo nguồn |
| `CANONICAL_SCALAR_SUPPORTED` | Chứng cứ nghiệp vụ được ghi nhận là hỗ trợ ngày bắt đầu scalar hiện tại |
| `CONTRADICTORY_EVIDENCE` | Tài liệu mâu thuẫn, chưa thể chốt ngày |
| `INSUFFICIENT_EVIDENCE` | Chưa đủ tài liệu xác nhận |

Kết luận cần `legacy_inspection_id`, đúng `case_id` và
`outcome_id`, `reviewer_reference`, `reviewed_on`,
`rationale`, và danh sách `evidence`. Chứng cứ mỗi mục
chứa `type`, `reference`, `location`, `observed_on`.
Đối với hai loại kết luận hỗ trợ ngày, phải có khoảng
`confirmed_started_on`/`confirmed_ended_on` hợp lệ,
ít nhất hai **loại** chứng cứ, gồm ít nhất một chứng cứ
`INSPECTION_MINUTES` hoặc `VISIT_RECORD`.
Các trường hợp mâu thuẫn/thiếu bằng chứng không được tự điền
ngày xác nhận.

Đây là **kiểm tra cấu trúc và tương thích chứng cứ do người
rà soát khai báo**, không xác thực tính chân thực của tài liệu
hay thẩm quyền người rà soát. Các dấu hiệu
`external_business_approval_confirmed=false`,
`source_owner_requalification_required=true`,
`migration_authorized=false` luôn được bảo toàn.

## Sử dụng trên WSL

Từ detached exact-HEAD checkout của branch QA, sau khi
focused regression PASS:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.verify_inspection_period_human_adjudications \
  --private-packets "$OUT/scalar-decision-packets.json" \
  --packet-summary "$OUT/scalar-decision-summary.json" \
  --human-decisions "$OUT/human-adjudications.json" \
  --initialize-empty
```

Lệnh trên chỉ tạo file `human-adjudications.json` rỗng,
không tự nhập kết luận cho bất cứ hồ sơ nào.
Sau khi người có thẩm quyền tự ghi nhận kết luận tại file
riêng tư, có thể bỏ `--initialize-empty` để xác minh lại.

Không upload phiếu và sổ riêng tư vào GitHub, chat hay
dịch vụ đồng bộ. Chỉ báo cáo aggregate là được phép chia sẻ.

## Gate và giới hạn

- Không có kết nối database, network, VM, IAP hoặc SQL.
- Không thay đổi hay cập nhật hồ sơ `Case`, `Outcome`,
  `InspectionPeriodSegment`, manifest hoặc phiếu gốc.
- Không có `--apply`, không migration, không tự chuyển
  `DO_NOT_MIGRATE` thành ứng viên.
- Một kết luận `SOURCE_PERIOD_SUPPORTED` hay
  `CANONICAL_SCALAR_SUPPORTED` **không phải phê duyệt sửa**.
  Cần quyết định nghiệp vụ độc lập, requalification tại owner
  và các gate migration khác nếu dự kiến thay đổi hệ thống.
- **Batch XXIX chưa chạy WSL QA**. Baseline PASS mới nhất
  vẫn là 259 test ở Batch XXVIII.
- PR #754 và #752 tiếp tục Draft; 1.007 hồ sơ vẫn bị chặn
  và 526 ứng viên vẫn chờ phê duyệt.


## Batch XXIX — WSL QA và sửa regression quyền thư mục (06/12/2026)

Lần chạy exact-HEAD `e0e9112cc4d6978c0608ed4fa56333d60d25429c`
trên WSL trả về **288 PASS, 1 FAIL**. Test lỗi là
`test_private_permissions_enforced`: giả định thư mục do pytest
tạo mặc định không có quyền 0700. Trên WSL thực tế,
`tmp_path` đã là private 0700 nên thử nghiệm
`_private(file)` **không bị chặn**, đúng hành vi bảo mật
của validator; lỗi chỉ nằm trong dữ liệu dựng của test.

Bản sửa chủ động đặt `tmp_path.chmod(0o755)` để kiểm tra
trường hợp thư mục không riêng tư, sau đó đặt lại 0700
để kiểm tra đường hợp lệ. Thêm kiểm thử từ chối file 0640,
symlink và file không tồn tại. Không đổi code production,
không mở quyền dữ liệu hoặc thay đổi chuẩn bắt buộc
0700/0600. Vì script QA dừng tại lỗi đầu tiên,
**chưa tạo file `human-adjudications.json`**.

Bản sửa cần được xác minh ở lượt focused QA tổng hợp
trước khi khởi tạo file riêng tư. Không sửa database,
không có reviewer conclusion tự động và không
phê duyệt migration.


## Batch XXIX — verified WSL qualification and initialized private register

Operator WSL exact-head run at
`d0ee210c70b04802ba0f84e9ce33001980f59663`
completed **292/292 focused offline tests PASS**, no failed
regressions. QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/d0ee210c70b0-focused-D7rFeHDy/receipt.json`.

The same run created the new private
`/home/phuong/gxp-inspection-review.Q9haysrw/human-adjudications.json`
using `--initialize-empty`, and independently returned:

- `conflict_count=892`, `submitted_review_count=0`,
  `unreviewed_count=892`, `conclusion_counts={}`.
- `source_private_packets_sha256=16fb59ebf77951032e532ca44adc45559c4b90872192e1d7817427005ab860c0`.
- `adjudication_entries_sha256=86ad0de620b024ebf3faf4371b8a0b8ac8738ee423111d76b7d4787ecf8aa6cc`.
- `external_business_approval_confirmed=false`,
  `source_owner_requalification_required=true`,
  `owner_reconciliation_required=true`,
  `migration_authorized=false`, `database_mutated=false`.

The register contains **zero** business conclusions. An empty
register is not progress on verifying individual visit dates
and does not justify promoting any blocked case. The
relevant next work is primary-document review by an authorized
reviewer, with evidence references and dates recorded in the
separate private register; every resulting entry must be
revalidated against the original pinned 892-case packets.
Do not run `--initialize-empty` again against the existing
register: preserve any later manual entries.

This documentation-only update does not require new WSL QA.
No database write, deployment, branch merge, or migration
was carried out. The 1,007 blocked cases and 526 pending
candidates remain unchanged; PR #754/#752 remain Draft.


## Batch XXX — operational review batches (source-only, WSL unverified)

The 892-case private register was initialized and validated with
**292/292 PASS** at `d0ee210c70b04802ba0f84e9ce33001980f59663`,
but still contains **zero** human conclusions. To avoid treating
technical morphology as business approval, the operator now has
a separate bounded batch-workflow tool
`tools/manage_inspection_period_review_batch.py` with
`prepare` (up to 60 unreviewed cases, by group) and
`commit` (only manually completed, independently validated
conclusions, into a **new** immutable register).

The original empty register is retained. Neither operation
can automatically classify a date or modify the live
`InspectionOutcome` owner. See
`docs/INSPECTION_PERIOD_BATCH_REVIEW_WORKFLOW_20261206.md`
for workflow and privacy conditions. New QA is pending.
