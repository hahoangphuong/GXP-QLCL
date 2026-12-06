# GXP-QLCL — Import execution receipt discovery (read-only)

## Established evidence as of 06/12/2026

- **209/209** focused tests PASS at SHA
  `f972b6ac28b871f6aac707eef32d7158d0c20044`.
- Rehearsal `gxp_legacy_rehearsal`: 1,496 Case and
  1,496 InspectionOutcome rows, all created on **09/09/2026 UTC**.
- `phase2_import_completed` audit event recorded on **09/09/2026 UTC**,
  with entity type `legacy_workbook_snapshot`. Event existence alone
  does not disclose original git SHA or workbook digest.
- Outcome updated_at: 45 on 09/09 (no later update), 1 on 12/09,
  **1,450 on 13/09** (later than created_at). This does not prove
  which fields were updated.
- Old August importer expression
  `parse_date(bbkt_reference) or parse_date(inspected_at)`
  matches **892/892 date-conflict scalar values** (772 end-as-start,
  120 other-start), but historical execution identity is unproven.

## Execution report owner

`tools/import_legacy_production.py` writes
`artifacts/legacy-production/<UTC timestamp>/report.json`.
The report schema has the following fields useful for provenance:
`deployment_git_sha`, `snapshot_sha256`, `started_at_utc`,
`completed_at_utc`, `import_mode`, `target_database`,
`alembic_head_revision`, `alembic_current_revision` and
`validation_status`.

Unlike the local SQLite `tools/run_phase2_import.py`, the
production import orchestrator explicitly permits an independently
approved rehearsal PostgreSQL import. Its reports are a logical
first place to look for *execution-time* source SHA and git SHA,
but a report is still not cryptographically signed proof that it
wrote the currently observed database.

## Batch XXV — safe report locator

`tools/discover_inspection_historic_import_receipts_iap.py`
performs a single read-only SSH invocation on the VM through IAP.
It searches only three allowlisted deployment artifact roots
and the immediate timestamp-named child directories (no recursive
filesystem walk). It opens `report.json` files only when below a
5 MB size limit, filters to
`import_mode=rehearsal` and
`target_database=gxp_legacy_rehearsal`, and returns only
non-secret metadata. It does **not** print report paths, runtime
environment paths, source workbook identities, database URLs,
credentials, raw reconciliation rows or audit payloads.

Results are purposefully limited to:
- number of discovered reports;
- rehearsal report start/completion timestamps and SHA metadata;
- Alembic revision and validation status.

Strict validation rejects unexpected fields, malformed digests,
foreign command output or excessive report collections. No
reports found means **UNKNOWN / no readable receipt found at the
allowlisted roots**, not evidence that no import occurred.
Even a matching report is a lead that must be compared with
the 09/09 DB audit event and persisted deployment receipts.

If there are reports, the operator must NOT automatically approve
a date correction or migration. At minimum, confirm: exact execution
SHA, snapshot digest against original source, run timestamp,
audit linkage, and any post-import field changes. Current 1,007
blocked cases stay blocked.

## Safety and status

- Tool is no-write: uses read-only `Path.iterdir`,
  `Path.stat` and `Path.read_text`; no SQL or DB connection.
- No main branch merge, no deploy, no change to
  `InspectionOutcome`, `Case` or PeriodSegments.
- Batch XXV is pending one combined focused local WSL regression
  and one IAP read-only discovery.
- PR #754 (backend) and #752 (frontend) remain Draft.


### Directly verified historical code availability

The import report format is **not only present in December code**.
Reading `tools/import_legacy_production.py` at Git commits
`61410361e44d`, `66bf1dfab0fe`, and
`4160bbfcacb2` (all from 09/09/2026) confirms the exact
fields `deployment_git_sha`, `snapshot_sha256`,
`started_at_utc`, `completed_at_utc` and
the `report.json` file writer existed on the **actual owner
creation day**. Thus a qualifying September run of that CLI
could have left useful metadata, *if report retention and
artifact-root paths match*. This does NOT prove that CLI ran
or that any report was retained.

The artifact path owner `backend/app/project_paths.py` permits
a `GXP_ARTIFACTS_ROOT` override. The report discovery intentionally
does NOT load `/etc/gxp/runtime.env` or follow arbitrary roots.
A no-report result leaves an explicit unresolved alternate-root
possibility rather than declaring import provenance absent.


## Batch XXV — verified read-only discovery (06/12/2026)

WSL exact-head `a1ca91f5850429c74e6616ca590bb74d5c85068b`
ran **222/222 offline tests PASS**, one Python SyntaxWarning
for unnecessary regex escape. The IAP read-only discovery
found `report_files_found=17` across three allowlisted roots;
the returned `rehearsal_reports` list contains **9** entries,
from 26/08/2026 to 02/09/2026 UTC. None of those nine
rehearsal receipts has a 09/09/2026 start timestamp.

The 9 rehearsal records divide into 6 `pass` and 3 `failed`
results. All 6 `pass` entries have **empty** deployment
Git SHA. One failed 26/08 run reports SHA
`204b07a0bf2ffe58d7b910e369f6fa1ffd306451`;
a failed execution cannot be used as the committed
execution identity for the current rehearsal Case/Outcome rows.
All 9 filtered rehearsal receipts use snapshot SHA-256
`b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`.

**Root-cause gate:** the owner creation day 09/09/2026 and
its `phase2_import_completed` database audit event remain
confirmed independently from the previous 209-PASS read-only
run; none of the discovered allowlisted reports independently
links that creation event to a Git SHA or snapshot-at-write
digest. The receipt search is **not exhaustive**: the
orchestrator permits `--report-root` and
`GXP_ARTIFACTS_ROOT` overrides. Do not infer from
the missing 09/09 report that the importer did not execute
or that the data is not traceable elsewhere.

Source-only regex warning fix in
`tools/discover_inspection_historic_import_receipts_iap.py`
changes the safe metadata validator pattern from an
unnecessary escape to `[a-zA-Z0-9_-]{1,50}`.
This is not a behavior or database change. The fix has
not yet been re-run on WSL, and the latest verified
regression remains the **222 PASS** result above.

**Next evidence:** inspect the field-limited metadata
of the 09/09 `phase2_import_completed` event, especially
whether it carries a source digest/commit marker. Separately
review known retention/override root names, without reading
runtime secrets or asserting absence outside allowlisted
paths. No database write, migration, PR merge or owner
adjudication is authorized.


## Batch XXVI — close misleading audit-event SHA assumption and account for unfiltered reports

Source code at historical commits `61410361e44d` and
`4160bbfcacb2` (09/09/2026) directly confirms
`_ensure_audit_event` constructs `phase2_import_completed` with
a **constant** `payload_redacted` string
`Read-only import from legacy workbook snapshot`; it writes no
`deployment_git_sha`, snapshot hash or source-execution identifier
to the audit event. Consequently **reading raw audit payload cannot
resolve the missing code provenance** for the owner creation date.
This is confirmed by historical source, not inferred from audit counts.

The previous WSL read-only receipt discovery reported
`report_files_found=17` but selected only 9 rehearsal receipts;
these are different populations. Without additional counting, the
other 8 files may include reports with other `import_mode` or
`target_database` and a 09/09 timestamp. Absence of that date
from the 9 selected rehearsal receipts cannot be generalized to
all 17 found files.

The revised *same* discovery tool now additionally reports **only
aggregates** for all parsed reports: UTC start date counts,
allowlisted import mode counts (`rehearsal`, `validation`,
`final`, `OTHER`) and a binary target class
(`REHEARSAL`, `OTHER`). No additional row-level or
non-rehearsal report SHA, path, target database name,
runtime-env setting or secret is printed. It verifies counts
against the existing found/selected population and rejects
unrecognized top-level fields before returning any remote payload.
New negative tests reject injected secret fields and fabricated
inventory partitions.

If the global day counts show 09/09 but the 9 rehearsal receipts
do not, inspect *only* an independently justified run mode and
approved metadata in a subsequent focused evidence pass; do not
assume the day report wrote the live rehearsal owners.
If the day is absent across all 17, the allowed roots and
retention period remain incomplete (not a negative proof).

Latest **verified** QA remains 222 PASS at `a1ca91f...`;
the regex warning fix and unfiltered inventory extension
are **unverified on WSL** until another combined focused QA.
No DB access is needed for this inventory extension beyond the
same read-only SSH listing. No migration authorization follows.
