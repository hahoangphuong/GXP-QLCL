# Missing and mismapped original fields

## P0 — Ngày kiểm tra

1. **Workbook and VBA.** `db_ktra` named-range row selected in `UpdateKtraItem` (MainForm 2147–2165). Relative column 13 (`ColDB_NgayKtra`, line 22), mapped to `DataKTCl(5)` (line 871) and `edKTNgay` (line 856). `Load_row2KTCtrls` copies the value and formats dates `dd-mm-yyyy` (2610–2625). RecordForm line 1014 reads the same column. R2 shows one field titled `Ngày kiểm tra`. Column 14 is the decision, column 15 the separate `B. bản`/report evidence.
2. **Import and persistence.** `backend/app/domain/phase2_import.py:1778,1884–1907` parses `inspected_at` from workbook `Ngày K.tra`, stores actual period rows, and persists `InspectionOutcome.inspected_on/inspected_to_on` for one period. [Backend regression](../../tests/test_backfill_inspection_outcome_periods.py) includes an earlier database shape of scalar start with no end. The [business owner matrix](../../docs/INSPECTION_CASE_LIFECYCLE_OWNER_MATRIX.md) distinguishes an exact actual period from all other timelines.
3. **Read API.** `GET /cases/{case_id}/workspace` returns the start/end, period state and ordered segments together from `backend/app/services/catalog.py:4749–4770`. `backend/app/read_models.py:487–490` exposes typed dates. The old scalar dates and ordered periods describe the same original business field.
4. **First incorrect.** `CaseInspectionWorkspace` bound `Ngày kiểm tra` exclusively to non-empty `inspection_period_segments`. The selected Case could have old persisted dates in the same response while React rendered `Chưa có`. Combined with the fixed scope split and neighboring supporting content, the whole outcome row could also fall below the stage viewport at 1366×768.
5. **Current rendering.** Show each server-provided visit separately. One day is formatted once, a range stays a range. When there are no rows, show the same field's historical date or date range only when a start exists and source state is `KNOWN` or unspecified. Contradictory/non-date states and end-only data stay empty. This is a read projection; period edit availability, ordered writes and their version precondition still come from the current API.

| Date or signal | Source / owner | Treatment |
| --- | --- | --- |
| Ngày kiểm tra | `db_ktra` relative 13, inspection periods, old actual start/end | P0 fixed. |
| Ngày viết báo cáo | R2 row 3 left, `edKTBienban`/relative 15. Reconciliation maps proven date of `B. bản` into `minutes_recorded_on`, with time separate. | Main form uses the R2 label and the existing outcome date binding. It is never used as the actual inspection day. If a report-written date is a distinct new fact, an approved source/DTO is needed. |
| Ngày QĐKT | `edKTQD`/relative 14, decision date and structured reference | Kept separate, with split editors. |
| Planned start/end | `InspectionPlan.plan_start_on/plan_end_on` | Separate plan editor. |
| Execution timestamp | Inspection execution event | Remains timeline data. |
| Ngày thẩm định / đánh giá cuối | CaseAssessment / final evaluation and event evidence | Distinct owners. There is no separately confirmed date field in R2. |

No live rehearsal/production data was queried. For any historical Case with a proven workbook date and both semantic API representations empty, the backend should trace its exact legacy-row mapping, inspect the imported outcomes and period rows, and expose the original value via the existing outcome/period contract. Preserve provenance and ambiguity. This is a defect criterion, not a claim about a particular live Case. Unsupported raw expressions and multiple visits without segment rows must be reconciled at the backend owner.

## Other missing or mismapped content

| View | Original evidence | Gap and decision |
| --- | --- | --- |
| Thông tin chung | R0, `Giới hạn` left below the scope | Current summary always prints an empty placeholder. Confirm an authoritative selected-certificate limit in the summary contract before binding it. |
| Kiểm tra thực tế | R2 groups reference/date in one decision box and shows four individual document buttons | Split editors and the authorized document workspace remain. Combining field writes or guessing document bindings would change contracts. |
| Báo cáo khắc phục | R3 side-by-side round 1/2 and supervision group | Keep repeatable rounds. No approved binding for supervision date, report, or supervisor from CAPA fields. |
| Xử lý tiếp | R4 final evaluation, compliance deadline, PCT/CT references and dates | Restored four read fields above the existing timeline using outcome facts and the reference/submission date of each matching round. Editing and finalization remain with the existing owners; original inline edit placement and direct document buttons remain open. |
| Facility/Case GPs | R5/R8 individual certificate data, documents, and lifecycle context | Bounded document controls remain gated. Do not use assessment scope to fill certificate scope or infer missing history. |
| Facility/Case ĐĐK | R6/R9 ranked lists, basis, grouped GMP/GLP/GSP/GDP, CCHN information | Keep canonical typed basis and group evidence. Where absent, no inference from identifiers, text or certificate type. |
| Case notes and scope | R1–R6 persistent `Ghi chú` below the stage and two scope tabs | Scope controls are present. Ownership of one cross-stage note is unproven. Do not copy the CaseAssessment, CAPA or a document's note. |
| RecordForm / ExtRecordForm / SelectFile | Static VBA shows contextual checklist and file actions | Runtime and business contract gaps remain in [ground truth](LEGACY_UI_GROUND_TRUTH.md). |
