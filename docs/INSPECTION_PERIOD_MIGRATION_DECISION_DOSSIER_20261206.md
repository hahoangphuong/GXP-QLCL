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


## 5. Kết quả lập hồ sơ trên WSL — đã xác minh

Lượt kiểm thử ở commit
`e55b2c604e04e87bf9db03be8c2cf97a7fc0d45d`:

- **139/139 offline regression PASS**.
- IAP READ ONLY baseline **MATCHED**, snapshot SHA-256
  `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`.
- Tổng **1.533** hồ sơ, **526** chờ phê duyệt, **1.007** bị chặn,
  dự kiến **532** segment.
- Candidate cohort digest:
  `0dd0eef17b2359fc843778c96a85b8673b17f73dca7625b040eaf70ef81541f6`.
- Private manifest canonical SHA-256:
  `0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
- File chi tiết được tạo tại
  `/home/phuong/gxp-inspection-review.Q9haysrw/private-manifest.json`;
  receipt được tạo cùng thư mục.
- QA receipt offline nằm tại
  `/home/phuong/gxp-qa-receipts/inspection-period/e55b2c604e04-focused-ZR7getV8/receipt.json`.
- `approval_state=NOT_APPROVED`,
  `write_authorized=false`,
  `migration_performed=false`.

## 6. Công cụ kiểm chứng độc lập manifest (chưa chạy WSL)

`tools/verify_inspection_period_decision_dossier.py` chỉ đọc ba file:
private manifest, aggregate receipt và baseline đã khóa. Nó kiểm tra
quyền thư mục 0700, file 0600, hash canonical của manifest/cohort,
sự duy nhất của owner, ID, ordinal liên tiếp, khoảng ngày hợp lệ,
đúng 526/1.007 hồ sơ và 532 segment, trạng thái
`NOT_APPROVED`, cùng các dấu vân tay và số liệu baseline.

Lệnh ví dụ trên WSL:

```bash
python -B -m tools.verify_inspection_period_decision_dossier \
  --private-manifest "$HOME/gxp-inspection-review.Q9haysrw/private-manifest.json" \
  --receipt "$HOME/gxp-inspection-review.Q9haysrw/aggregate-receipt.json" \
  --baseline docs/inspection-period-rehearsal-baseline-20261206.json
```

Không kết nối IAP, PostgreSQL hay rehearsal. Công cụ không thể cấp
phép migration. Kết quả xác minh độc lập này chỉ được coi là PASS khi
có log WSL trên commit cụ thể.


## 7. Kiểm chứng độc lập manifest — kết quả WSL đã xác nhận

Lượt chạy nguồn chính xác
`1c86f32ff4cb071c6999b653921c1790b6899540`
xác nhận **148/148 focused offline PASS**.

Bộ `verify_inspection_period_decision_dossier.py` đọc lại file manifest
và receipt riêng tư đã tạo trước đó, không kết nối IAP hoặc PostgreSQL,
và trả về:

```json
{
  "baseline_check": "MATCHED",
  "blocked_count": 1007,
  "candidate_count": 526,
  "expected_candidate_segments": 532,
  "migration_performed": false,
  "private_dossier_integrity": "VERIFIED",
  "schema_version": "gxp-inspection-period-dossier-local-verification/v1",
  "source_rows": 1533,
  "write_authorized": false
}
```

QA receipt ở WSL:
`/home/phuong/gxp-qa-receipts/inspection-period/1c86f32ff4cb-focused-0FMqODee/receipt.json`.

Kết quả này độc lập với lượt kiểm thử PostgreSQL trước đó:
`f0347ef498e7554808f34f47252bb6249f259862` đã xác nhận
127 PASS offline, 2 PASS PostgreSQL và shadow replay toàn bộ
526 hồ sơ / 532 segment, 526 idempotent và midway failure rollback.

**Phạm vi:** manifest được bảo toàn, nguồn và owner khớp baseline;
không kiểm chứng một giao dịch migration có ghi trên rehearsal.
Approval vẫn NOT_APPROVED, cả PR #754 và #752 vẫn phải xử lý theo
quyết định riêng. Không có lệnh apply nào được cấp quyền.


## 8. Batch XIX — hướng xử lý có ưu tiên cho 1.007 hồ sơ bị chặn

Sau khi xác minh **148/148** offline regression và manifest
`private_dossier_integrity=VERIFIED` trên WSL, đã bổ sung công cụ
offline `tools/build_inspection_period_blocked_review_queue.py`
và regression `tests/test_inspection_period_blocked_review_queue.py`.

Công cụ tái sử dụng manifest đã được xác minh; không cần đọc IAP
hoặc PostgreSQL. Nó chỉ tạo queue **1.007 bản ghi không đủ điều kiện**,
được phân nhóm: 6 multi/scalar, 892 scalar/source conflict, 109
source date unresolved. Toàn bộ record có
`migration_decision=DO_NOT_MIGRATE`, `review_state=UNREVIEWED`,
`auto_resolved=false`. Output private quyền 0600, thư mục 0700.
Tệp summary chỉ hiển thị tổng hợp và SHA-256 queue, không hiển thị
Case ID hay ngày nguồn.

Xem `docs/INSPECTION_PERIOD_BLOCKED_REVIEW_GUIDE_20261206.md`
để biết cách xử lý có chứng cứ, tiêu chí quyết định, và cách
re-qualification trên owner khi cần sửa thông tin lịch sử.

**Chưa kiểm thử WSL batch XIX.** Không thay đổi approved cohort,
không tạo lệnh apply và không cho phép ghi rehearsal/production.


## 9. Batch XX — forensic segmentation của 772 end-as-start (đang chờ WSL)

Đã đối chiếu source importer hiện tại tại
`backend/app/domain/phase2_import.py`: nó ánh xạ
`InspectionOutcome.inspected_on` từ source visit **start** và
`inspected_to_on` từ **end**, không tự suy diễn multi-visit.
Do đó morphology 772 `scalar start=source end` phải được
điều tra lịch sử import/update riêng; **không xác nhận root cause**.

Đã tạo công cụ offline
`tools/analyze_inspection_period_end_as_start.py`
và regression riêng. Nó khóa manifest và queue digest, phân tích
năm nguồn, thời lượng nguồn, chênh lệch scalar của nhóm 120,
kiểm tra lại điều kiện ngày cho từng hồ sơ rồi chỉ xuất summary
tổng hợp vào file 0600. Không có IAP, PostgreSQL, SQL ghi hoặc
promote status. Xem
`docs/INSPECTION_PERIOD_END_AS_START_FORENSICS_20261206.md`
để phân biệt chứng cứ source với giả thuyết nguyên nhân.

Công cụ và regression mới **chưa qua lượt WSL**. Kết quả kỹ thuật
đã xác nhận gần nhất vẫn là 158 PASS offline, queue 1.007 hồ sơ
và 772/120 morphology ở commit
`536c78de7e2dc042864d6844aef97e7c03b4f6d2`.


## Batch XXIII — verified cohort rates and historical source importer investigation

WSL exact-head qualification on
`3aad863a4eefeb2712ae51cce6156b248c5768f9`
returned 181/181 focused tests PASS and completed the offline
`year-cohort-rates.json` report. All 1,533 source rows partition
as 935 one-visit nonzero-duration, 477 zero-day, 12 multi-visit,
109 without known visit. Within the comparable 935 records:
772/935 (82.57%) are end-as-start. This correlates with source
start years and elapsed visit duration, **not** historic import time.

Direct historical code inspection found that early import revisions
`80e9fb643b5a88953c9eb1fb390de32922078c24` (21/08/2026)
and `198717de44119ac6d2dcce6911d54a99e7e53b27` (24/08/2026)
set `inspected_on=parse_date(bbkt_reference) or parse_date(inspected_at)`.
Later `519741de4690fa6ba5860d4f0e51eaeb469e58de` (15/10/2026)
uses single-visit source start/end. Historical deployment
or actual source snapshot is not yet proven.

Added offline audit
`tools/audit_inspection_period_historic_import_expression.py`
and tests to evaluate the former bbkt-first expression against
each pinned snapshot record and owner observation, without
attributing causation. See
`docs/INSPECTION_PERIOD_HISTORIC_IMPORT_EXPRESSION_20261206.md`.
**New audit is pending WSL testing.** Never infer approval from
the expression match; 1,007 rows remain DO_NOT_MIGRATE.


## Batch XXIV — historical execution provenance, pending WSL qualification

Confirmed offline at exact commit
`281a89ee5fb414802c2e22fb2ea86a92fc8614c8`:
**189/189** PASS and **892/892 conflicting scalar dates**
compatible with the old importer expression. All 772
end-as-start cases have `bbkt_reference` parsed exactly as
the source visit end. This is **expression compatibility**, not
proof of actual importer version/execution, source-at-write
snapshot, post-import mutation or business-authoritative
inspection dates.

A direct comparison of GitHub revisions dated 21/08/2026,
24/08/2026 and 15/10/2026 confirmed the early
`parse_date(bbkt_reference) or parse_date(inspected_at)`
versus the newer one-visit start/end importer contract.
No migration authorization follows.

Added a deliberately restricted read-only IAP audit tool
`tools/audit_inspection_period_import_provenance_iap.py`
and standalone offline security/partition regression, described
in `docs/INSPECTION_PERIOD_IMPORT_PROVENANCE_READONLY_20261206.md`.
It retrieves only aggregate UTC-day timestamps of creation
and modification of owners and grouped audit action counts,
gated against 1,496/1,496/1,496/0 owner population baseline.
Whether an actual import execution can be independently
attributed is still UNKNOWN. New code not yet WSL-tested;
PRs #754/#752 remain Draft and 1,007 blocked cases unchanged.


## Batch XXVI — historical audit event source and complete receipt inventory

Historical `backend/app/domain/phase2_import.py` at **both**
09/09/2026 source SHAs `61410361e44d` and
`4160bbfcacb2` generates `phase2_import_completed`
with constant `payload_redacted =
"Read-only import from legacy workbook snapshot"`.
The audit event writer records neither import Git SHA nor
source snapshot hash. The observed event supports execution
occurrence, but not exact revision attribution; raw-payload
collection would not fix the missing fields.

Last WSL result at `a1ca91f5850429c74e6616ca590bb74d5c85068b`:
**222 PASS**, 17 found report files, only 9
rehearsal-target/mode reports returned (dated 26/08–02/09).
Thus **8 unclassified reports must not be silently ignored**.
Batch XXVI extends the same read-only artifact-root inspection
to return aggregate start-day, mode and target-class histograms
for all readable reports, without exposing other reports'
identifiers, SHA, database strings or paths. The collector
rejects any unexpected remote keys and invalid count partitions.
New source changes remain pending WSL regression.

No inference of actual import SHA is permitted from the source
code audit, existence of a report, an audit event or a timestamp
alone. No automatic migration, owner correction or approval.


## Batch XXIX — độc lập ghi nhận quyết định nghiệp vụ (chưa qua WSL)

Sau Batch XXVIII có **259 PASS** và 892 phiếu riêng tư
(digest `16fb59ebf77951032e532ca44adc45559c4b90872192e1d7817427005ab860c0`),
đã bổ sung công cụ `verify_inspection_period_human_adjudications.py`.
Nó có thể khởi tạo sổ quyết định **rỗng** ngoài repo trong
thư mục WSL 0700/file 0600 và xác minh những entry thủ công
được bổ sung sau đó. CLI khóa toàn bộ tập 892 phiếu bằng
digest WSL được xác minh, soát ID Case/Outcome, ngày,
mã kết luận, metadata người rà soát, ít nhất hai loại
tài liệu khi kết luận hỗ trợ một khoảng ngày và vị trí
tham chiếu chứng cứ.

Kiểm tra này chỉ xác minh **cấu trúc và khai báo**;
không chứng minh tài liệu là thật hoặc người rà soát
có thẩm quyền. Nó luôn báo chưa xác nhận phê duyệt
ngoài hệ thống, yêu cầu requalification owner,
`migration_authorized=false` và `database_mutated=false`.
Không có lệnh apply hoặc kết nối DB.

Xem `docs/INSPECTION_PERIOD_HUMAN_ADJUDICATIONS_20261206.md`.
Không thay đổi trạng thái của 1.007 hồ sơ bị chặn hoặc
526 ứng viên. Batch XXIX cần kiểm thử trên WSL
trước khi sử dụng.


## Batch XXXII — candidate business review readiness, separately from blocked conflicts

Batch XXXI was verified on the operator WSL with **334/334 offline
tests PASS**, and 15 private worksheets for all 892 scalar conflicts.
There are still **0** human adjudications for those blocked cases.

The 526 source/owner-verified candidate Cases (520 single visit,
6 two-visit cases; **532 source segments**) form a **separate**
decision track. New offline
`tools/build_inspection_period_candidate_review.py`
consumes only the independently verified original private manifest,
aggregate receipt and frozen rehearsal baseline. Its two non-overwriting,
0600 private outputs contain individual source visit evidence
and aggregate counts/digests for the 526 candidates.

No candidate is approved by this tool. It explicitly sets
`approved_count=0`, `business_approval_verified=false`,
`migration_authorized=false`; all candidates remain
`PENDING_HUMAN_APPROVAL`. It prevents any source-state,
visit-geometry or owner-identity inconsistency from being
used to infer a ready-to-write plan; the 1,007 previously
blocked rows are not included.

See `docs/INSPECTION_PERIOD_CANDIDATE_REVIEW_20261206.md`.
**Batch XXXII is not yet qualified on WSL.** Its correct
release criterion is a complete 526/532 and fixed digest
projection, plus combined focused regressions. This does
not replace a formal approval by an authorized reviewer,
or permit merge, deployment, backfill or database writes.
