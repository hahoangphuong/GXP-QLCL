# Excel/VBA UI ground truth

Reviewed against `origin/main` at `98e38b9ba48bcce1ba7a095c63b3e42965774746`. A runtime capture establishes the visible control, sequence and grouping. A UserForm definition can establish a control and relative placement. A VBA read/write path can establish data ownership and interaction. The API and React establish current web behavior. These evidence types are recorded separately in the [field matrix](UI_FIELD_PARITY_MATRIX.md).

## Original sources

| ID | Source | What can be established |
| --- | --- | --- |
| R0 | Operator's MainForm runtime screenshot of Thông tin chung, showing code 48.1A | Master location, horizontal legacy selectors, four tabs, scope/identity panes and labels. |
| R1–R6 | Operator's MainForm runtime screenshots for the six Case workflow steps, supplied in this chat; R2 is Kiểm tra thực tế, image attachment `codex-clipboard-aca5e4cb-9a61-4aaf-8239-e3f6fdde5638.png` | History on the left, stage fields and document actions on the right, notes and scope below, the six tab labels. R7 is a duplicate view of R5 in that series (image #8). |
| R8 / R9 | Operator's facility GPs and ĐĐK runtime captures (images #7 and #9 of the nine-image series) | Certificate list/detail geometry, field ordering, visible business controls. |
| M | Local `artifacts/legacy_audit/vba_sources/GPs/MainForm.frm`, with paired MainForm FRX from the ZIP | See lines 22, 854–879, 2147–2165, 2610–2625, 4199–4229 for inspection fields and context. Previous FRX control geometry is recorded in [the parity matrix](LEGACY_UI_PARITY_MATRIX.md). |
| D | Local `RecordForm.frm/.frx`, `ExtRecordForm.frm/.frx`, `SelectFile.frm/.frx` and other forms in `GXP-VBA code.zip` | RecordForm line 1014 reads the actual day from `db_ktra` and derives start/end. Existing evidence covers document triggers, partial checklist and picker behavior. Full runtime states remain unknown. |
| W | Local `Danh sách Kiểm tra GPs.xlsb` and `GPs.xlam`, with worksheet/range maps in [reference notes](../../docs/UI_REDESIGN_VBA_REFERENCE.md) and [workspace notes](../../docs/UI_REDESIGN_VBA_WORKSPACE_FORMS.md) | Baseline inventory. Date lineage follows `db_ktra` through the named range and mapped relative column. No macros were executed and no source workstation data was copied to Git. |
| A | [Approved decisions](../../docs/DECISIONS.md), [Case owner matrix](../../docs/INSPECTION_CASE_LIFECYCLE_OWNER_MATRIX.md), and instructions in this chat | Keep canonical state and authorization. Keep master table, vertical rail, action panel, two inline filters, and history unchanged where the operator expressly requested it. |

Local archive SHA-256 prefixes for reproducibility: workbook `c12537ea5a5c9f47`, add-in `52725cba1fd87107`, VBA ZIP `6227fb0a6b3d74fa`. Read-only inspection of the XLSB package confirmed `xl/workbook.bin` and 32 worksheet binary parts. Original screenshots are retained with the operator's messages. New website captures use synthetic data.

## Route inventory

| Route in `App.tsx` | VBA counterpart or web classification | Review boundary |
| --- | --- | --- |
| `/` | Web dashboard | No exact MainForm tab demonstrated. Existing read surface. Presentation approval separate from the VBA contract. |
| `/privacy` | Web legal/authentication | Public website requirement. |
| `/terms` | Web legal/authentication | Public website requirement. |
| `/search` | MainForm and adjacent forms | R0–R9. Master and history operator exceptions preserved. Deepest field comparison in this pass. |
| `/workflow` | Web work queues | Worksheet planning concepts exist, but a queue and URL contract do not correspond to a specific original form. |
| `/documents` | Web entry to authorized document metadata | D establishes contextual legacy actions. A global register has no evidenced layout equivalent. |
| `/documents/cases/:caseId` | RecordForm/ExtRecordForm concept | Keep Case-specific metadata and authorized document commands. Runtime order and disabled states partially evidenced. |
| `/documents/change-requests/:changeRequestId` | Contextual Change Request dossier | Same general document role. Exact legacy registration view unknown. |
| `/documents/certificates/:certificateId` | Web register for certificate documents | R5/R8 show contextual document buttons. Register/version view is web-only. |
| `/documents/business-eligibility-certificates/:eligibilityId` | Web register for ĐĐK documents | R6/R9 support dossier context. Register/version view is web-only. |
| `/certificates/business-eligibility/:eligibilityId` | Web deep-link to R9 read detail | Compare detail fields, not route or version navigation. |
| `/reports` | Web reports and export | Worksheet/filter/planning sources are related. Exact report columns, order, mobile and export UI need separate authority. |
| `/reports/certificates/:certificateId` | Web GPs report drill-down | R8 supports certificate detail semantic comparison. |
| `/reports/change-requests/:changeRequestId` | Web change report drill-down | MainForm source has a Change Request branch. Runtime capture of that branch is missing. |
| `/admin/system-status` | Web technical administration | Technical labels appropriate in this protected route. |
| `/cases` | Web redirect | No legacy form. |
| `/cases/:caseId` | Web UUID deep-link resolver | Selected Case workspace uses MainForm evidence. URL resolution is a web-only navigation contract. |

## Evidence still required

- Runtime capture of actual Excel editing in MainForm, RecordForm, ExtRecordForm and SelectFile with each file mode, keyboard path and disabled state. Form/source names do not establish runtime layout.
- Change Request-specific MainForm panels, company/site and production-line creation states, CCHN forms, and non-GMP examples. Worksheet list and report keyboard/export behavior remain unverified.
- Review existing web-only features separately for product approval of exact scope and placement. Current code and a prior merge are not approval evidence.
- No direct comparison with authenticated live rows, physical NAS/Word output or native screen reader. Fixture browser output establishes only current web presentation and behavior with supplied data.
