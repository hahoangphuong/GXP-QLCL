# Batch XL — legacy source-field correction (07 Dec 2026)

## Status and scope

This patch corrects two **proven incorrect contracts** only. It does not write to the rehearsal database, backfill historical inspection periods, adjust certificate/state logic, collapse Search contexts, or authorize a production cutover.

### A. Independently verified source mapping: Kết quả vs Đ. giá

An exact row was found in the committed snapshot `artifacts/phase3c/legacy_snapshot.json` on base `49f49d6416f58e0fad1142c26962368f5e1931de`: `db.ktra` ID `1455`, dossier `468/TT47`, line `B`. Its `Kết quả` is `Đạt` (dossier assessment) and its `Đ. giá` is `A` (inspection evaluation). Other historical rows show distinct vocabularies for these columns, confirming distinct semantics. The prior importer incorrectly wrote the `Kết quả` cell into both `CaseAssessment.assessment_result` and `InspectionOutcome.outcome_result`.

The importer now maps `db.ktra.Kết quả` to `CaseAssessment.assessment_result` and `db.ktra.Đ. giá` to `InspectionOutcome.outcome_result` independently, without fallback between columns. Its length preflight and regression are updated to use each exact source field. `Thẩm định HSĐK` has values such as `Hoàn thành` and `Chờ thẩm định hồ sơ ...`: a *process status*, not a replacement for either result.

The same source row has `Ngày nộp` **empty**, while the operator's original VBA screenshot displays `03-09-2025`. This is a source-version/source-path divergence, not evidence that the web can safely invent a date. Source provenance and original VBA field binding are required before any historical recovery. Existing persisted rows are untouched; a new import can expose collision guards rather than silently repairing old contamination.

### B. Extra field in legacy dossier screen

The original dossier screen does not show `Người nộp hồ sơ`. The web `CaseApplicationWorkspace` previously displayed an editable `applicant_name` field, although the historical importer always sets it to NULL. The field is now omitted **from this screen only**. The API/data model are not deleted, preserving unrelated workflows and compatibility. UI tests are adjusted to enforce original form ordering and absence of this field. `Ngày nộp`, `Mã hồ sơ`, `Ngày thẩm định`, `Người thẩm định`, and dossier assessment remain separate owners.

## Not solved by this patch

- 1,418 scalar-only historical inspection dates vs zero canonical period segments (05 Dec read-only observation); a separate approved source-bound reconciliation is mandatory before historical writes.
- Missing historical submission/assessment values, inspector roster and historical state contamination on Imexpharm 1.2B: first prove original row coordinates, imported persisted values, and current workspace readback.
- Search result duplication of unlinked facility-wide contexts with numbered canonical/legacy production lines: no generic prefix collapsing is authorized. Prove physical-line identity and ChangeRequest linkage before changing `CatalogReadService`.
- Prior importer inference `CaseState.CERTIFIED` based on `Kết quả` or `B. bản` remains flagged as suspect, not repaired in this narrow patch. Certification must be evidenced by Certificate owner; historical state updates require an independent plan.
- The original workbook and private audited inspection-period snapshot are not bundled in this PR. Screenshots of one Case are acceptance examples, not safe authorization for bulk updates.

## Validation

- Regression: `tests/test_phase2_import.py::test_db_ktra_result_and_inspection_grade_use_distinct_source_columns` and the exact committed 468/TT47 snapshot assertion.
- Frontend: `CaseApplicationWorkspace.test.tsx`, `CaseRegistrationWorkspace.test.tsx`; TypeScript typecheck/build.
- No database migrations or rehearsal writes. Do not auto-merge until CI and cross-head checks succeed.

## DB-only evidence probe (strictly read-only)

The new `tools/audit_legacy_case_parity_readonly.py` joins persisted Case, Site,
Application, Assessment, Outcome, Plan, Team and actual period segments for a
caller-selected dossier and its same-Site Case contexts. It does not connect to
Excel and explicitly reports `READ_ONLY_DB_EVIDENCE_NOT_SOURCE_PARITY`. It
requires the exact `gxp_legacy_rehearsal` database and Alembic
`20261125_0034`, asserts `transaction_read_only = on` before queries, bounds
all results, and does not use migration or workflow APIs. It never prints a
database URL or password.

From an authorized local VM shell with the **existing** runtime DB settings
already exported in the environment (no credentials pasted into chat):

```bash
cd /opt/gxp/src/GXP-QLCL
/opt/gxp/current-venv/bin/python -m tools.audit_legacy_case_parity_readonly --dossier-code '468/TT47'
```

This command is **not yet valid on a checkout without this PR** and must not be
used as a substitute for authenticated source V2 provenance or authorization to
modify any historical row.

## Rehearsal owner audit — 07 Dec 2026 (source snapshot comparison still pending)

Read-only V2 audit of dossier `468/TT47` / legacy inspection `1455` succeeded
with the pinned rehearsal schema `20261125_0034`; working HEAD unchanged,
no historical writes. The Case has scope B and the one physical ProductionLine
B (`af8023a9-610e-5925-900c-9214bd7002d3`). All nine same-Site Cases
use this identity. The Site also contains four historical administrative
Certificates with **both** production_line_id and line_code NULL; two of
these are current latest flags (legacy certificate IDs 1241 and 1598). Those
current administrative certificates are precisely classified into separate
`facility_wide` GMP search contexts by
`CatalogReadService._search_facilities_by_production_line`. Legacy change
request 189 is site-wide, with no affected-certificate link, but its
presence **does not create** the extra row for this Site: the search
algorithm only inserts its change-only fallback when no Case/Certificate
context exists for the entire Site.

**Do not remove administrative certificates** or broadly suppress all
facility-wide rows with physical lines; valid whole-Site issuance remains
possible. Original VBA's treatment of administrative foreign-issued
certificates versus physical GMP line history is not yet proven. A safe
projection fix needs an independent source/UI classification test, including
a site that legitimately has a facility-wide certificate plus line-specific
certificates. No search grouping mutation is approved from this DB-only audit.

Case 1455 is linked to two `db.cc` Certificate identities: 1491
(`776/GCN-QLD`, issued 19 Dec 2025) and 1518 (`93/GCN-QLD`, issued
06 Feb 2026). Thus currently persisted CERTIFIED may have historical
certificate evidence; the screenshot's waiting-CAPA state can refer to
an earlier moment. This does not justify converting any historical
Case state without dated VBA state expression, issuance evidence and
Case audit chronology.

Prospective importer fix: `db.ktra.Kết quả` and `B. bản` no longer
induce `CaseState.CERTIFIED`; imported Case starts
`APPLICATION_RECEIVED` pending authoritative lifecycle reconciliation.
This does not write existing Cases and does not deny the existence of
Certificate records imported from `db.cc`. Regression covers combinations
of the non-issuance fields with a linked Certificate. A follow-up migration
must explicitly establish an authoritative temporal state projection,
not blindly replay this starting state across persisted data.

## Read-only cohort comparison (new diagnostic; no historical apply)

`tools/audit_legacy_case_parity_readonly.py --cohort --runtime-env
/etc/gxp/runtime.env` compares the frozen V1 source
`artifacts/phase3c/legacy_snapshot.json` with persisted rehearsal owners
by original `db.ktra.ID`. It uses the same runtime parser and Alembic /
database transaction fence as the dossier audit, reports the exact SHA256 of
the V1 file, classifies field mismatches and blocks duplicate Case source
identities and mismatched source Site ownership. It deliberately reports
`historical_corrections_authorized: 0`.

The results are **not** current-workbook proof: the earlier 1455 submission
date divergence proves the frozen V1 source is not sufficient to backfill
every missing date. No bulk historical UPDATE, source-to-target replay or
reconciliation approval is implied. The inspector roster and official
VBA-derived Case status still require independent evidence.

The cohort pass additionally reports every latest facility-wide Certificate
that coexists with any physical ProductionLine, with a focused listing for
legacy Site codes `1.2` and `1.3`. These rows are **candidates for
operator review**, not proven data corruption: Catalog's source-grain rules
must preserve valid administrative whole-Site certificates. The cohort tool
reports counts and the limited spotlight, not a bulk mutation.

## Cohort V1 qualification correction — 07 Dec

The first cohort run returned `1492` affected Cases, including
`outcome_result: SOURCE_MISSING_TARGET_PRESENT=1177` and
`decision_reference: SOURCE_PRESENT_TARGET_WRONG=1220`. **Do not treat
those numbers as data-repair counts.** The extracted PR diagnostic was run
from a temporary file with `PYTHONPATH` pointing to the deployed main
checkout. Consequently it imported the older `phase2_import.FIELD_ALIASES`
without new `Đ. giá` mapping, falsely reporting every such source grade
missing. The QĐ comparison also compared full source text (`số ... ngày ...`)
with canonical reference-only text, inflating mismatch counts.

The revised audit resolves the frozen original V1 headers **inside the
standalone diagnostic**, without consulting the deployed importer's aliases.
It calls the existing fail-closed decision parser to compare the separate
canonical reference and date fields. Multiple/unresolved source decisions
remain unsupported instead of being reduced to a single decision. Exact
committed-source fixture 1455 and stale-importer regression lock the result.
The new audit schema is `GXP_LEGACY_V1_COHORT_DB_ONLY_AUDIT_V2`.

The first run's 764 missing assessment results and 1143 missing
inspection end dates remain **diagnostic signals**, not approved historical
writes; the complete corrected count must come from a fresh single V2
cohort replay. The initial `1492` affected count must be discarded and
recomputed. This correction does not change Case, Certificate, or Search
data in PostgreSQL.

## Post-V2 correction: placeholder provenance and actionable impact

The V2 cohort run returned 1,478 affected Case identities. Some V2
warnings are not defects: literal legacy `-` placeholders in fields
such as dossier code, assessor name and assessment result were reported
as `SOURCE_MISSING_TARGET_PRESENT` when the canonical owner preserved
the same literal `-`. The revised audit distinguishes
`SOURCE_PLACEHOLDER_TARGET_LITERAL` versus
`SOURCE_PLACEHOLDER_TARGET_NULL` without treating either as a
historical repair candidate. It does **not** change the canonical
representation or silently normalize away source evidence.

The newest read-only cohort contract reports independently:
field-level mismatch occurrence counts; DISTINCT impacted Case counts
per field and category; first 30 impacted legacy IDs per field;
the source-only legacy IDs; source-value / placeholder / blank totals;
and grammar-shape counts for inspection dates. The bounded
whole-Site Certificate candidate audit and the Case 1455 source witness
are retained. This remains a frozen V1 snapshot comparison, with
`historical_corrections_authorized=0`; no write or merge eligibility
follows simply from these counts.

Do not use either the V1 count of 1,492 or V2 count of 1,478 to
approve a historical data patch. Both predate the placeholder
classification and lack current-workbook acceptance for missing
source dates or Case timeline. Qualification must pin the final
candidate SHA and re-run the V4 cohort report once.

## V4 rehearsal cohort receipt and V5 period-shape follow-up

The VM operator's V4 read-only run returned: 1,543 frozen source rows,
1,533 valid source legacy IDs, 1,496 joined target Cases, 37 source-only IDs,
10 rows with no source ID, **1,475** Case identities having one or more
substantive flags. Pin the evidence source SHA256
`b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`.
Unmatched IDs and substantive flags must be investigated separately.

Large source-present differences: `assessment_result` missing in 764 Cases;
`outcome_result` wrong in 958, missing in 236; `inspected_on` wrong in
892; `inspected_to_on` missing in 1,143. Decision date/reference each
missing in 59 and each matched 1,220. The 1,143 missing end dates
include single-day source visits whose ending date may equal their starting
date, and multi-day source visits. Neither permits a blanket assumption
without inspecting their exact original period shape and canonical source
ownership. V5 now independently classifies `END_ONLY_LEGACY_PROJECTION`,
`SINGLE_DAY_END_MISSING`, `MULTIDAY_END_MISSING`,
`BOTH_DATES_MISSING`, `FULL_PERIOD_MATCH` and
`OTHER_PERIOD_MISMATCH` and includes 30 bounded source identities per
category.

V4 source grammars: one known visit in 1,412 Case rows, two
disconnected segments in 11, three in one, 54 pending,
one non-date expression, one unresolved; 12 source dates missing and
four not applicable. Never transform multiple disconnected visits into
an enclosing period. These 1,496 rows are from a frozen workbook, not
proof of a present-day operator-edited state. Any historical repair tool
must require a separately approved immutable source and an explicit
transactional data-correction plan. This diagnostics PR continues to
authorize **zero historical writes**.

An unrelated but relevant CI qualification failure was found in
`tests/test_audit_legacy_case_parity_readonly.py`: the official
`resolve_database_url` path uses `quote_plus`, and SQLAlchemy URL
password parsing does not interpret `+` as a space. The audit-only URL
builder now uses `sqlalchemy.engine.URL.create` from the exact parsed
runtime `DB_*` values; a directly specified `DATABASE_URL` remains
authoritative. Regressions cover special credentials and prevent remote
or wrong-target database access. The production application configuration
is left unchanged by this patch.

## V5 receipt and V6 non-mutating reconciliation groups

The VM V5 cohort replay confirmed `1,496` joined Case identities,
`1,475` flagged identities, `772` `END_ONLY_LEGACY_PROJECTION`,
`269` `FULL_PERIOD_MATCH`, `240`
`SINGLE_DAY_END_MISSING`, `10` `MULTIDAY_END_MISSING`,
`1` `BOTH_DATES_MISSING` and `120`
`OTHER_PERIOD_MISMATCH`. The latter group may contain legitimate
operator changes or dates with independent provenance and cannot be
blindly overwritten. Source parsing classified 12 multiple-segment
Cases, 54 pending, one non-date expression and one unresolved date
expression; these are never eligible for single-range inference.

New V6 `reconciliation_readonly_groups` reports bounded samples and
counts for the distinct single-source periods listed above, sourced
`CaseAssessment.assessment_result` missing at the target, and
`InspectionOutcome.outcome_result` missing/different. It does not
overwrite Case, Assessment, Outcome, Plan or any Event. V6 grouped
candidates exclude cross-Site identity mismatches, unknown period
expressions and literal dash placeholders. Group counts may overlap
and therefore must not be summed into a count of Cases. The samples
show both source and target values and explicit `write_authorized:
false`; the policy demands independent current-source qualification,
exact child-owner matching and before/after/rollback evidence before
any future migration.

V5 and V6 remain frozen source-analysis artifacts, **not** an
operator-approved restoration of present-day historical values.

## V6 VM receipt and V8 owner admission evidence

On rehearsal `gxp_legacy_rehearsal`, operator V6 run passed with frozen
snapshot sha256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`
and **zero database writes**; 1,496 eligible Case identities and
1,475 Case identities with at least one substantive mismatch. Read-only
groups confirmed: `ASSESSMENT_MISSING_SOURCE_PRESENT=764`,
`OUTCOME_VALUE_DIFFERENT=958`, `OUTCOME_MISSING=236`,
`PERIOD_END_ONLY_LEGACY_PROJECTION=772`,
`PERIOD_SINGLE_DAY_END_MISSING=240`,
`PERIOD_MULTIDAY_END_MISSING=10`, and
`PERIOD_BOTH_DATES_MISSING=1`.

The additional V8 read-only contract requires exact source Site identity
to form a group, and captures `case.id`, `case_assessment.id`,
`inspection_outcome.id` or `inspection_plan.id` plus owner
`updated_at` for bounded examples. Group-wide
`owner_identity_evidence_counts` distinguishes `CASE_AND_CHILD_ID_PRESENT`
from `CASE_OR_CHILD_ID_MISSING`; absent children must be handled by an
explicit separate workflow, not an UPDATE against a guessed owner.
`DECISION_REFERENCE_AND_DATE_BOTH_MISSING` is included only when the
single source decision contains an independently parsed reference and date.
Multiple decision occurrences remain excluded from that scalar category.

The captured `updated_at` is evidence for future stale-target
protection, **not sufficient to authorize a write or prove operator
history was unchanged**. A future migration must also re-read exact
before-values transactionally with row locks, validate source revision
and approval, produce a rollback receipt, and reject any overlapping
write made between audit and application. No such migration is
implemented, enabled, or approved by this PR. The V8 diagnostic has
no UPDATE/INSERT/DELETE path.

## V8 source-owner qualification receipt and V9 static guarded preflight

The operator V8 cohort read-only run on `gxp-web-prod` verified all
1,496 eligible Case identities and reported 1,475 with nontrivial
discrepancies, without DB writes. All 764 missing Assessment results,
958 changed Outcome results, 236 missing Outcome results and 1,023
source-known single-visit Period cases in the four incomplete-period
groups had both Case and child-owner IDs present. All 59 missing
Decision/reference/date pair candidates had a valid Case but **no
InspectionPlan child owner**; those 59 cannot be handled by an owner
UPDATE. A distinct create-record process would require an approved
QDKT provenance and independent transactional tests. No such process
has been implemented or approved.

V9 adds a deterministic, full-cohort `read_only_preflight` receipt,
which hashes all candidate proposals, emits group-level guard
classifications and at most three before/after witnesses per group.
Each proposal is pinned to the legacy source ID + Site ID, exact
Case ID, exact existing child-owner ID, child `updated_at`,
before-values and proposed values. Pure simulation rejects changed
Case/owner/Site identity, stale child timestamp, missing child
identity or timestamp, mismatched before-values and cross-owner fields.
Inspection period start and end must be assessed as one inseparable
pair. A matching read-only guard result is named
`PREFLIGHT_CONSISTENT_NOT_AUTHORIZED`, explicitly **not**
`APPLY_ALLOWED`. No write engine or rollback writer is present.

V9 neither authorizes use of the frozen V1 snapshot as a current
source nor proves that the target had no legitimate operator changes
since the initial import. True remediation needs approved source
provenance, separate before/after manifests, full transactional
admission and rollback on a disposable database first. The V9
`proposal_sha256` is a preview inventory fingerprint, **not** an
approval token, migration checksum or replay authorization.

## V9 qualification receipt and V10 independent second-read correction

VM V9 receipt: 3,040 total preview proposals, SHA256
`7b10ea88d16fe7ec6ccffabe52d7727e2f49e008fdc83d140513cb23f71b9299`.
Of these 2,981 were tagged `PREFLIGHT_CONSISTENT_NOT_AUTHORIZED`;
59 absent `InspectionPlan` children were
`BLOCKED_OWNER_ID_MISSING`. **The 2,981 labels were only
self-consistency results**: in V9 the pseudo-current values were built
from the same proposal. This is not independent evidence of PostgreSQL
staleness or lack of operator edits.

V10 corrects that evidence claim: the read-only audit performs a
*second PostgreSQL SELECT* of the same cohort after constructing the
first observation, and rechecks the complete proposal inventory
against separate read values for Case UUID, Site/legacy identity, child
UUID, owner `updated_at` and exact before-values. Missing, duplicate,
changed, or stale second-read targets block the corresponding proposal.
Pure unit callers with no independent observation now report
`SELF_CONSISTENT_NOT_INDEPENDENT`, not the misleading prior code.
`verification_mode` explicitly identifies the two modes.

Two read-only SELECTs can detect changes occurring between reads,
but do not make a future write safe: PostgreSQL could change again
after the second read. No writer is present and no V1 snapshot has
been approved for historical application. The existing Case and
QDKT safeguards, source snapshot hash, and rollback prerequisites
remain unchanged. Final historical restoration would need a separately
reviewed and authorized migration with transactional row locks and
a durable before-image rollback receipt. Do not use the V9 digest
to authorize any write.

## V10 read-only rehearsal result and V11 cross-group owner bundling

The operator's V10 rehearsal qualification was **PASS**:
`SECOND_INDEPENDENT_DB_SELECT`, 1,496 eligible Case identities,
1,475 affected, all 3,040 candidate proposals retained in the same
inventory digest
`7b10ea88d16fe7ec6ccffabe52d7727e2f49e008fdc83d140513cb23f71b9299`.
The second read agreed with the first for the 2,981 proposals targeting
existing children; 59 missing `InspectionPlan` children were blocked.
This supports within-audit stability only: it cannot prove no edit will
happen after the second read or distinguish intentional historical edits
from import mistakes. `source_approval` stayed
`NOT_APPROVED_FROZEN_V1` and `historical_writes_authorized=0`.

**V11** adds a separate owner-bundle integrity analysis over all 3,040
proposals. It identifies when independent suggested changes to the same
`InspectionOutcome` share the same Case, Site, owner ID, and freshness
version, and combines only disjoint field descriptions for *diagnostics*.
It rejects overlapping field disagreements, owner identity/version
changes, missing child ID and missing freshness timestamp. It reports
the count of distinct owner bundles (not just proposals), unique
field counts, a deterministic bundle digest and three bounded witnesses
per result status. It deliberately produces no executable UPDATE,
INSERT or DELETE plan. A bundle tagged
`BUNDLE_CONSISTENT_NOT_AUTHORIZED` is not permission to write.

Further qualification still required: independently approved current
source or specific historical restoration authority, source-lineage
review (including decisions spanning multiple QĐKT events), validation
of existing inspection-period segment owners, a transactional
CAS/row-lock migration tested on a disposable DB, and a durable
before-image/rollback receipt. The 59 Cases without an
`InspectionPlan` belong to a separately authorized create flow and
must never be included in an UPDATE plan.

## V12 final aggregate owner-gate qualification contract

V12 retains V10's independent second database read and V11's
cross-group same-owner bundle consistency gate. It adds a second
**per-owner independent verification** verdict: every proposed field
within a single CaseAssessment or InspectionOutcome must have passed
the independent read in order to classify that owner as
`OWNER_ALL_FIELDS_INDEPENDENTLY_CONSISTENT_NOT_AUTHORIZED`.
If *any* field is stale, missing, duplicated, unverified, or missing a
child-owner, the entire bundle is
`OWNER_BLOCKED_OR_UNVERIFIED`. If no independent second read was
supplied the bundle is `OWNER_SELF_CHECK_ONLY_NOT_AUTHORIZED`.
These labels never confer permission to write.

The owner-bundle count is intentionally smaller than the proposal
count whenever e.g. the same InspectionOutcome needs both a result
and a period correction. Do not add overlapping group counts to
infer distinct Case counts. Any future migration must explicitly
choose how to handle co-owned fields, resolve historical source
authority, and verify complete owner state in an ACID transaction.
The current implementation remains read-only, no rollback/apply
engine is present, and 59 missing InspectionPlan child records
must remain blocked.

## V13 independent persisted inspection-period segments

An extra read-only query now inspects the actual
`inspection_period_segment` records belonging to eligible legacy
`InspectionOutcome` owners. This addresses an important missing
reconciliation dimension: the scalar `inspected_on` /
`inspected_to_on` projection can disagree with source while the
normalized actual visit segment already matches the source. For
each of the 1,412 one-visit source rows, V13 distinguishes:
`EXACT_SINGLE_SEGMENT_MATCH`,
`SINGLE_SEGMENT_CONFLICT`, `NO_PERSISTED_SEGMENTS`,
`MULTIPLE_PERSISTED_SEGMENTS`, and
`NO_INSPECTION_OUTCOME_OWNER`, with up to 30 source legacy IDs
per class. Synthetic tests cover exact, conflicting, missing and
duplicate-segment structures, and mark absent query evidence
`SEGMENTS_NOT_QUERIED` rather than implying successful validation.

A match in `inspection_period_segment` is **not** evidence to
overwrite scalar dates automatically. In particular, multiple visits
must remain multiple visits, and the source V1 snapshot cannot
override later operator amendments without authoritative review.
No segment writer, scalar date writer, rollback writer, or approval
path exists in this PR.

The aggregate V13 output must be reviewed alongside the V12
per-owner independent field gate and cross-group owner bundle
conflict summary. This is one read-only diagnostic batch;
the operator is not asked to run separate source/owner/segment passes.

## V13 VM receipt: all 1,412 single-source visits lack persisted child rows

The operator's V13 rehearsal read-only audit returned:
`proposal_count=3040`, `owner_bundle_count=2173`,
`owner_bundle_sha256=d265e1d339d5029bed7051ed2f442e4047839bef8daf4488d8ccce08cebef77d`.
Of 2,173 distinct owner bundles, 2,114 were independently
self-consistent and not authorized for writes; 59 were blocked because
the `inspection_plan` child is missing. The source of record remains
frozen V1, not a current approved workbook.

Most importantly, V13 found **zero persisted
`inspection_period_segment` records for all 1,412 Cases with one
known source visit**, despite the source period parser proving one
date segment per Case. The source parser also reported 11 Cases with
two source visits and one with three. This is a systematic legacy
migration gap in the current rehearsal population, not a request to
construct an enclosing date span. Merely importing scalar start/end
dates would leave a normalized owner missing.

V14 independently measures the *global* segment table count and
the number of its rows associated with Cases carrying legacy IDs.
It classifies source visit sequence availability for **every KNOWN
source period**, including disconnected two-/three-visit sources;
the previous V13 audit classified only single-visit sources. The
bounded witness includes exact source visit ordinals and date ranges,
actual persisted visit tuples, owner presence and explicitly
`write_authorized=false`. This avoids concluding that the global
segment table is empty solely from a legacy-cohort query.

The current PR still does not deploy or execute a backfill. The
existing importer already calls `_ensure_inspection_period_segments`
during source-bound import, but the rehearsal DB may have been
populated by an earlier importer or migration revision. An explicit
historical repair would require source authority, approval,
transactional identity checks, coordination with scalar fields,
segment ownership, and a complete rollback plan; no historical
write has been authorized.

## V14 confirmed gap and V15 two-read source-visit admission

The operator's V14 read-only receipt on `gxp_legacy_rehearsal`
established `global_segment_count=0` and
`legacy_case_segment_rows=0`. The frozen V1 source contains **1,424**
matched Cases with source dates parsed into **1,437** individual visit
segments: 1,412 singleton-visit Cases, 11 two-visit Cases and one
three-visit Case. All source visit sequences are absent from the
persisted segment table. V14 had `database_writes=0` and retained
3,040 candidate scalar proposals / 2,173 owner bundles, 59 of them
blocked on absent InspectionPlan. The preview inventory SHA256 remains
`7b10ea88d16fe7ec6ccffabe52d7727e2f49e008fdc83d140513cb23f71b9299`.

V15 introduces **a second independent SELECT of visit-segment rows**,
plus a source-visit admission simulation for every KNOWN source visit
sequence. The admission compares Case ID, legacy identity, Site ID,
exact Outcome UUID, Outcome `updated_at`, existing scalar dates and
`inspection_period_state` between the two observations; it also
compares exact persisted visit sequences. A concurrent insertion,
changed owner, changed period state or missing owner blocks the
preview. All missing source visit candidates remain labeled
`SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED`, never
`APPLY_ALLOWED`. The inventory exposes case counts, total expected
segment counts and bounded legacy IDs by guard result.

Neither a read-only preview nor this frozen source gives legal or
business authority to restore historical rows. In particular,
the 1,437 source segments should not be inserted merely because
the destination table is empty. Explicitly approved source provenance,
operator edits since import, attached evidence and the Case history
must be reconciled before any transactionally guarded migration.
This PR has **no segment INSERT, no scalar UPDATE, and no
recovery/rollback executor**.

## V15 VM receipt, V16 independent lifecycle context gate

The operator V15 rehearsal read-only qualification PASS showed:
`eligible_cases=1496`, `source_visit_cases=1424`,
`source_visit_segments=1437`, `global_persisted_segments=0`,
`legacy_persisted_segments=0`. Every source visit was classified
`SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED` on two observations.
The 3,040 scalar proposals retained the same SHA256
`7b10ea88d16fe7ec6ccffabe52d7727e2f49e008fdc83d140513cb23f71b9299`.
Owner bundles remain 2,114 technically consistent and not authorized;
59 InspectionPlan bundles have no existing child. No writes occurred.

V16 adds an intentionally conservative, read-only lifecycle-context
risk inventory for the 1,424 source-known visit Cases. It counts
non-initial Case states, case inspection events, existing
inspection-decision records, site-level certificate presence, a
recorded final evaluation and a recorded minutes date. These markers
can indicate later activity or require an investigation before
restoring stale source facts. A certificate found at the **same Site**
does not by itself prove that it was issued through the candidate
Case; that marker is explicitly labeled
`SITE_CERTIFICATE_CONTEXT_NOT_CASE_LINK`.
The negative category `NO_FLAGGED_SIGNALS_STILL_NOT_AUTHORIZED`
must not be interpreted as evidence that a Case never changed:
other audit, CAPA, operator annotations or evidence owners may exist.
All categories remain unapproved until the frozen V1 data's authority
and any post-import edits are established.

The V16 qualifier does **not** implement or propose SQL updates,
inserts, deletion, rollback or automatic correction, and never treats
the absence of a lifecycle marker as permission to write.

## V16 rehearsal result and V17 nontrivial stratification

V16 operator read-only qualification PASS preserved 1,496 eligible
Case identities, 3,040 proposed scalar changes and exactly 1,424
missing-source-visit cases / 1,437 source visit segments. All 1,424
Cases were marked `REQUIRES_INDEPENDENT_LIFECYCLE_REVIEW`.
The six signals were nonexclusive: 1,290 had a final evaluation,
1,196 had inspection-decision rows, 1,420 had inspection-event rows,
1,149 had recorded minutes, 1,408 had noninitial Case state and
1,408 had some same-Site certificate context. These totals MUST NOT
be summed or interpreted as certificate links to the same Case.
The uniform all-flagged result is not discriminative and does not
establish source approval.

V17 replaces reliance on this uniform flag for prioritization by
reporting two additional **mutually exclusive** stratifications of
the 1,424 source-known-visit Cases: exact combinations of the six
lifecycle context signals, and source/scalar/period-state/visit-count
conditions. The latter includes exact scalar period but missing
segment, scalar mismatch with known or null period state, non-KNOWN
period state, multiple visit sequences, and existing-segment
conflicts. The output provides counts, expected segment counts, and
bounded sample legacy IDs per category. Tests verify the categories
remain exclusive, do not flatten disconnected visits, and do not
equate an empty risk-signal set with authorization.

This is a review worklist, NOT a safe automated backfill list.
Frozen V1 source authority remains unapproved. No historic writes,
migrations or rollback executors are introduced.

## V17 rehearsal PASS: 269 exact scalar, 1,143 scalar differences, 12 multi-visit

The operator's V17 read-only rehearsal run verified 1,496 eligible Cases,
1,424 source-known-visit Cases and all 1,437 missing source segments.
It partitioned the 1,424 source-known-visit Cases into:
- 269 single-visit Cases where scalar dates already match the source;
- 1,143 single-visit Cases where scalar dates differ and the recorded
  `inspection_period_state` is NULL; and
- 12 multi-visit Cases (25 source segments) requiring ordered sequence
  review: IDs 554, 576, 650, 778, 800, 964, 1004, 1113,
  1169, 1173, 1258 and 1345.

The V17 lifecycle patterns are mutually exclusive combinations of
six overlapping risk signals; none establishes the currency of frozen
source facts. All 1,424 cases still require historical provenance review.

V18 adds a stricter **single-visit scalar subtype inventory** across the
1,412 singleton Cases. Each appears in exactly one date-shape class:
`FULL_PERIOD_MATCH`, `END_ONLY_LEGACY_PROJECTION`,
`SINGLE_DAY_END_MISSING`, `MULTIDAY_END_MISSING`,
`BOTH_DATES_MISSING`, or
`OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW`.
The final category is never converted into a proposed scalar repair:
a different existing date may reflect later legitimate operator work.
The audit also provides a bounded list of IDs and a lifecycle-signal
combination breakdown per subtype, so the same V18 qualification
can prioritize a large batch rather than requesting one VM command
per subpopulation. Multi-visit rows do not enter the scalar inventory.

Expected partition given V17 and earlier period-shape evidence (to
verify on the pinned V18 commit): 269 exact, 772 end-only, 240
single-day missing end, 10 multi-day missing end, 1 both missing,
and 120 other mismatches. These are counts of Cases, not approval to
overwrite any scalar date. The frozen V1 source is not approved as
current or legally authoritative. The tool performs no UPDATE, INSERT
or DELETE and does not contain a rollback executor.

## V18 PASS and V19 unexplained scalar date review

The operator's V18 rehearsal read-only verification confirmed the
six-way exclusive subtype distribution on 1,412 singleton-visit Cases:
269 exact scalar period, 772 end-only legacy projections, 240 single
day with missing end, 10 multi-day missing ends, one both dates missing,
and 120 OTHER_PERIOD_MISMATCH cases. The other 12 Cases contain 25
source visit segments and must not be flattened into scalar dates.
The global segment table remains empty; all 1,437 source visits are
still absent.

V19 now divides *only* the 120 OTHER_PERIOD_MISMATCH Cases by
relative chronology and stored date shape: end-only, reversed,
early/later start-only, single-day inside/outside source,
nonoverlapping, containment, within-source, and partial overlap.
The output contains exhaustive legacy IDs per review category,
bounded paired dates and a non-authorization flag. An existing
date within, after or before the source is not automatically an
import error: it may reflect a later operator correction, chronology
or a source-trace discrepancy. The classification is for human
review and causal investigation, **never an automated replacement**.

Do not sum lifecycle signal group counts; they are overlapping.
Approval still requires an identified current source and explicit
historical remediation authority. No writer is implemented.

## V18 receipt; V19/V20 investigation and independent freshness

The V18 operator audit on `gxp_legacy_rehearsal` PASS confirmed all
1,412 single-source-visit Cases split exactly into 269 matching scalar
dates, 772 end-only legacy projections, 240 missing single-day ends,
10 missing multi-day ends, one missing both dates and 120 unexplained
scalar mismatches. Twelve multi-visit Cases remain separate. The
owner-bundle digest and 3,040 proposal hash were unchanged and
`historical_writes_authorized=0`.

V19 is a separate chronology-only taxonomy **of exactly the 120
unexplained mismatches**. It distinguishes mismatched start-only,
end-only, reversed range, disjoint source/target intervals, inclusive
containment and partial overlap. The full ID set is printed by
subcategory (maximum 120 per subcategory), along with bounded
source/target dates to support human investigation. The category
`OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW` is never
placed on an automated repair path; classification alone is not proof
of importer error.

V20 rechecks the V16/V17 lifecycle context independently against the
second PostgreSQL cohort SELECT. It compares the exact Case UUID,
legacy and Site IDs, Case state and `updated_at`, Outcome UUID and
`updated_at`, event/decision counts, site-certificate context,
final evaluation and minutes date. Changed, duplicated, absent or
unverified second observations receive separate blocking
classifications. A consistent second observation is
`LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED`: it cannot prove that
no changes occurred after the second read or authorize applying frozen
V1 data. Tests deliberately mutate Case lifecycle, freshness, event
and site-certificate context while leaving period data identical.

No PR artifact implements a write endpoint, one-off migration,
rollback runner or automatic source selection; every ledger remains
diagnostic and read only.

## V20 verified receipt and V21 date lineage diagnostic

The operator's V20 read-only VM qualification PASS confirmed that all
1,424 Case lifecycle contexts stayed stable between the two SELECTs,
while the historical snapshot source remains unapproved for writes.
All 120 unexplained singleton scalar mismatches have a target start
date with NULL target end: 114 have the target start later than the
source visit end; six have it earlier than the source visit start.
All 1,437 source visit segments remain absent across the database.

V21 correlates each of these 120 target start dates against **four
separately named database dates**: minutes recording, scalar decision
date, assessment date and application submission date. It reports
exact date coincidences, mutually exclusive lag bands relative to
source visit end, same month/day calendar coincidences and legacy
IDs per exact-match pattern. The source and target dates remain
visible only in bounded audit witnesses. This test distinguishes an
otherwise unexplained later date from a possible cross-field
misprojection worthy of reviewing the importer's source mapping.

Date equality with a decision or minutes is **correlation, not
causation**. In particular, multiple owners can legitimately carry
the same date; no guessed field swap or historical UPDATE is permitted.
The original 120 Cases stay in manual source review and all proposed
changes remain unauthorized. The audit does not implement or grant
a writer, rollback, or migration.

## V21 VM PASS: all 120 anomalous visit starts alias minutes dates

The operator's V21 audit PASS confirmed: 1,496 eligible Cases,
1,424 proven missing source visit owners (1,437 segments), and 2,114
consistent-but-unauthorized owner bundles. Exactly 120 previously
unexplained start-only dates equal `InspectionOutcome.minutes_recorded_on`;
all 120 are in the minutes-date alias class, with 114 target dates later
than the source visit and six earlier. Time-gap counts were:
42 at 0–7 days after source end, 49 at 8–30, 20 at 31–90,
one at 91–365, two over one year, six earlier. Case 216 is an
important ten-year anomaly (2003-09-11 source end, 2013-09-11
persisted start/minutes date).

The fingerprint strongly suggests an historical cross-field date
projection may have placed *minutes recorded date* into the
`inspected_on` scalar field. This is a hypothesis; exact equality
does not establish which importer code wrote the field or distinguish
a mistaken import from later operator corrections. The current
source-bound importer calculates `inspected_on` from the source
`Ngay K.tra` parser and separately preserves visit segments, which
is different from the observed rehearsal shape.

V22 exposes a dedicated minutes/date alias evidence panel with
the entire matching and nonmatching legacy ID inventory, an
earlier/later split and explicit `source_field_mapping_proven=false`.
Tests include both positives and a negative case where minutes and
stored start dates differ. V22 does not produce a writer, doesn't
reclassify existing dates as errors and leaves historical repairs
unauthorized.

## V23 specificity control for the 120/120 minutes-date alias pattern

V22 documented that all 120 unexplained source-vs-target single-visit
start dates exactly equal the corresponding `minutes_recorded_on` date.
V23 adds a crucial **negative-control denominator**: every one of the
1,412 single-visit Cases is classified by exact comparison of
`inspected_on` and `minutes_recorded_on` within its six exclusive
scalar date-shape groups. The output explicitly differentiates
`START_EQUALS_MINUTES`, `START_DIFFERS_FROM_MINUTES` and
`MINUTES_DATE_ABSENT`. Twelve disconnected multi-visit Cases are
excluded from this control and remain separate.

A 120/120 correlation within anomalous Cases could still be a common
property of legitimate Cases. The V23 cohort-wide control permits
comparing specificity before asserting that historical importer code
misassigned minutes dates. The observed business history and source
approval constraints remain in force. No restore or update is
authorized by any correlation.

## Operator-confirmed business rule: inspection dates are distinct from minutes dates

The operator explicitly clarified on 2026-12-08 that `db.ktra.Ngày K.tra`
(actual inspection dates, including ordered visits) and `B. bản`
(the minutes record date) are **two independent business fields**.
Typically the minutes record date is **on or after** the last
inspection day. This is a typical chronological expectation, not an
unconditional database constraint: a minutes date earlier than the
last inspection day requires review rather than automatic rewriting.

Therefore, equality between target `InspectionOutcome.inspected_on`
and `minutes_recorded_on` for 120 unexplained mismatches is evidence
of a *possible source-field mapping mistake*, **not** evidence that
minutes dates should be changed or that inspected_on is correct.
Preserve `InspectionOutcome.minutes_recorded_on` as a separate owner
field and preserve `InspectionPeriodSegment` as the actual visit
sequence. Any historical reconciliation of `inspected_on` and
`inspected_to_on` is distinct from minutes-field reconciliation.

Do not infer one date from the other, do not backdate minutes to
visit end, and do not automatically move an anomalous date between
fields. All 120 remain evidence-review-only and
`historical_writes_authorized=0`.

## V24 — source-visit end versus minutes date (operator-confirmed independent owners)

The business owner confirmed the inspection day or ordered inspection
visits and the minutes record date are separate facts. A minutes date
is **usually** the same day as or later than the final visit end.
A minutes date before the final source visit end is a **review
signal**, not a hard constraint or instruction to update one field from
the other.

V24 computes this chronology for all source-KNOWN visit Cases, using
the **last source visit end** (including disconnected visits), rather
than the legacy target `InspectionOutcome.inspected_on` scalar, which
may hold a minutes date in an earlier importer. Each Case is assigned
exactly one of `MINUTES_ON_LAST_SOURCE_VISIT`,
`MINUTES_AFTER_LAST_SOURCE_VISIT`,
`MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW`,
`MINUTES_DATE_NOT_RECORDED`, or
`MINUTES_DATE_UNPARSEABLE_REVIEW`. It also reports lag bands,
a breakdown by source visit count, and a crosstab by each of the six
single-visit scalar defect classes. The chronology is informational
and does not mutate `InspectionOutcome.minutes_recorded_on`,
`inspected_on`, `inspected_to_on`, or
`InspectionPeriodSegment`.

The V21 result that 120 of 120 unexplained stored start dates equal
the minutes date is now accompanied by a V23 cohort-wide negative
control and V24 visit-relative chronology. This supports a
potential historical cross-field projection investigation, not
proof that the minutes date was wrong. Frozen V1 is unapproved for
data writes; all 1,437 segments remain a read-only restoration
preview.

## V24 VM PASS and V25 early-minutes review

The V24 operator qualification PASS confirmed all 1,424 source-known
Case visit histories were partitioned against the independent minutes
date: 1,017 minutes dates on the source last visit, 115 after,
17 before and 275 not recorded. The last-visit anchor is derived from
the ordered source visits, not `InspectionOutcome.inspected_on`.
Of the 17 earlier dates, 16 occurred in a single source visit and
one in a two-visit Case. The scalar subtype crosscheck places ten
earlier minutes in `MULTIDAY_END_MISSING` and six in the
unexplained early-start group; the one remaining belongs to a
two-visit Case. This pattern needs separate evidence review, not
automated correction.

The same V24 comparison showed 772 end-only projection Cases,
240 single-day missing-end Cases, ten multi-day missing-end Cases
and all 120 unexplained Case starts equal the independently stored
minutes date. This correlation is compatible with an importer
misprojection but does not identify the writing code or prove
minutes data was invalid.

V25 further divides the 17 earlier minutes dates by their position
relative to source visit intervals: before *all* known visits,
within an earlier visit, in a gap between visits, or during a visit
but before its final day. Each Case enters exactly one class and
every class is labeled for review only. These distinctions are
important because an interim visit record or an unusual historical
timeline is not necessarily a data entry error.

The V25 qualification remains read-only, uses the same pinned source
and twice-read destination owners, and authorizes zero historical
writes. No minutes date is inferred from an inspection date or vice
versa.

## V25/V26: source-level provenance of independent minutes and inspection dates

The V24 read-only rehearsal operator receipt confirmed 1,424 KNOWN
source visits, 1,437 absent source segments and 17 minutes dates
earlier than the last source visit. V25 adds a review-only partition
of those 17 relative to the complete sequence of source visits:
before all visits, within a visit before final day, between separate
visits or within an earlier visit. It never treats an unusual timeline
as a hard database violation.

Direct inspection of the pinned frozen V1 JSON confirms that
`db.ktra.Ngày K.tra` and `db.ktra.B. bản` are separate source
columns. `B. bản` is predominantly a scalar date but also contains
blank, '-' and complex semicolon-separated date expressions or free
text. The source-bound importer currently places `Ngày K.tra`
into `InspectionOutcome.inspected_on` and normalized visit segments;
the `B. bản` source is mapped separately as a legacy minutes reference.
This difference is meaningful for historical provenance and cannot
be reconciled by copying a minutes date into an inspection date.

V26 adds the source column `B. bản` to the *frozen-source side* of
the audit. For each source-KNOWN visit Case, it classifies the
source minutes date against the independently persisted
`InspectionOutcome.minutes_recorded_on`, and separately
compares any parsed source minutes date with the persisted
`inspected_on`. Complex/unparseable source minutes expressions
are held for review and **never coerced into a single day**.
The source-to-target provenance matrix provides counts and bounded
legacy IDs per class. Even an exact triple match between frozen
source minutes, stored minutes and stored `inspected_on` does not
establish the historical writer or grant authority to change either
field. These additional categories cannot alter the existing
3,040 scalar proposals or the no-write authorization.

Unit tests include an exact source-minutes match, an unfilled source
minutes value, a complex two-date string, contradictory persisted
minutes, and a missing target minutes date that happens to equal
the stored inspection start. The entire V26 audit remains read-only.

### Future source-bound importer mapping issue discovered (not changed in V26)

Inspection of `backend/app/domain/phase2_import.py` identifies a
separate future-import contract gap: `FIELD_ALIASES` currently maps
frozen `db.ktra.B. bản` to `bbkt_reference`, and the Case import
passes that raw value into
`InspectionOutcome.bbkt_reference` but does not populate
`InspectionOutcome.minutes_recorded_on` or
`minutes_legacy_raw` in the same constructor. Since the frozen
`B. bản` column contains mostly real dates plus a few complex
expressions/free text, this is **not** an appropriate substitute
for a typed minutes date. It is also independent from
`Ngày K.tra`, which the current importer correctly parses as
visit segments. Design a separately qualified source-bound minutes
parser and preserve unparseable/compound raw evidence before any
future import run. Do not mutate rehearsal rows from this audit PR
and do not add an automatic mapping from minutes dates to inspection
dates.


### V27 — Source-relative chronology inside the 1,148 triple-equal cohort

The V26 equality `target.inspected_on = target.minutes_recorded_on =
source B. bản` does **not** establish whether source minutes occurred on the
last visit, later, or earlier. V27 partitions *only* exact triple-equal
records by comparing the independently parsed source minutes day with
**all** ordered `db.ktra.Ngày K.tra` visit segments. Exclusive classes
distinguish: after last visit; on last visit end; during last visit; within
an earlier visit; between visits; before all visits. Bound sample IDs
and exact counts stay in the read-only report under
`independent_source_minutes_lineage.triple_equal_source_minutes_vs_source_visits`.
No comparison uses a target inspection scalar as the reference timeline.
A minutes day before a visit remains **Review**, never an automatic error.

Historical Git review at V27 verified that the
`backend/app/domain/phase2_import.py` implementation at commit
`519741de4690fa6ba5860d4f0e51eaeb469e58de` (2026-10-15)
already derived `inspected_on` from `Ngày K.tra` and created
`InspectionPeriodSegment` records. Therefore this specific known
source implementation does not explain a bulk projection of `B. bản`
into `inspected_on`. This **does not** exclude a different legacy
importer, migration, pre-existing DB transformation, or subsequent
operator modification. No historical writer SHA has been proven.
The present `B. bản -> bbkt_reference` prospective import gap remains
separate and is **not** silently repaired using the read-only
`legacy_db_ktra_reconciliation.py` functions (which explicitly prohibit
production importer use).

#### Conditional recovery plan — no apply authorization

1. Approve provenance of the authoritative workbook/version for each
   `db.ktra` row, checking divergent screenshot data independently.
2. Freeze a source digest, document exact Case/Site/Outcome UUID and
   `InspectionPeriodSegment` owner identity, and reject duplicate or
   missing owners rather than inventing target IDs.
3. Compare two independent PostgreSQL read snapshots including row
   versions, timestamps, child and event counts; refuse stale owners
   and cases with unverifiable post-import changes.
4. Preserve original `B. bản` raw representation and review all ten
   complex cases; keep 17 early-minutes cases as review (including the
   prior-visit minutes case). Do not coerce these to a final-day scalar.
5. Propose an ordered source-segment repair only where the original
   visit sequence is proven, preserving all 12 multi-visit cases and
   guarding against duplicate ordinals and overlapping child writes.
   Missing child/version bundles must be escalated separately, not
   included as safe updates.
6. After separate explicit source and operator approval, require a
   verified database backup and rehearsed restore, an exact row-version
   and before-value compare-and-swap, bounded transactions, immutable
   before/after evidence, rollback plan, postflight parity and
   idempotent no-op second pass. Any failed owner/version or timeline
   witness must abort the affected transaction.
7. Until all prerequisites are met, maintain
   `historical_writes_authorized=0`; the V27 audit has no DML or
   changed apply authorization.


### V28 — prospective minutes mapping and chronology correction

The V27 VM receipt passed. ID 800 has source visits in descending calendar
order (2015 then 2013). Ordinal is preserved; chronology identifies the
latest visit by its end date. The expected corrected triple-equal split is
1016 last-day, 115 later, 10 during last visit, 1 prior visit, 6 before all.
These counts are predictions pending V28 qualification.

The prospective V1 importer uses a strict source-bound full-clause parser
for B. bản, independent of visit dates. Preserve raw source, materialize
ordered minutes records for fully parsed expressions, and project a scalar
only for a singleton. Mixed date separators are supported; prose, invalid
dates and partially parsed expressions remain raw-only. Existing outcome
replay validates scalar/raw and exact child sequence rather than backfilling
missing minutes children. Reset deletes minutes and period children before
their parent. No historical writer or reconciliation apply is authorized.
The audit V26/V27 scalar source comparison is intentionally unchanged for
baseline continuity; the new importer parser requires separate qualification.


### V29 — prospective replay containment and frozen source cohort

The V28 prospective minutes projection must be source-only and idempotent.
New regression checks cover complete two-occurrence replay, missing minutes
child fail-closed, missing inspection-period child fail-closed, and source
snapshot classification (1150 singleton, 6 repeatable, 3 raw-only,
384 absent, totaling 1543). A pre-existing outcome never gains source visit
segments or minutes children merely because the original snapshot is replayed.
Those are separate, not-yet-authorized historical correction operations.


### V30 — replay fault containment and source-complexity regression

Extend the prospective importer safety suite to prove that repeated reset imports
replace (rather than orphan) minutes and period child records, and pre-existing
outcome scalar drift is detected without a historical write. All six multi-date
B. bản examples plus three name-only raw cells are explicit positive/negative
fixtures. This does not authorize production import or historical reconciliation.


### V31 — direct historical source code proof (not a database writer receipt)

The historical importer commit
`198717de44119ac6d2dcce6911d54a99e7e53b27` includes
`inspected_on = parse_date(bbkt_reference) or parse_date(inspected_at)` and
`inspected_at = parse_dt(bbkt_reference) or parse_dt(inspected_at)`.
The older `80e9fb643b` baseline already prioritized the minutes date
for both the inspection outcome and the INSPECTION_EXECUTED event.

The subsequent `7ee6c29215` importer code uses the independent
inspection period parser instead. This proves a historical defective
writer *implementation* existed, and provides a plausible explanation for
the 1,148 matching inspection/minutes scalar projections on rehearsal.
It does not prove which executable, revision, or operator wrote any
specific persisted row, and does not authorize correction.

The V31 regression explicitly checks inspection and minutes before, after,
and on the last source visit day, plus missing visit source. It also
checks INSPECTION_EXECUTED event chronology, preventing the original
bbkt-over-inspected_at fallback from recurring in this event owner.


### V32 — complete private Case-level read-only source visit ledger

Build a full Case-level witness from the existing V31 read-only cohort
query rather than proposing another writer. The ledger preserves source
visit ordinal (including ID 800's descending calendar chronology), current
Case/Outcome owner IDs and updated-at versions, the observed scalar
projection, persisted child segments, independent-read admission labels,
lifecycle context and a reproducible SHA-256 over canonical JSON. A row
with a stable admission label is explicitly *not* a write authorization.
This report contains private Case dates and owner IDs: keep the JSON
on the rehearsal VM, mode 0600, and share only aggregate statistics,
counts and hashes. Current workbook or explicit source authorization,
fresh Case/Outcome evidence, independent verification, an authorized
transactional writer and rollback still remain mandatory before repair.
No DML, repair executable, migration or deployment is added.


### V33 — independent offline receipt gate (no database connection)

The V32 complete private per-Case ledger is independently verified by
`tools/qualify_legacy_period_review_ledger.py`. It recomputes canonical
SHA-256, validates 1424 unique ordered Case identities / 1437 source visit
segments, independently cross-checks admission and lifecycle cohort
aggregates, refuses existing historical visit children, asserts the
read-only rehearsal DB and frozen V1 source contract, checks no writer or
rollback writer exists and no source authorization was provided. It prints
only aggregate statuses and digests: owner UUIDs and dates remain exclusively
in the private audit JSON. Operators must pin the complete audit file SHA.
The qualifier cannot and does not authorize a historical repair.


### V34 — cross-owner date contamination triage in private ledger

Every source-period Case ledger row now records three independent, enum-only
date checks: B. bản source-versus-target date comparison; whether imported
inspected_on matches the separately stored minutes date; and the minutes
date's chronology relative to the source's actual visits. The offline
qualification recomputes histograms from *all* per-Case rows and compares
them with the auditor's independent V27 cohort totals. This distinguishes
a code-proven historic fallback mechanism from case-specific causation:
a date match remains diagnostic only, never proof that a given row was
written by the old importer, and never permits a historical write.


### V35 — qualified aggregate-only review triage

Only a V34-qualified private ledger can be processed by `tools/triage_legacy_period_review_ledger.py`. It builds mutually exclusive **review** buckets: multivisit sequence (12 cases), scalar and segment mismatch (1143), and scalar exact / missing segments (269). Their source-segment counts must total 1437. Each bucket includes non-identifying histograms for minutes/inspection-date alias, minutes chronology and lifecycle signals. No Case IDs, owner UUIDs or dates appear on stdout. Prioritization does not infer old-importer writer attribution or authorize correction. The tool neither opens a database connection nor writes to the database.


### V36 — privacy-fenced human review queue (no migration path)

The offline queue builder `tools/build_legacy_period_private_review_queue.py`
consumes only a qualified, SHA-pinned V34 private ledger. It produces an
exclusive 0600 file inside a private directory, containing all 1,424
Case-level records and 1,437 raw-source visits; displays ONLY aggregate
counts and a digest. Each row carries exactly the observed owner versions,
source visits, independent minutes chronology, review group and an
explicit `DO_NOT_MIGRATE` decision. All reviews start pending; approvals,
historical writer attribution and source authorization are never inferred.
This private queue is NOT a replacement for the previously established
human-review dossier, regulator source verification, rollback requirements,
or transactional writer authorization. No database connection, DML,
production deploy or repair script is added.


### V37 — immutable private review verification

`tools/verify_legacy_period_private_review_queue.py` checks both pinned
file SHA-256 values, private 0600 permissions, and an independently regenerated
full JSON queue against the previously-qualified V34 ledger. It refuses
modified reviewer conclusions, Case/Outcome ownership, source visit dates,
or authorization flags. This verification is NOT itself human approval;
an operator may never treat an edited V36 queue as a valid replacement
for the immutable initial review packet. Later human decisions belong in
a separate, explicitly validated successor register under established policy.


### V38 — private evidence input and output I/O fence

The V36/V37 offline pipeline uses one shared `private_historical_review_files`
implementation. Both the frozen private report and generated private queue
are opened through an owned, private directory file descriptor, rejecting
symlinks, nonregular files, wrong owner and group/other-readable inputs.
Each input is byte-SHA-pinned *after reading the opened descriptor*;
private output uses exclusive `O_EXCL` creation and mode `0600`.
No global Git configuration is changed. No database writes, network calls,
review authorizations or migration paths are added.


### V39 — bounded operator review templates (no adjudication)
`tools/prepare_legacy_period_review_batch.py` builds and verifies
non-overwriting private review templates of at most 60 Case records, selected
by V35 group and zero-based offset. Both V34 source ledger and V38 Case queue
must be byte-SHA pinned and independently verified against one another.
The template preserves legacy source ordinals, exact owner IDs, updated-at
timestamps and SHA-256 of each frozen queue row. Human evidence references,
reviewer, date, notes and conclusion remain empty. Every Case stays
`DO_NOT_MIGRATE`; verification rejects edits to this immutable template.
Human conclusions must be stored separately under a future distinct approval
schema and cannot be produced by this builder. No SQL, API, migration,
automatic adjudication or historical write path is added.


### V40 — whole-cohort batch scheduling without per-Case export
`tools/plan_legacy_period_review_batches.py` verifies the complete private
V34 report and immutable V38 queue and computes zero-based review group
windows (maximum 60 records). It reuses V39's exact source-pinned packet
builder to hash each planned batch, enforces full 1424-Case/1437-visit
coverage without overlap, and prints no Case IDs or exact dates. At size
60 the frozen V35 group totals yield 26 planned batches: 1 multivisit,
20 scalar-and-segments, and 5 segments-only. These are schedules for
human review, NOT approvals or migration instructions. Database writes remain 0.


### V41 — private append-only human-review successor register

`tools/manage_legacy_period_human_review_register.py` supports three
strictly offline operations: `init` empty register from a pinned V39
packet, `verify` existing private review register, and `append` a
new immutable successor (never overwrite a register). Each completed
review requires source-pinned Case/Outcome owner IDs, updated-at versions,
source row hash, named reviewer, valid review date, rationale, and at least
one structured primary-source reference. Supported conclusions additionally
require independent evidence of two different types including a minutes
or visit record. Duplicate Case reviews, unrecognized conclusion codes,
invalid evidence or any owner/source drift are rejected. Register and
successor are separate from the V38 immutable queue and V39 batch.
`SOURCE_VISITS_SUPPORTED` expresses only a human conclusion; it does NOT
authorize historical corrections, imports, or any database writes.
Data remain strictly private on VM and only aggregate receipts are printed.


### V42 — immutable human-review successor integrity

`tools/verify_legacy_period_human_review_successor.py` verifies the original
V34 report, V38 queue, V39 batch, and both predecessor and successor
registers with their independent file SHA-256 pins. Both registers must
pass V41 schema and evidence validation. Every predecessor entry must
remain byte-for-byte identical in the successor and at least one new
review must be added; dropping or rewriting earlier conclusions fails closed.
The operator's own evidence files must be reviewed separately; the tool
cannot attest their physical validity. No DB writes or migration authority.


### V43 — offline campaign-level human review progress and cross-batch ownership
`tools/manage_legacy_period_review_campaign.py` creates an initial
private campaign manifest and appends successor manifests of pinned
V39 batch/V41 register pairs. Each successor is exclusive, preserves the
previous campaign hash and requires proof of an additional batch, or V42
proof that a register for an existing window gained at least one immutable
human conclusion. Each registered window is verified against the 26-window
V40 schedule, the full V34 evidence report, and the V38 frozen Case queue.
The independent validator rejects duplicate windows, duplicate legacy IDs,
Case IDs, or Outcome IDs across batches, altered source hashes and untrusted
registers. Progress receipts contain only batch and review counts; no Case
IDs, dates or individual reviewer conclusions. Neither register progress
nor source-supported conclusions authorize restoration or migration.


### V44 — independent campaign predecessor/successor qualification

The new `verify-transition` operation in
`tools/manage_legacy_period_review_campaign.py` accepts a SHA-pinned
predecessor manifest and SHA-pinned successor manifest under the same
private directory, together with the frozen source report and review queue.
It validates both manifests independently, requires the exact predecessor
digest, proves the previous set of registered windows was not reduced,
identifies exactly **one** newly registered or advanced window, and
reconstructs the *only* permitted successor using the original V43
`next_campaign` owner and V42 immutable register-successor proof.
A full canonical-byte comparison prevents hidden changes to the other
25 windows, source pointers, approvals or manifest metadata. The output
is aggregate-only, contains no Case IDs and always reports
`historical_writes_authorized=0`.

Example usage (all paths and hashes must be independently supplied from
the private VM; do not print the underlying manifest contents):

```bash
/opt/gxp/current-venv/bin/python -m tools.manage_legacy_period_review_campaign \
  --operation verify-transition \
  --source-report "$PRIVATE_DIR/source-report.json" \
  --expected-report-sha256 "$SOURCE_REPORT_SHA256" \
  --private-queue "$PRIVATE_DIR/queue.json" \
  --expected-queue-sha256 "$QUEUE_SHA256" \
  --private-dir "$PRIVATE_DIR" \
  --predecessor-campaign "$PRIVATE_DIR/campaign-predecessor.json" \
  --expected-predecessor-campaign-sha256 "$PREDECESSOR_SHA256" \
  --campaign "$PRIVATE_DIR/campaign-successor.json" \
  --expected-campaign-sha256 "$SUCCESSOR_SHA256"
```

**Limit:** a valid predecessor/successor pair does not prove the predecessor
is the globally latest head. A separate operator-controlled, serialized
current-head ledger or mutually exclusive review handoff is still required
before parallel reviewer updates are accepted as authoritative. Do not
use a stale campaign manifest to advance an operational head. The tool
does not validate external primary evidence, approve any Case, change
the DB, install a repair writer or permit migration.


### V45 — serialized private campaign head with CAS

`tools/publish_legacy_period_campaign_head.py` provides optional
cooperating-operator serialization for a **single, explicitly initialized**
current campaign head. It locks a privately owned 0600 lock file with
`flock`, checks that the recorded head matches the exact predecessor
filename and byte SHA-256, independently verifies the V44 one-window
transition, and atomically replaces only the private pointer file using
`os.replace` and directory `fsync`. Manifests and human conclusions
remain immutable. A concurrent stale writer fails closed instead of
silently publishing a competing successor. The private directory must
be owner-only and all referenced JSON files independently SHA-pinned.

Initial publication requires an **empty V43 campaign manifest** and
no existing pointer. Before adopting this workflow, the operator must
verify any existing V43/V44 work, explicitly determine the authoritative
current head, and reconcile its chain; the tool will not automatically
claim a nonempty V43 manifest as an initial head. Historical work must
never be dropped merely to initialize a new pointer. A pointer write
is metadata-only; `migration_authorized=False`,
`historical_writes_authorized=0`, and zero DB writes remain mandatory.

This serializes only operators using the V45 publisher on the same
private filesystem. It does not protect against manually overwriting
the pointer, remote writers, failure of the underlying filesystem's
locking semantics, or a crashed process with an uncommitted human
review. Treat any unclaimed offline successor as a draft until its
head publication succeeds. Do not use this tool for production data repair.


### V46–V47 — provenance chain attestation before current-head adoption

V46 `tools/verify_legacy_period_campaign_chain.py` independently
validates an ordered, private SHA-pinned manifest chain, starting at
the immutable empty genesis, without publishing a head or connecting to a
database. It rejects skipped/rewritten predecessor links, cycles or
duplicate manifests, and requires exactly one permitted V44 batch or
register advance per hop. Private files must have owner-only permissions.
Only aggregate counts and cryptographic digests are returned.

V47 adds **explicit adoption** for campaigns already progressed before
V45's serialized head publisher existed. The operator must supply the
private chain filename and pinned file SHA, and choose the last manifest
in that chain as successor. With no current pointer and no predecessor
arguments, V45 verifies the *entire* V46 chain under its exclusive lock
before publishing the pointer atomically. An unverified nonempty manifest
remains forbidden as an initial head. A second adoption, altered
source/evidence, stale pointer, or mismatched chain tip fails closed.
Adoption does not increase the number of reviewed Cases, validate the
truth of a human conclusion, or authorize restoration.

Example command after separately attesting a real chain (never commit
the chain or private JSON to the repository):

```bash
/opt/gxp/current-venv/bin/python -m tools.publish_legacy_period_campaign_head \
  --private-dir "$PRIVATE_DIR" \
  --source-report "$PRIVATE_DIR/source-report.json" \
  --expected-report-sha256 "$SOURCE_REPORT_SHA256" \
  --private-queue "$PRIVATE_DIR/queue.json" \
  --expected-queue-sha256 "$QUEUE_SHA256" \
  --successor-filename "$CURRENT_CAMPAIGN_FILENAME" \
  --successor-file-sha256 "$CURRENT_CAMPAIGN_SHA256" \
  --adoption-chain-filename "$ATTESTED_CHAIN_FILENAME" \
  --adoption-chain-sha256 "$ATTESTED_CHAIN_SHA256"
```

**Do not run this command against the real VM campaign until a qualified
full chain has been privately assembled, checked against the operator's
latest campaign head, and separately approved for metadata adoption.**
Such adoption is not a historical data migration. No historical writer
is implemented and `historical_writes_authorized=0`.


### V48 — single-CAS bulk registration of the remaining 25 review windows

`tools/register_legacy_period_bulk_campaign.py` reuses V39 batch creation,
V41 empty registers, V43 immutable campaign steps, V46 full-chain
verification and the V45 filesystem lock/current-head pointer. It never
generates reviewer conclusions, writes to PostgreSQL, changes persisted visit
segments or authorizes historical migration.

Both modes require independently pinned source report, private review queue,
V47 chain-file and current-head predecessor, plus an exact
`--expected-new-windows 25`. The operator must use the V47-established
head (one registered 12-Case window, zero human-reviewed Cases); stale
predecessors or a changed plan fail closed. The tool verifies the existing
attested chain, generates all remaining immutable 60-or-fewer-Case batch
packets and empty review registers, validates each one-window transition,
then verifies the **complete resulting chain** and checks that the total is
26 registered windows, 1,424 registered Cases and the unchanged number of
reviewed Cases.

`--operation verify-only` validates all generated objects entirely in memory,
does not create new batch, register or campaign files and does not publish a
head. It does acquire the existing private lock. `--operation publish`
holds the same lock continuously from CAS through validation, writes
immutably named private files and fsyncs their directory, then atomically
replaces the current-head pointer only once. If publication fails before
that final step, generated files are unreferenced artifacts, not approved
progress. A subsequent exact retry may reuse byte-identical files; altered
filenames or contents are rejected. On successful publish, a new V46 chain
file and a current-head pointer identify the entire 26-window sequence.

Example **read-only preflight** (substitute independently checked private
paths and pins; do not publish before its qualification):

```bash
python -m tools.register_legacy_period_bulk_campaign \
  --operation verify-only \
  --private-dir "$PRIVATE_DIR" \
  --source-report "$PRIVATE_DIR/ledger-aYeKwtzw.json" \
  --expected-report-sha256 fc14e2b11240d241b23fbd98fb0b28b3ff2e72601f92737c100b92346a2fb561 \
  --private-queue "$PRIVATE_DIR/review-v38-9f2005f3d4bd-20261208T071040Z-1757372.json" \
  --expected-queue-sha256 e6da871ca6b1869c26249ec079684d3023d80f60bf18c916563afe8353a6206c \
  --expected-head-filename review-v43-attached-20261208T080547Z-1758120.json \
  --expected-head-sha256 5e6d2f2b60f551783f6d7047e4d4b1bc9e2182cc7ca56f13b5d580e201aa2fe1 \
  --existing-chain-filename review-v47-chain-0eba615a005d66af.json \
  --existing-chain-sha256 2827875d6d53c932afef3d751df082e0a9dafc3df33b160e5b2d72dfc2340f70 \
  --expected-new-windows 25
```

Only after the full preflight and independent VM regression gates PASS
may the operator choose `--operation publish` instead; this creates
private campaign metadata. Neither operation creates a human review
decision or data-repair authorization. V48 readiness is separate from
review of the 1,424 Case source evidence and any future migration.


### V49 — reviewer handoff index (no automatic review)

`tools/prepare_legacy_period_reviewer_handoff.py` reads the V48
fully registered current-head and its pinned full-chain proof. It verifies
all 26 batch/register pairs and emits a private, deterministic work index:
review group/priority, batch offset and size, source segment count,
completed/pending human reviews, and pinned filenames/digests. It deliberately
excludes Case IDs, inspection dates, reviewer identities and conclusions from
the aggregate stdout receipt. The private V39 batch packet itself still
contains the Case-level worksheet and mandatory source-evidence checklist.

Human reviewers must independently inspect the primary inspection decisions,
inspection minutes, visit records and amendments. `Ngày K.tra` (inspection
visit dates) and `B. bản` (minutes date) must remain distinct. V41 append
requires a named reviewer, evidence references/locations, rationale and a
conclusion for each Case, with stronger independent source evidence for
positive conclusions; V42 ensures earlier signed reviews are not rewritten.
V43/V44/V45 subsequently attach the new immutable register and safely
advance exactly one window. Neither a prepared handoff nor registered Case
constitutes review, approval or authorization to restore historical dates.

Run `--operation plan` before creating an output; it does not write an
index or change the current-head. `--operation write` requires an explicit
new `--handoff-filename` within the owner-only private directory; it creates
the index exclusively and never overwrites an earlier version.
`--operation verify` requires the exact name and byte SHA of a previously
written index and compares it to a newly regenerated proof. All modes refuse
stale source/queue/chain/head pins. Output remains aggregate-only.

For the attested V48 state, supply the source and queue pins already recorded
in the V48 section, and the full-chain file
`v48-chain-40f67d2bbf3cd49fe33ec58544e8ba83.json` with raw file SHA
`40f67d2bbf3cd49fe33ec58544e8ba837efa274bdad686872320d0db51099283`.
The expected final manifest raw SHA is
`4fd36724142c482ad889a4131fae97c7ab56b794cece2020cf63d3786220186f`.
Always recheck the head rather than assuming these pins remain current.


### V50 — first real human-review transition (no automatic adjudication)

`tools/advance_legacy_period_review_case.py` accepts only an already
human-authored **private, byte-SHA-pinned V41 additions file**. There is no
command to fabricate reviewer conclusions, invent dates/evidence, or approve
historical restoration. A reviewer must consult actual primary records and
provide each V41 entry's owner pins, source-row SHA, reviewer reference,
reviewed date, rationale, conclusion and evidence locations. Keep source
`Ngày K.tra` distinct from `B. bản` and preserve disagreement as
`CONTRADICTORY_EVIDENCE` or `INSUFFICIENT_EVIDENCE` where warranted.

A V50 invocation must pin the current-head filename/byte hash, full
V46/V48 chain-file name/hash, current V49 handoff name/hash, additions file
name/hash, and the review group/offset for **one** registered window.
It independently verifies the entire old chain and current handoff, applies
V41 append-only validation, uses V42 to protect prior human conclusions,
reconstructs exactly one V44 `REGISTER_ADVANCED` transition, and verifies
the entire extended chain. All these proofs complete **before** private
metadata is written.

`--operation verify-only` performs validation and returns aggregate-only
progress with no generated files and no current-head update.
`--operation publish` creates only immutable register/manifest/chain
evidence, fsyncs the private directory, checks the expected current head
inside the existing V45 flock, then atomically commits one current-head
pointer. A stale head or altered historical review fails closed.
After a successful publication, the old V49 handoff is *stale*: generate
and independently verify a new V49 handoff against the new full chain
before another V50 transition. Never rerun `publish` against the old head.

There is no database connection, no Case/date migration writer and no
historical write authorization. Publishing a reviewer conclusion is
**not** approval to repair an InspectionOutcome. On the current
production-like rehearsal evidence, zero Cases are reviewed so far;
do not construct example additions from the synthetic regression fixtures
or use synthetic review conclusions as genuine evidence.


### V51 — private pending-Case research worklist

`tools/prepare_legacy_period_pending_worklist.py` produces a
**private-only**, per-window pending-worklist based exclusively on the V49
attested handoff and V48 current-head. Only the original V39 packet's frozen
Case/Outcome owner pins, source row SHA, number of visits and required
evidence checklist are included. The worklist deliberately sets
`evidence_collected=false` and `reviewer_conclusion=null` for every
pending item. It does not infer outcomes or fabricate evidence locations.

Modes: `plan` yields aggregate-only statistics without storing any Cases;
`write` requires a new owner-only private `--worklist-filename` and uses
exclusive creation; `verify` checks a byte-pinned saved worklist. Always
provide pinned source/queue, V48 chain, V49 handoff, review group and batch
offset. Do not print, upload or commit a worklist; it contains private
Case/Outcome identifiers. A later V50 review advancement invalidates the old
worklist and requires re-planning against a newly verified V49 handoff.

No file created by V51 is a V41 additions file. Actual reviewer decisions
and evidence references must enter V41 separately, then pass V50 verification.
There are no PostgreSQL writes or historical source changes.


### V52 — evidence-capture template (NOT a review conclusion)

`tools/prepare_legacy_period_evidence_intake.py` prepares an immutable,
private-only *blank reviewer intake* from a byte-SHA pinned V51 worklist.
The caller must also pin the expected **canonical** worklist SHA and current
campaign-head SHA. Each private Case row retains immutable owner/source pins
and a primary evidence checklist, with intentionally empty reviewer name,
date, conclusion, rationale and evidence. Both the independent minutes-date
check and evidence ownership check start false. The template schema is NOT
V41 additions, is explicitly unreviewed and cannot be published using V50.

`--operation plan` produces only aggregate counts/hashes; `write` creates
a new owner-only, no-overwrite private file; `verify` compares an independently
generated blank template to a byte-pinned saved copy. Do not upload these
templates: Case/Outcome identifiers are private. No reviewer decisions are
inferred from legacy dates. A human must separately prepare fully supported
V41 additions after checking the actual source documents, then run V50
`verify-only` before any V50 metadata publication.


### V53 — hand-authored reviewer intake -> V41 additions (manual gate)

`tools/prepare_legacy_period_human_intake_additions.py` is an offline
adapter that can accept a NEW private, manually completed copy of the
**blank V52 template**, validate unchanged Case/Outcome owner references,
and produce actual V41 additions only when the named human reviewer has
entered their date, conclusion, rationale and primary document evidence.
It requires explicit truthful attestations that the documents belong to
the correct inspection/Case and that `Ngày K.tra` was checked separately
from `B. bản`. If the reviewed row is incomplete, fails evidence rules,
or changes a source pin, the entire file fails without publication.

A partial review is permitted: leave unreviewed rows **identical to the
original V52 blank template** and fill only reviewed Case rows. Other
V52 header fields remain unchanged. The original blank file stays
immutable; reviewer-completed copies are new owner-only private files.
`verify-only` does not write anything; `write` exclusively creates a
private V41 additions file, but NEVER publishes a register/current-head.
The output can be submitted to V50 `verify-only`; V50 `publish` is a
separate operator decision after documented source-review signoff.

Human responsibility remains essential: these checks enforce format and
attestation but cannot determine whether a cited document actually exists
or supports the conclusion. No conclusions or evidence are invented.

V53 additionally requires the pinned **full V48/V50 chain** and
**V49 handoff**, and independently re-runs V51 worklist verification
against the frozen source/queue and current-head. A byte-pinned but
counterfeit or outdated worklist is not accepted. Operators must pin both
the raw-file SHA and canonical worklist SHA.


### V54 — V53 stale-head race hardening

The V53 converter now uses the exact V45/V50 `campaign-current-head.lock`
exclusive flock through *all* input reads, provenance checks, V41 validation,
and optional immutable additions-file creation. Before leaving the locked
section the current head is re-read and compared with the pinned head.
A competing cooperating head publisher cannot advance between validation
and write; stale/changed pointers fail closed. The private output is still
**not** a campaign register or head publication. A non-cooperating writer
is outside the flock guarantee. No additional reviewer conclusions, source
modifications, SQL operations, or authorization to migrate are created.


### V55 — resume worklist after a genuine V50 review

V52 no longer requires `reviewed_count=0` when preparing a blank
intake. After a genuine V50 register/head advancement, V49/V51 can
regenerate a fully pinned **remaining-pending** worklist containing a
nonzero reviewed count. V52 now creates a blank intake for those remaining
Cases only, retaining the 60-Case batch bound. This avoids blocking the
second and later reviewer iterations. Prior V52 zero-review file bytes and
canonical hashes are unchanged; the existing V52 artifact is not rewritten.
V53 continues to require independently reverified V51 provenance against
the current chain/head, so a counterfeit reviewed count has no authority.


### V56 — real-source chronology reconnaissance, not reviewer adjudication

`tools/inspect_legacy_multivisit_evidence_gaps.py` is a **read-only**,
SHA-pinned 12-Case/25-visit calendar diagnostic. It verifies the frozen
queue, V48 chain, V49 handoff and V51/V52 artifacts before emitting a
de-identified `MV-01`–`MV-12` per-Case timeline with source visit
ordinals, frozen visit start/end days, extracted ISO dates from the
previously observed scalar/minutes fields, chronology status codes and
overlap/gap flags. It does not print private Case/Outcome/site IDs, names
or document free text. It is a *lead sheet* for locating actual signed
inspection decisions, travel/visit records, inspection minutes and
amendments.

**Important:** the frozen V1 snapshot explicitly says
`source_workbook_compared=false`. V56 cannot prove the actual field
visit dates, authoritatively link the documents or create human review
conclusions, even when its date strings are internally consistent. Every
Case remains `NOT_DONE_CURRENT_WORKBOOK_AND_PRIMARY_DOCUMENTS` until a
human reviews genuine primary records. A reviewer must examine both
`Ngày K.tra` and `B. bản` separately; no database or head writes.


### V57 — correct reversed source-ordinal chronology classification

Actual V56 VM reconnaissance for the 12-Case/25-segment source identified
**MV-05**, where ordinal 1 is **2015-09-03** but ordinal 2 is
**2013-12-13**. The previous calendar classifier mistakenly labelled
this `VISIT_DATE_RANGES_OVERLAP_OR_TOUCH`. V57 separates three
non-adjudicating review signals:
`VISIT_ORDINAL_REVERSED_CHRONOLOGY` when a later ordinal begins earlier
than the preceding ordinal; `VISIT_DATE_RANGES_OVERLAP` when chronological
inclusive intervals overlap; and `INTER_VISIT_GAP` when there are one or
more whole unvisited days between sequential intervals. Consecutive days
are not flagged. The order, dates, signed decisions, minutes, and Case data
are never automatically repaired, re-ordered or approved.

The previous V56 result was a valid *data-provenance and read-only
qualification*, but its MV-05 calendar flag is superseded. On the
unmodified frozen source, the new expected aggregate is **11 gap Cases,
1 reversed-ordinal Case, 0 genuine overlap Cases**; this expected
aggregation must be independently replayed on VM before qualification.
The six cases with no ISO minutes date remain pending documentary review.


### V58 — Workbook-led original minutes text evidence, read-only

The original operator-supplied `Danh sách Kiểm tra GPs.xlsb` was
examined alongside `GPs.xlam` and `GXP-VBA code.zip`, entirely outside
GitHub. Source `db.ktra` has distinct `Ngày K.tra` and `B. bản`
columns. Six originally reported `MINUTES_DATE_NOT_RECORDED` cases
(MV-01, MV-06, MV-08–MV-11) actually contain multiple **explicit**
minutes-date values formatted as `dd-mm-yyyy`, `dd/mm/yyyy`, and
separated by semicolon, `&`, or `và`; V56/V57 only found ISO dates.
The historical chronology label reflects the earlier ISO-only
representation and **must not be read as proof of missing minutes**.

V58 introduces a conservative, separately named text-evidence reader:
`tools/legacy_minutes_text_evidence.py`. It recognizes complete
explicit dates only, keeps workbook order, labels text multi-date versus
single date versus present-but-unparseable, and never converts an
unparseable range into a fabricated date. The V56/V57 read-only
diagnostic reports the additional `minutes_source_*` fields and
aggregate parse counts without changing its frozen chronology source
codes. Synthetic tests use representative date *grammars*, not private
Case/Outcome identifiers or full workbook rows. The workbook files
and their content are NOT committed.

This improvement does **not** authenticate scanned minutes, determine
document ownership, re-order inspection segments, update Case/Outcome
periods or grant historical write authorization. Real private V48–V52
qualification remains a separate VM replay gate.


### V58 parser-owner consolidation

A second code inspection confirmed that the production prospective-import
owner already implements `parse_source_minutes` in
`backend.app.domain.inspection_minutes_source`. The V58 audit classifier
was refactored to **reuse that exact parser** instead of creating a competing
DMY grammar. Its classification adds only source-cell presence and parse
status; parse failures preserve raw evidence without guessing. Shared-owner
parity regression checks every reported parsed date. Newline-separated
multiple dates remain unresolved under the current owner grammar; this
change deliberately does not broaden production imports under cover of
an audit-only source investigation.


## V61–V63 — Provenance of source minutes and missing canonical Cases (read-only)

Operator V61B qualification on `gxp-web-prod` verified the frozen snapshot SHA
`b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`
and rehearsal database/revision fences. Of 1,543 `db.ktra` rows,
1,533 had a source ID; 1,496 of those had canonical Case/Outcome data:
1,156 parsed-source cases with preserved child sequences, 105 with
source/canonical minutes empty, and 235 with unparsed raw strings preserved.
1,162 child minutes records were compared. There were 37 source IDs without
a canonical Case. Database writes: 0; historical writes authorized: 0.
This does **not** authenticate signed inspection minutes or finalize human review.

V62 now distinguishes missing sentinels from genuinely unparsed text. Frozen
source counts by ID-bearing record: 1,150 single-date, 6 multi-date, 142 empty,
232 missing sentinels (`-`), 3 unresolved text cells. Those 235 former
`UNPARSED` entries must not be advertised as 235 broken date parsers.

V63 independently compares `db.ktra.ID CƠ SỞ` to `db.cso.ID` in the
frozen snapshot. Exactly 1,496 ID-bearing inspection rows have a site FK
present in the V1 site table; all remaining 37 have a **blank** source site FK.
No source ID-bearing row has a nonempty FK absent from V1 `db.cso`.
The additional `ID CƠ SỞ 2`, dossier code, inspection type, visit date and
minutes fields are also blank in all 37. Twenty-seven have no other
non-metadata, non-ID populated fields; ten retain limited legacy tracking
fields (`Idx CC`, `Idx CC cũ`, `Hạn CC cũ` or `Kiểm tra chậm`).
No site linkage can be manufactured from that evidence.

This is consistent with the importer owner
`backend/app/domain/phase2_import.py`: an unresolved `site_id` is recorded
as `missing_site_fk` and the `db.ktra` row is skipped. The V63 cohort report
adds `source_site_fk_classes` and
`canonical_missing_by_source_site_fk`, but does not rewrite immutable
V34–V58 receipts. The equivalence of these sets is a source/target
comparison, **not** an assertion about which historical importer executable
created the current database. Unmapped source stubs are not permission to
create Cases, backfill site IDs or apply the frozen snapshot.

Release invariants remain: no database writes, no historical repairs,
no migration authority, no auto-generated human reviews, and no merger
or deployment of Draft PR #755.


## V64 — Six independent business facts (qualification pending)

A new bounded tool, `tools/audit_legacy_business_facts_readonly.py`, compares
exactly the 1,496 source records with valid `db.ktra.ID CƠ SỞ` from the
frozen V1 snapshot against canonical rehearsal. Source and target owners:

| Source V1 | Canonical owner | Comparison |
| --- | --- | --- |
| `Ngày nộp` | `case_application.submitted_on` | Date as parsed by importer |
| `Ngày thẩm định` | `case_assessment.assessed_on` | Date as parsed by importer |
| `Kết quả` | `case_assessment.assessment_result` | Strict source text |
| `Ngày K.tra` | `inspection_outcome.inspection_period_state`, `inspection_period_segment`, singleton scalar | Exact source-owned ordered visits |
| `Q. định` | `inspection_outcome.decision_reference` | Legacy reference text, **not** `inspection_plan` issuance authority |
| `Đ. giá` | `inspection_outcome.outcome_result` | Strict source text, not the assessment result |

Every source record receives exactly one classification per field, including
missing canonical child-owner and non-parseable source-date classes. A
post-import canonical difference is marked `*_REVIEW`, not automatically
classified as importer loss. No live VBA binding, signed primary document or
post-import edit history has been independently adjudicated. The diagnostic
uses an exact rehearsal URL/user, Alembic revision, read-only repeatable-read
transaction, bounded scans and aggregate output only. No historical data
writes or merges/deploys are authorized.


## V66 — Auditor provenance safeguards (2026-12-09)

- V65 pinned baseline: 1,496 canonical Case, 764 `assessment_result` source values equal an **alternate** `outcome_result` while the target assessment owner is empty; this is a historical wrong-owner **candidate**, not permission to write or a conclusion about subsequent valid edits.
- The 1,424 source-known visits with null canonical `inspection_period_state` require separate **unmaterialized review** classification when canonical scalar dates **and** child segments are absent. A parsed source is not a validated human review; partial/mismatching children remain distinct mismatch classifications.
- One Case may own multiple inspection decisions. A direct `inspection_plan` JOIN previously risked multiplying rows and causing an artificial `CANONICAL_CASE_DUPLICATE`. V66 aggregates distinct plan references within a lateral subquery, compares membership for provenance only, and does **not** infer issued status, choose a latest decision, or change `inspection_outcome.decision_reference`.
- V65 also found 1,220 source-present/target-empty decision references; the source reference is not automatically an issued inspection-plan decision. The 370 `outcome_result`/alternate `final_evaluation` coincidences likewise cannot be added to mismatch counts or treated as owner equivalence.
- V66 is an **auditor-only** correction; it neither remaps historical PostgreSQL rows nor materializes visit segments. Any data-fix proposal requires independent source-version, edit-provenance and signed-document evidence.
- This cohort remains sensitive: no case IDs, source strings or private review evidence are exported to CI. No database writes, historical writes, release changes, merge or deploy authorized.

**Verification needed:** run candidate-scoped regression, independently verify the current PostgreSQL schema and query plan on an isolated read-only connection, then replay V66 once against the pinned V1 snapshot. Do not claim changed aggregate counts before that replay.

### V66 direct legacy VBA control-flow cross-check (local operator attachment)

The separately supplied `GXP-VBA code(2).zip` was inspected locally (no upload of the workbook, extracted case records or binary forms to the PR). The exported `RecordForm.frm` declares `ColDB_NgayKtra = 13` (1-based range column) and reads the inspection period through `Rg3.Cells(1, ColDB_NgayKtra)`, applying `StartDateS`, `EndDateS` and a second-pass `StartDateS(iVal, 2) / EndDateS(iVal, 2)`. This is direct VBA evidence that the form distinguishes more than one date span; it is **not** evidence that canonical children were materialized or validated.

For the inspection decision display, `RecordForm.frm` reads `Rg3.Cells(1, ColDB_NgayKtra + 1)`, then splits the raw text on its first and last space (or line break), assigning separately to `QDKT` and `NgayQDKT`. That is a **presentation extraction heuristic**, not a reliable source of issued-decision cardinality or independent proof of a formally signed document. Keep original decision text intact for read-only provenance comparison; never use this VBA display split to create one or more official `inspection_plan` decisions.

The VBA attachment uses legacy character encoding and the workbook is a binary `.xlsb`. The above source-code checks therefore do not establish that its current cell contents are byte-equivalent to the frozen V1 snapshot. Source-version equivalence and edit history remain unproven.

### V66 provenance correction: application dossier reference is a circular comparator

Inspection of `backend/app/domain/phase2_import.py` confirms the prospective importer initializes `case_application.dossier_reference` from `row.get("decision_reference")`, the exact same legacy `db.ktra.Q. định` source used for `inspection_outcome.decision_reference`. Matching these two canonical columns therefore provides **no independent source validation** and must not appear in `source_equals_alternate_canonical_owner.decision_reference`. The auditor now excludes that comparator while retaining source-vs-target classification and independently recording optional inspection-plan reference membership. This does **not** change the importer or authorize any historical remapping; dossier semantics must be resolved separately with original worksheet/form contract and post-import provenance.


## V67 — Correct classification of legacy inspection-period storage after V66 VM replay

V66 read-only replay on `gxp-web-prod`, pinned at `f20be9ab265b2e2cd4eaa1a9ccdec01f29bea911`, reported 1,496 cases, 1,424 source KNOWN visits, 1,496 NULL canonical `inspection_period_state`, and `VISIT_CANONICAL_UNMATERIALIZED_REVIEW=7` versus `VISIT_SEGMENT_COUNT_DIFFERENT=1417`. The prior `classify_visits` branch labeled absent child segments as a count mismatch **when canonical legacy scalar dates were present**; it did not distinguish source-vs-storage shape from actual inconsistent child records. These counts are diagnostic and do not prove that 1,417 child rows exist or are wrong.

V67 splits the absent-child case into `VISIT_LEGACY_SCALAR_ONLY_REVIEW` (at least one legacy scalar date retained, no child rows, canonical state NULL) and `VISIT_CANONICAL_UNMATERIALIZED_REVIEW` (neither scalar nor child rows; canonical state NULL). In the presence of a non-NULL state without child records, it reports `VISIT_SEGMENTS_MISSING_WITH_SCALAR_REVIEW` or `VISIT_SEGMENTS_MISSING_REVIEW` instead of accepting a scalar as proof of children. True count/content mismatches remain separate for **actual child rows**. V67 adds `visit_storage_shape_counts` (both scalars, partial scalar, no scalar, or segments present) and checks that this aggregate covers all source-known cases. No Case IDs, dates, reference strings or private source data are exported.

**Not yet established:** the V67 rerun may show a scalar-only cohort of 1,417 but no specific V67 aggregate may be claimed until a fresh pinned read-only replay. Zero database writes and no historical migration remain mandatory. Do not treat the 1,424 registered human-review cases as completed reviews or materialize periods automatically.


## V68 — Compare preserved scalar dates with source-proven visit periods (read-only)

The V67 VM qualification on 2026-12-09 is **PASS** (candidate `355531974174429dc22b10e8e50674b948ece605`): 1,496 Case checked, 1,424 source-known visit periods and **zero canonical child segments** for these cases. Specifically, 269 have both `inspected_on` and `inspected_to_on`, 1,148 have one of those columns, and 7 have neither; all 1,496 have NULL `inspection_period_state`. These are observed *storage shapes*, not proof of visit loss or authorization to insert `inspection_period_segment` rows. 764 assessment-result wrong-owner candidates, 1,220 empty decision targets and 370 alternate final-evaluation coincidences remain unchanged.

V68 introduces an independent, aggregate-only **source-versus-scalar** diagnostic for the 1,424 source-known visits:
- For single-period sources, compare the existing start/end independently with the complete parsed source segment: `SINGLE_BOTH_EXACT`, `SINGLE_START_ONLY_EXACT`, `SINGLE_END_ONLY_EXACT`, or distinct mismatch-review classifications.
- If the source has multiple noncontiguous periods, classify any surviving scalar as `MULTI_SOURCE_SCALAR_AMBIGUOUS_REVIEW`: matching one date does not reconstruct all visits.
- No scalar becomes `NO_SCALARS`; malformed target date values remain an explicit review class; actual child-segment presence is recorded separately.
- Ensure sum of source-versus-scalar categories equals the 1,424 known-source cohort; emit only aggregate counts, never raw source strings or Case IDs.

The output `visit_scalar_source_comparison_counts` is **diagnostic evidence only**. It does not convert an unreviewed ledger item to human-approved state, authorize historical updates, or infer that missing scalar end dates must be filled with start dates. Any migration proposal must additionally establish source-version equivalence, actual post-import edit provenance, exact destination owner and a reviewed idempotent migration plan. Retain read-only transaction and active-release controls.

**Qualification status:** V67 VM PASS; V68 pending exact-HEAD CI and a single source-pinned VM read-only replay. Do not report V68 category counts before executing that replay.


## V69 — Source-versus-scalar discrepancy triage (2026-12-09)

V68 pinned read-only replay of the 1,424 source-known cases passed with these mutually exclusive source/scalar outcomes:
- 269 `SINGLE_BOTH_EXACT`
- 250 `SINGLE_START_ONLY_EXACT`
- 892 `SINGLE_START_ONLY_DIFFERENT_REVIEW`
- 6 `MULTI_SOURCE_SCALAR_AMBIGUOUS_REVIEW`
- 7 `NO_SCALARS`.

The 892 mismatched source-singleton / target-start-only records are **not** interpreted as historical corruption until the edit provenance and import generation are demonstrated. V69 introduces an aggregate-only mismatch analysis classifying whether the target scalar equals the source end, appears day/month transposed, or falls before/after the source start in coarse day bands (1–7, 8–31, 32–366, greater than 366). It cross-tabs those categories with source single-day/single-range grammar and fails closed unless the diagnostics exactly cover all source-versus-scalar mismatch rows. No original dates, source strings, Case IDs, per-row deltas or private evidence are printed.

The frozen `49f49d6416f58e0fad1142c26962368f5e1931de` importer already uses `parse_legacy_inspection_periods` and maps the first and last date of a single segment to scalar columns for prospective imports. This demonstrates **what that code would do**, not what the active rehearsal PostgreSQL's older historical migration actually executed or whether any operator changed those columns later. An older importer or manual edit remains possible; treat the 892 as a provenance investigation cohort.

V69 changes only the read-only audit, synthetic positive/negative regressions and this documentation. It does not modify the importer, approval workflow, history, review register or PostgreSQL. V68 was PASS read-only; V69 classification counts remain **unverified pending exact-head CI and VM replay**.


## V70 — V69 VM PASS, date-end projection and assessment-owner overlap

V69 read-only qualification, pinned to `47de2532f5afaeeae178c6f6df0a36dba6df89ac`, passed (1,496 Case; no DB writes; release unchanged). Of the 892 singleton-source / start-only canonical date discrepancies, **772** have `inspection_outcome.inspected_on` equal to the **source segment's end date** (`SINGLE_RANGE_EQUALS_SOURCE_END`). The remaining **120** are distributed across BEFORE/AFTER coarse delta bands (39 single-day, 81 single-range). This is a strong common-pattern signal, not direct proof of a specific historical writer or approval to correct records. The cohorts 269 both-date exact, 250 start-only exact, 6 multi-visit ambiguous and 7 no scalar remain as in V68.

Original exported VBA source `GXP-VBA code(2).zip` was inspected locally without copying it or private rows to GitHub: `Module1.bas` defines separate `StartDate` and `EndDate` functions using the first and last date clauses, respectively. `RecordForm.frm` reads the inspection period from `Rg3.Cells(1, ColDB_NgayKtra)` and calls `StartDateS(iVal)` and `EndDateS(iVal)` separately for display. Thus VBA makes the start/end distinction explicit, but the excerpt does not prove that canonical `inspected_on` was populated by either function, or that there were no post-import edits. Neither file has been modified.

V70 also adds `assessment_misplacement_outcome_overlap`: an aggregate cross-tab, **restricted** to source-present `db.ktra.Kết quả` / target-empty `case_assessment.assessment_result` records where the alternate `inspection_outcome.outcome_result` happens to equal that source value. Each such record is then classified by its own `db.ktra.Đ. giá` versus `inspection_outcome.outcome_result` comparison. This quantifies whether the 764 wrong-owner candidates overlap the 971 outcome-text differences, 110 empty-source/target-present reviews, or any exact owner matches, **without counting 764 again as additional cases**. A cardinality fence requires the cross-tab to cover the alternate-owner coincidence cohort. A coincidence remains a diagnosis, not an authorized owner mapping.

No historical data writes, private record export, decision synthesis, automatic segment materialization, human-review completion, PR merge or deploy is authorized. V70 counts require an exact-head CI and read-only VM replay.


## V71 — Cross-cohort historical importer fingerprints, no data correction

V70 VM replay pinned at `80fed2d136f84b303a4655b178322568eb6d42f0` passed: 1,496 Case read-only, 0 database writes, 0 authorized historical writes, active release unchanged. The 764 source-assessment / alternate-outcome coincidences split into `TEXT_DIFFERENT_REVIEW=568`, `SOURCE_EMPTY_TARGET_PRESENT_REVIEW=106`, and `EXACT_TEXT=90` when comparing source `Đ. giá` against its *actual* canonical outcome owner. This cross-tab partitions the same 764 cases; it is not 764 new cases and cannot establish that the 90 exact values were written by a particular importer.

V69/V70 previously confirmed 772 source-single-range records with canonical `inspected_on` matching the *end* of the source range. The checked prospective importer at frozen main `49f49d6416f58e0fad1142c26962368f5e1931de` maps single segment `started_on` to `inspected_on`, and `ended_on` to `inspected_to_on`; thus that code **does not explain** these 772 end-date projections. The source-era writer, any intermediate data path, and subsequent edits remain unverified. Do not assume all are importer defects.

V71 adds `visit_assessment_provenance_matrix`, a bounded aggregate-only cross-tab of source-end projection cohort versus `Kết quả` alternate-owner candidate, covering the 1,496 source Case IDs once each. Required independent consistency fences ensure (a) matrix total equals the 1,496 cohort, (b) alternate-owner matrix marginal equals the 764 previously observed candidates, and (c) end-projection matrix marginal equals the 772 previously observed cases. No Case IDs, raw dates, legal references, strings, or private data leave the read-only audit.

Purpose: test whether the end-date and wrong-owner signals cluster in the same legacy Case cohort before examining the historically executed migration/import version. Such an association is *not* causal proof or authorization to populate `case_assessment.assessment_result`, rewrite dates, or insert `inspection_period_segment` rows. All human-review and signed-document checks remain pending. Neither `db.ktra.Q. định` nor an `inspection_plan` cross-owner coincidence constitutes issued-decision evidence.

V71 only modifies the audit, synthetic regression tests and documentation. Candidate and replay metrics must be pinned and verified; no database writes or active release changes are permitted.


### V71 extension — decision and final-evaluation evidence, same replay

The V71 read-only audit also partitions two previously unresolved cohorts, without writing data or equating owners:
- All `decision_reference.SOURCE_PRESENT_TARGET_EMPTY` rows are counted according to the independent `inspection_plan` reference collection: `NO_NONEMPTY_PLAN_REFERENCE`, `OTHER_PLAN_REFERENCES_ONLY`, or `REFERENCE_MATCH_ONLY`. The latter is **not** proof a decision was issued or that a historical reference can be split into a legal decision; only the exact string's presence is diagnosed. Cardinality must equal the source-present/target-empty count (V70 baseline 1,220).
- All source `Đ. giá` coincidences in alternate `inspection_outcome.final_evaluation` are classified by the *primary outcome owner* comparison, preserving the distinction between narrative outcome, final evaluation and signed conclusion. The independent total must equal the alternate-owner coincidence count (V70 baseline 370). No alternative owner is used as an automatic Match.

Together with the 1,496-case visit/assessment cross-tab, these aggregate partitions allow one V71 replay to investigate 772 date-end projections, 764 wrong-owner assessment candidates, 1,220 decision-reference gaps and 370 final-evaluation coincidences without additional VM passes for each anomaly. No Case-level data is exported.


## V72 — Audit inspection-plan reference multiplicity without assuming issuance

V71 read-only VM replay on 2026-12-09 passed with 1,496 canonical Case, 0 DB writes and no active release change. The verified four major cohorts are:

- `SCALAR_EQUALS_SOURCE_END = 772` and `ASSESSMENT_ALTERNATE_OWNER = 764` with **461 Case in their intersection**. The remaining matrix marginals are 311 source-end-only and 303 assessment-alternate-only; the association is diagnostic, not proof of a common importer writer.
- The source `Q. định` is present while `inspection_outcome.decision_reference` is empty in 1,220 Case; all 1,220 had at least one *different* `inspection_plan.decision_reference` string. No exact matches. The presence of unrelated plan references does **not** prove that the legacy decision was ever created, approved, signed, or issued.
- 370 source `Đ. giá` values coincide with alternate canonical `final_evaluation`: 349 have different primary `outcome_result`, and 21 have the primary owner empty. Owner co-occurrence does not imply semantic equivalence.

To avoid treating the 1,220 plan references as one homogenous owner error, V72 adds `decision_plan_reference_profile`. Only cases with source-present/target-empty `Q. định` enter this profile. Their distinct non-null plan references are grouped by multiplicity (ZERO, ONE, TWO, THREE_OR_MORE) and comparison (`EXACT_STRING_ONLY`, `TRIM_ONLY_REVIEW`, `NO_REFERENCE_MATCH_REVIEW`). A whitespace-only coincidence is explicitly *not* a canonical Match, and an existing plan is not evidence of issuance; values are never exported or used to modify PostgreSQL. New fail-closed gates enforce profile cardinality against the 1,220 source-present/target-empty cases and exact-string profile against the existing independent reference-match tally.

CI and source-pinned replay must qualify V72 before reporting new counts. Do not change original `inspection_plan`, `inspection_outcome`, `case_assessment`, or human review ledger; still no historical writes, merge or deploy.


### V72 fail-closed blank-reference guard

A plan reference array aggregated from PostgreSQL may contain empty or whitespace-only entries. V72 now ignores those entries when calculating the number of nonempty plan references and when comparing exact or trim-only textual coincidences. An empty/whitespace-only collection is classed `ZERO__NO_REFERENCE_MATCH_REVIEW`, not evidence of another decision. Unexpected nonstring reference values fail closed. The raw database and source text remain unchanged; neither reference matching nor plan record existence is proof of issuance.


## V73 — Distinguish scalar QĐKT projection from source-ordered decision records

V72 VM replay at `6aa1760d8dd563ed3a715864d8639208d935d229` passed in a read-only PostgreSQL transaction: all 1,496 cases, zero writes and unchanged active release. All 1,220 source-present/primary-target-empty `Q. định` records have **one nonempty plan reference that does not equal the source string even after trimming** (`ONE__NO_REFERENCE_MATCH_REVIEW=1220`). This does not establish 1,220 missing or misissued decisions.

Source inspection at `backend/app/db/models/phase1.py` confirms `InspectionPlan.decision_reference` is a scalar projection, whereas `InspectionDecision` records `inspection_plan_id`, ordered ordinal, reference and actual decision date. In `backend/app/services/workflow.py` the externally approved QĐKT recording path explicitly writes `InspectionDecision` before updating the scalar projection and records `independently_verified=False` in its issuance event. A plan scalar on its own therefore cannot establish a recorded decision; even a persisted `InspectionDecision` is operator-attested external approval and is not independent documentary verification.

V73 separately aggregates the actual `inspection_decision` rows per Case (via a lateral count and distinct reference array). The 1,220 missing primary-owner reference cases are then partitioned into `ZERO__NO_RECORDED_DECISION_SOURCE`, `ONE__SOURCE_STRING_RECORDED_REVIEW`, `ONE__OTHER_DECISION_SOURCE_RECORDED_REVIEW`, and equivalent MULTIPLE categories. Source-row references are compared exactly, without approving or importing any QĐKT. Count/schema/membership guards fail closed on bad shapes; the partition must cover exactly the primary-owner-gap cohort. Only aggregate categories are printed; neither references nor Case IDs are exported.

This determines whether the plan scalar likely represents a projection without a persisted decision source, while retaining the distinction between **record present**, **operator attestation**, and **externally verified issued decision**. V73 requires exact-head CI and a source-pinned read-only VM audit before any category counts may be claimed. No historical mutation, merge or deploy.


## V74 — Separate QĐKT plan projection, persisted decision, and linked PDF metadata

V73 source-pinned read-only replay on `gxp-web-prod` passed (candidate `d967c12f0ebf6c12d329ec230b03cb62b4433221`). All **1,220** source-present `db.ktra.Q. định` / canonical-empty `inspection_outcome.decision_reference` cases have exactly **one** persisted `inspection_decision` with a reference that differs from the original source string. Their `inspection_plan.decision_reference` values also each differ from the source, without an exact or trim-only coincidence. This excludes the hypothesis that every one of those 1,220 cases merely lacks any persisted decision, but it does **not** establish that the source `Q. định` was transferred, signed, or superseded by the recorded decision.

V74 implements an independent aggregate-only three-layer diagnostic in the same fenced read-only PostgreSQL transaction:
1. `inspection_plan.decision_reference` projected string (never proof of issuance);
2. `inspection_decision.reference` persisted source-ordered decision record (may be operator-attested but not independently verified);
3. `qdkt_issued_document_binding` linked version metadata (even a checksum and DocumentVersion link are not independently verified PDF bytes, signature or legal effect).

For the existing 1,220 reference-gap cohort, `decision_document_provenance_matrix` records the persisted decision count (ZERO/ONE/MULTIPLE), whether a plan reference string matches any recorded decision reference, and whether the persisted decisions have zero, some or all document-version bindings. The aggregate counts are fenced to the existing exact 1,220-case cohort, and binding count cannot exceed decision-row count. No Case IDs, references, PDFs, checksum strings, people or source dates are exported.

The table `qdkt_issued_document_binding` is created by schema-only Alembic revision `20261125_0034`; its own migration expressly says no backfill and no validation of signatures or legal issuance. The auditor already fences the rehearsal database and this exact revision. V74 adds only diagnostics, regression tests and documentation. No mutation/backfill/merge/deploy is permitted and no V74 counts should be reported before exact-head CI and VM qualification.


## V75 — V74 VM PASS, CI regression correction, and decision raw/projection provenance

The V74 read-only VM qualification at pinned `58231a99bfc168e8da1495cc03b2230945b2daf5` passed all 1,496 Case checks, with no PostgreSQL writes, snapshot edits or release change. All **1,220** source-present `db.ktra.Q. định` / canonical-empty `inspection_outcome.decision_reference` cases have exactly one persisted `inspection_decision`, and their `inspection_plan.decision_reference` string equals that decision reference. Both strings differ from the source `Q. định`; **none** of the 1,220 decisions has a `qdkt_issued_document_binding` row. The last point does not prove that external signed records do not exist.

Important qualification distinction: V74 VM read-only audit passed, but the matching GitHub workflow `48212829361` **FAILED**, with two backend deterministic-test failures: (1) V71's new source-cohort matrix did not count non-unique canonical owners, prematurely masking an older cardinality regression, and (2) a V66 synthetic test expected a malformed scalar plan-reference field to be silently ignored although the strengthened V71 shape gate correctly fails closed. The tests/auditor have now been corrected: non-unique owners remain explicitly counted in the source cohort (without manufacturing any cross-owner evidence) and unexpected scalar plan-reference types must raise the documented blocked error. Consequently V74 is **VM-PASS / CI-FAIL**, not release qualified; the V75 candidate requires a fresh full CI before any next VM replay.

V75 then checks the exact persisted QĐKT `inspection_decision.legacy_raw` and scalar plan projection `inspection_plan.decision_legacy_raw` against the source `db.ktra.Q. định` for single-recorded-decision cases only. Separate diagnostics identify exact source-to-recorded raw equality, exact source-to-plan-only equality, or neither; no fuzzy extraction/normalization can establish a QĐKT source. Independently, `decision_projection_integrity` checks that the plan reference, date, **and** raw source all equal the single persisted decision's corresponding values. This is stronger than the V74 reference-string-only match and still does not imply legal signature or issued status. Neither values nor case identifiers are printed; totals must exactly cover the same 1,220 cohort.

The read-only transaction, rehearsal database and Alembic revision fences are unchanged. No historical writes, reviewer completion, altered QĐKT or migration, PR merge or deploy.


## V76 — V75 VM PASS; isolate single raw-source/projection outlier without mutating history

V75 read-only VM qualification on the pinned candidate `9e32004512ee1cfebddf4e6d3052762b937a33a8` passed all 1,496 Case, with zero database writes and no active-release or frozen-snapshot changes. Of the 1,220 Case where the source `db.ktra.Q. định` is present and the canonical outcome decision field is empty:
- 1,219 source strings equal persisted `inspection_decision.legacy_raw`; 1 source string equals only `inspection_plan.decision_legacy_raw`;
- 1,219 plan projections have exact reference, decision date, and raw source identity with the recorded decision; 1 projection is incomplete/different;
- all 1,220 have exactly one persisted `inspection_decision`, the plan scalar reference equals recorded reference, and none has `qdkt_issued_document_binding`.

These are source-string and projection comparisons, **not evidence of a verified signed, legally issued QĐKT**. The single raw-source outlier likely overlaps the projection outlier, but the two V75 aggregate counts alone cannot prove it. V76 introduces independent aggregate-only diagnostics:
1. `decision_raw_source_projection_cross` explicitly intersects the source/raw-coincidence category with full-vs-review projection, preserving exact marginals;
2. `decision_projection_difference_dimensions` isolates whether reference, raw text or decision date are different or incomplete in projection-review rows.

Positive/negative tests protect independent reference, date, raw differences and a plan-only raw coincidence. The auditor exports only category counts, never Case IDs, decision strings, dates, personal metadata or legal claims. A human source/version/provenance review is still required before any edit.

CI for V75 was still running during V76 development; therefore its VM PASS must not be presented as CI PASS. V76 requires qualification of the exact final candidate and no historical writes, merges or deploys.


## V77 — V76 qualified and whole-cohort QĐKT source/record boundaries

V76 VM qualification pinned at `cc36f457ab7a35e671c5b3b9baf48ca9df7e0cfa` PASSED, with 1,496 Case, zero DB writes and unchanged active release. Its GitHub CI `48214986353` also completed SUCCESS. V76 resolves the singleton V75 anomaly without guessing identity: `SOURCE_EQUALS_PLAN_RAW_ONLY__PROJECTION_REVIEW = 1` and the single projection difference is `REFERENCE_OK__RAW_DIFFERENT__DATE_OK = 1`. All other 1,219 QĐKT missing-primary-owner cases have `SOURCE_EQUALS_RECORDED_RAW__FULL_PROJECTION`. The outlier therefore has a **raw provenance discrepancy only**, not an observed scalar reference/date mismatch. It must remain blocked from reconciliation until an operator reviews independently confirmed historical source and any post-import changes.

The V73–V76 detailed QĐKT profiles all concern the *same 1,220 source-present/primary-target-empty cases*, not all 1,496 source Case. V77 adds a separate all-Case marginal check, `decision_all_case_source_record_profile`, that intersects each of five source-versus-primary-owner reference classes with the actual recorded `inspection_decision` cardinality (NONE / ONE / MULTIPLE). A non-unique canonical Case is counted separately; it never fabricates a match. Independently check matrix total 1,496 and exact agreement of every source/primary-owner class marginal with the six-field existing audit result. This allows inspection of the other 276 Case without making the unsound claim that the 1,220 reference gaps represent all QĐKT.

This classification is **read-only evidence**. Presence of a source record, scalar projection or PDF-version binding is not sufficient to establish legal issuance; source `Q. định` cannot be automatically equated with an issued-decision number. The V77 candidate still requires exact-HEAD CI and a single source-pinned VM replay before any new totals can be claimed. No data mutations, migration, Case ID export, merge or deploy.


## V78 — V77 VM PASS / CI regression correction and 95 exact-but-unrecorded references

V77 VM replay (candidate `2c2bbfb8011e19466814fb30a9764ac4a6c73642`) passed against the frozen 1,496-Case cohort, with zero database writes and no active-release change. Whole-cohort reference profile:
- `SOURCE_PRESENT_TARGET_EMPTY__ONE=1220`: 1,220 cases have source `Q. định`, empty `inspection_outcome.decision_reference`, and one persisted `inspection_decision`. Prior V76 confirms 1,219 exact source raw and plan projection plus one raw-only outlier. This does *not* authorize treating an operator-recorded decision as legally issued.
- `EXACT_TEXT__NONE=95`: source `Q. định` equals the compatibility outcome scalar, but **no persisted source-ordered `inspection_decision` exists**. The scalar alone is not an issued-decision source or approval evidence.
- `EMPTY_BOTH__NONE=181`: source and compatibility scalar empty, with no recorded decision.

The matching GitHub V77 CI `48216166329` FAILED in backend pytest shard (2), despite the VM audit PASS. Regression details: (i) the unique-owner scope gate omitted the explicit `CASE_OWNER_NOT_UNIQUE` sentinel from its per-owner marginal; (ii) two inherited V73 malformed-decision-count tests expected `BLOCKED=V73_RECORDED_DECISION_COUNT`, while V77's precheck raised the new V77 label. V78 corrects both without weakening fail-closed behavior: the sentinel has an exact corresponding marginal, and the malformed count retains the pre-existing V73 error contract.

V78 further partitions only the 95 `EXACT_TEXT__NONE` cases through `decision_exact_without_record_plan_evidence` with independent plan-reference match/absence, plan legacy-raw match/absence, and plan decision-date presence. This distinguishes compatibility equality from a structured QĐKT decision source, **without fabricating an `inspection_decision`, substituting plan metadata as legal evidence, or exposing original strings, dates or Case IDs**. The new sum is fenced exactly against the all-Case `EXACT_TEXT__NONE` marginal. Positive/negative regression tests cover malformed reference collections and source-record boundary.

V78 must pass exact-head CI and a pinned read-only VM replay before its aggregate subgroups are considered qualified. No historical DB edits, document linkage fabrication, PR merge or deploy.


## V79 — V78 VM PASS and no-record QĐKT source-evidence triage

V78 read-only VM qualification pinned to `4e4242e3f0e96d8007f9b55599bde65e8aec91b5` PASSED against 1,496 Case: zero database writes and unchanged frozen snapshot/active release. All **95** source-`Q. định` / compatibility-`inspection_outcome.decision_reference` exact matches lacking an `inspection_decision` additionally have **no nonblank `inspection_plan.decision_reference`, no plan `decision_legacy_raw` and no plan `decision_date`**. This proves only absence of those canonical fields and source rows in this cohort, *not* absence of external signed QĐKT. The other 181 Case with both source and compatibility field empty also have no recorded decision. V78 CI was still in progress when V79 development started, and V78 VM PASS cannot replace a CI PASS receipt.

V79 introduces `decision_no_record_visit_assessment_matrix`, restricted to the disjoint `EXACT_TEXT__NONE` (95) and `EMPTY_BOTH__NONE` (181) cohorts in the V77 all-Case decision source profile. The matrix intersects their source visit-start classifications (`SCALAR_EQUALS_SOURCE_END`, `OTHER_SCALAR_START_MISMATCH`, `NO_START_MISMATCH`, `SOURCE_VISIT_NOT_KNOWN`) with the preexisting alternate assessment-owner coincidence. Independent exact marginal fences compare each cohort to the existing `decision_all_case_source_record_profile`, preserving historic cardinality and ensuring the two groups are not conflated.

These cross-tabs are used only to prioritize investigation of what supporting inspection evidence is already present and which Case groups need independent document review. No `inspection_decision` source is synthesized from visits, outcomes, source `Q. định` strings, or other coincident fields. The auditor exports aggregates only, without source strings, Case IDs, personal data or exact dates. No historical writes, merge or deploy are authorized. V79 requires both exact-head GitHub CI and one VM read-only qualification before new cohort totals are accepted.


## V80 — V79 VM-qualified unrecorded decisions: independent minutes-reference evidence

V79 VM read-only audit pinned at `b671c96bed477ee0cfcd9367b31cc0759c00a0be` passed on frozen 1,496 Case with zero PostgreSQL writes and unchanged active release. The **95** legacy-`Q. định`/outcome-compatible exact matches without persisted `inspection_decision` break down by source visit-start evidence: 51 without start mismatch, 14 with other start mismatch, 24 with canonical start equal to the source range end, and 6 without known source visit. Among them 33 also have the source `Kết quả` in the alternate outcome owner (13+4+14+2). The **181** source-empty/no-decision cases consist of 139 without start mismatch and 42 with unknown source visit; 32 show alternate assessment owner (7+25). These are intersections of existing signals, **not** proofs of QĐKT issuance, a confirmed inspection visit, or any historical writer.

V80 adds source `db.ktra.B. bản` versus canonical compatibility `inspection_outcome.bbkt_reference` string classification, strictly for the same two no-recorded-QĐKT cohorts. `decision_no_record_minutes_evidence` cross-tabs each of `EXACT_TEXT__NONE` (95) and `EMPTY_BOTH__NONE` (181) against unchanged text-comparison categories (empty both; exact; source-only; target-only; different). It independently checks each cohort marginal against the V77 entire-Case classifier. The source/target minutes references are never exported. A matching BBKT reference is **not** documentary evidence that a QĐKT was signed or issued, nor may it be used to synthesize a missing `inspection_decision` record.

V80 includes positive and negative synthetic tests for source-vs-canonical minutes reference, non-QĐKT cohorts and duplicate owners, without any database mutation, migration or changes to the previously proven 1,220 recorded decisions. An exact-candidate GitHub CI PASS and pinned read-only VM replay are necessary for qualification. PR #755 remains Draft: no merge or deploy without operator authorization.


## V81 — V80 VM PASS: 82 missing canonical minutes-reference scalars

The V80 source-pinned read-only VM qualification at `fe553991b827234f1921091301d9896368806934` passed all 1,496 Case with zero PostgreSQL writes and unchanged release. For the 276 cases with no persisted `inspection_decision`, comparing original `db.ktra.B. bản` to compatibility `inspection_outcome.bbkt_reference` yields:
- `EXACT_TEXT__EXACT_TEXT=23`, `EXACT_TEXT__SOURCE_PRESENT_TARGET_EMPTY=72` (95 source-`Q. định` exact / no decision cases);
- `EMPTY_BOTH__EXACT_TEXT=129`, `EMPTY_BOTH__SOURCE_PRESENT_TARGET_EMPTY=10`, `EMPTY_BOTH__EMPTY_BOTH=42` (181 `Q. định` empty / no decision cases).
Consequently **82** of the no-decision cases have a source `B. bản` text but no compatibility minutes reference. This is evidence of a field gap, not evidence that a signed minutes document exists.

V81 isolates those 82 cases through `decision_no_record_missing_minutes_source`. It checks exact source minutes text against the independent `inspection_outcome.minutes_legacy_raw` value and counts actual source-ordered `inspection_minutes_record` children as zero, one, or multiple. Every cohort marginal must match the V80 `SOURCE_PRESENT_TARGET_EMPTY` count independently (72 and 10). All counts come from the already authorized repeatable-read, read-only transaction, in a lateral aggregate bounded by the same Case owner; no Case identifiers, source strings, dates, persons or document bytes leave the audit.

A source-to-raw exact coincidence is only evidence of retained historical text. A source-ordered minutes child proves a persisted record, not that a BBKT was signed, legally valid or associated with an issued QĐKT. Raw/child evidence must never be used to fill a missing `bbkt_reference` or synthesize missing `inspection_decision` without independent historical review. Positive/negative regression tests cover raw exact/different/absent, 0/1/multi children, invalid child cardinality and cross-cohort isolation.

The V80 CI workflow was still running at V81 authoring time; do not call V80 CI PASS without its completed exact-HEAD receipt. V81 must pass its own CI and one source-pinned VM qualification. PR #755 remains Draft; no database mutation, migration, merge or deployment is authorized.


## V82 — Exact source-bound minutes-child verification of V81's 82 records

V81 frozen-source read-only replay `9311b61a92cf1e3b18571b4c1980fed336fc2917` PASS: all **82** source-`B. bản` / primary-`bbkt_reference` gaps in the 276 no-`inspection_decision` cohort have `minutes_legacy_raw` exactly matching source and exactly one persisted `inspection_minutes_record` child (72 from the 95 legacy-QĐKT-exact group; 10 from the 181 source-QĐKT-empty group). This does not itself prove child contents, signing, a legal BBKT or QĐKT.

V82 extends the existing exact fenced read-only transaction to load source-ordered `inspection_minutes_record` children, preserving the established cardinality limit and original `inspection_outcome` owner identity. It **reuses** `tools.audit_legacy_minutes_cohort_readonly.classify_owner` and the domain `parse_source_minutes` rather than writing a second date/parser. For the same 82 records, the new `decision_missing_minutes_child_integrity` diagnoses exact retained source (including ordered child dates, precision, source format, raw token, optional time and singleton scalar), child-count mismatch, child content/order mismatch, scalar mismatch, or unparsed-source status. Independent totals are exactly tied to the V80 missing-reference 72/10 buckets; a disagreement between SQL child count and loaded source rows hard-blocks. All output remains aggregate-only, with no Case identifiers, dates, source text, or document contents.

The fact that a child sequence matches a source cell does **not** imply legal existence of a signed minutes document. V82 does not modify `bbkt_reference`, generate minutes or decisions, authorize backfills or migrations, merge the Draft PR, or deploy. Exact-head CI SUCCESS and pinned VM read-only replay are required for qualification. V81 VM PASS must not be substituted for CI PASS.


## V83 — Full 276-Case no-QĐKT-record BBKT parity using the established source parser

V82 read-only VM replay pinned at `89fb6cda190e1331511dfd5a75ca44e9e6d61125` PASS: all 82/82 source-present `db.ktra.B. bản` / primary-`inspection_outcome.bbkt_reference` gaps in the no-`inspection_decision` population have `EXACT_SOURCE_PRESERVED` on the domain-owned ordered minutes parser and fully persisted child sequence. Split: 72 Case from `EXACT_TEXT__NONE` QĐKT source-reference coincidence and 10 Case from `EMPTY_BOTH__NONE` QĐKT source-reference empty group. All 82 lack an outcome BBKT scalar, but source minutes content and ordered child data are preserved; that alone does **not** authorize backfill of the scalar or prove signed/issued documents. V82 VM PASS is not a CI receipt; no CI SUCCESS may be claimed until confirmed on its exact head.

V83 extends that existing source-bound `classify_minutes_owner` comparison to the complete **276** disjoint cases with no persisted `inspection_decision`: 95 source-`Q. định` / compatibility-outcome-reference exact strings, plus 181 source/compatibility reference empty. The new `decision_no_record_full_minutes_integrity` aggregates each cohort separately, with exact marginal checks of 95 and 181 when the independently loaded `inspection_minutes_record` sequence is available. In the runtime auditor, source-ordered children are fetched from the same repeatable-read read-only PostgreSQL transaction and their count is checked against an independent bounded lateral count before asserting any full-record evidence. A pure synthetic test that does not load child rows emits no false source-preserved proof.

The source-bound classification distinguishes exact preservation, unmatched source raw, missing/different child sequence, date/time/precision/format discrepancies, unresolved source and empty dates. It reuses the existing source-parser and canonical-owner comparison without introducing a second parser or inferring a QĐKT from a BBKT. It produces only aggregate counts—no case identifiers, source strings, dates or personal data—and does not mutate case state, canonical fields, underlying PDFs or any historical record.

V83 requires exact-head CI success and one pinned read-only VM qualification. PR #755 remains Draft; no merge, migration, history write or deploy.


## V84 — V83 VM evidence, CI repairs, and 152 unparsed-but-preserved B. bản forms

V83 VM qualification at exact candidate `59b47b727de257075b3a94990888bc5d13df2550` PASS on 1,496 frozen Case, no database writes or active-release change. The source-bound minutes result for all **276** Case without a recorded InspectionDecision:
- 82 exact structured source/children (`EXACT_TEXT=72`, `EMPTY_BOTH=10` QĐKT source cohort);
- 152 `SOURCE_UNPARSED_RAW_PRESERVED` (`EXACT_TEXT=23`, `EMPTY_BOTH=129`), with entire raw B. bản field retained but source parser returning no ordered date occurrence;
- 42 `SOURCE_EMPTY_TARGET_EMPTY` (all in `EMPTY_BOTH` QĐKT group).

These 152 values **cannot safely be labeled erroneous dates**, since the original `B. bản` may contain document references, free-form text, mixed content or sentinel syntax. We must not silently turn them into minutes dates or conclude that signed minutes exist. V83 GitHub CI `48219162706` FAILED in two deterministic backend tests despite VM PASS: the V77 invalid recorded-decision count error expected `BLOCKED=V77_RECORDED_DECISION_COUNT` while the stable inherited V73 gate now raises `BLOCKED=V73_RECORDED_DECISION_COUNT`; V82's missing-minutes child-count regression expected the original V82 guard while V83's full-cohort check raised its new V83 label first. V84 preserves the V82 error for missing-scalar cases, retains the V73 malformed-count error contract and corrects the inherited synthetic expectation; no fail-closed condition is weakened.

V84 adds `decision_unparsed_minutes_source_shapes`: a **syntax-only** classification of the 152 values by QĐKT cohort and safe broad bins: sentinel, date-like but unsupported syntax, other digit-bearing text, alphabetic-only text, other symbols. This is explicitly NOT a new B. bản parser, not a date interpreter or legal-document classifier, and does not print Case identifiers, exact source strings, parsed dates or private details. Marginals must match `SOURCE_UNPARSED_RAW_PRESERVED` exactly within 95/181 cohort. Regression tests assert representative syntax cases, invalid inputs, source-raw integrity and already-valid date materialization.

Any V84 totals require exact-head CI SUCCESS and a source-pinned read-only rehearsal VM replay. PR #755 remains Draft; no historical write, backfill, migration, merge or deploy is approved.


## V85 — V84 VM PASS: all 152 source-unparsed minutes are recognized sentinels

V84 read-only VM audit pinned to `b73c0564e80e59b72d0fe4a41201e92c7b8c1661` PASS on the frozen 1,496 Case, with no writes or release changes. Its syntax-only diagnosis of the previously unresolved 152 `db.ktra.B. bản` values is **exactly 152 `SENTINEL`**: 23 in the 95 QĐKT-source exact/no-decision cohort and 129 in the 181 QĐKT-source empty/no-decision cohort. No date-like, free-text or digit-bearing non-sentinel syntax remains in that 152-Case subgroup. The domain minutes parser intentionally recognizes `-`, `???`, and `\\` as unparsed sentinels. **Do not broaden the date parser or create invented date/time occurrences for these source cells.**

V85 adds a bounded source-bound sentinel verification `decision_sentinel_minutes_integrity` that distinguishes the three already recognized sentinel tokens with no actual child records or minutes scalar date, versus a `STRUCTURED_MINUTES_PRESENT_REVIEW` anomaly. The sentinels are only classified where the existing source-owned parser reports `SOURCE_UNPARSED_RAW_PRESERVED`; rows with a mismatched child or scalar date retain their established review category. Strict per-cohort marginals must match the V84 sentinel counts, without exporting raw source values, Case identifiers, dates or private documents. Negative synthetic tests reject other free text and dates as sentinel and ensure a source sentinel never mints a time occurrence or a QĐKT.

V85 does not mutate source/canonical data, propose backfill, treat a BBKT as issued, infer issuance of QĐKT, merge PR #755 or deploy. Exact-head CI PASS and a single pinned read-only VM qualification are still required. V84 VM PASS is not CI PASS; CI status must be checked separately.
