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


## Batch XXVI — VERIFIED 226 PASS, full 17/17 receipt inventory (06/12/2026)

WSL at exact SHA `2f253ae265d7e1b501150b4cf968c17bc2de4dc0`
passed **226/226 focused offline tests**, and read-only IAP inventory
parsed all **17/17** discovered `report.json` files in the
three allowlisted roots. Modes: `rehearsal=9`, `validation=8`.
Grouped UTC start dates: 25/08/2026=5, 26/08=6,
28/08=3, 29/08=1, 02/09=2. **09/09/2026=0**.
All 9 rehearsal-specific receipts were dated 26/08–02/09,
had snapshot SHA `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`,
and no `pass` receipt carried a usable deployment SHA.
The 17 files have now all been classified within their search
scope, so the previously unresolved eight files cannot conceal
a 09/09 date **within these same three roots**.

This does **not** exclude a different report root, nor prove
absence of the 09/09 importer execution. The source commit
SHA and snapshot SHA used at owner creation remain UNKNOWN.

## Batch XXVII — bounded alternate artifact directory discovery

New independent, read-only tool
`tools/discover_inspection_alternate_import_roots_iap.py`
is limited to **/opt/gxp** and **/var/lib/gxp** (no global
filesystem/home enumeration). It skips symlinks and known
credential/database/runtime directories, walks no more than
seven directory levels and 12,000 visited directories,
and limits direct-child receipt inspection to 300
files of at most 5 MB each. The three previously checked
roots are excluded, so this phase does not repeat the same
evidence. The remote command emits **only aggregate**
alternate root/report counts, start-day histograms, and
boolean/count flags for any `rehearsal`-target receipt
started on 09/09/2026. It never prints a file path, source
worksheet, secret, DB URL, Git SHA, audit payload or record ID.

Even a 09/09 receipt with a well-formed Git SHA is reported
only as **a lead**, not confirmed importer execution.
An absent receipt or truncated walk must remain UNKNOWN;
`historical_importer_commit_confirmed=false`,
`migration_authorized=false`, `database_mutated=false`.

Batch XXVII adds 13 focused offline regression tests
for malformed aggregates, spoofed fields, private metadata,
scope limits and redacted remote failures. It is **pending WSL
exact-head offline qualification and read-only execution**.
All 1,007 historical blocked records stay blocked, all
526 candidates stay unapproved, and PR #754/#752 remain Draft.


## Batch XXVII — WSL regression finding and source-only fixture correction

Exact-head WSL run at
`3e4997a0fcef8db03ae171dd83118d7fee6b3e9e`
reported **238 PASS / 1 FAIL** in the focused suite.
The failing synthetic `test_input_drift_fails_closed[total-DATE_TOTAL]`
increased the histogram subtotal from 2 to 3 while the
declared `alternate_readable_count` remained 2.
The validator correctly rejected this **overcount** at its
earlier `PARTITION` upper-bound gate, before the exact-total
`DATE_TOTAL` gate. Therefore the fixture's expected error code
was inconsistent with the mutation; this was not a VM, DB
or discovery-result failure.

The test is repaired in the QA branch by making the
`DATE_TOTAL` mutation an **undercount**, which passes the
upper-bound check then fails the exact-total check as intended.
A separate `overcount` synthetic regression explicitly expects
`PARTITION`. No production logic, data, database or IAP
access changed. Since `set -e` aborted the operator command
after QA failure, **no alternate-root discovery has yet
been executed or verified**.

Previous verified receipt discovery remains 17/17 files in
the original three roots, with none started on 09/09/2026;
the historical import execution SHA is still unknown. The
revised test batch must pass exact-head WSL QA before running
the new bounded VM read-only discovery. No migration authorized.


## Batch XXVII — verified 240 PASS, no alternate artifact roots (06/12/2026)

The exact-HEAD WSL run at
`af520af9fefe011626dc5cae31a3d9a54e2a17bd`
completed **240/240 focused offline tests PASS**. The
independent, bounded read-only IAP search under `/opt/gxp`
and `/var/lib/gxp` visited **1,410 directories** with
`search_truncated=false`. It found **0 additional
`legacy-production` artifact roots**, **0 additional
`report.json` files** and **0 additional rehearsal reports**.
Therefore the known inventory remains exactly 17 readable
reports at the original three roots, with start dates
25/08–02/09/2026 and **no 09/09/2026 report within the
examined scope**. No DB writes or migration.

### Direct historical importer expression at owner creation date

Source was rechecked at three **09/09/2026** commits:
`61410361e44d`, `4160bbfcacb2` and
`66bf1dfab0fe`. Each has **both** the
`InspectionOutcome` constructor assignment and the
`expected_fields` comparison:

```python
"inspected_on": (
    parse_date(row.get("bbkt_reference", ""))
    or parse_date(row.get("inspected_at", ""))
),
"inspected_to_on": None,
```

Thus the bbkt-first expression was present on the
**actual owner creation day (09/09)**, not merely on
21–24/08. In the independent pinned source/owner audit,
the expression reproduces all **892/892** observed scalar
date conflicts, including 772/772 end-as-start and
120/120 other-start. This is strong, triangulated
**code-and-data compatibility** for a historical
import-time contamination explanation.

However, the source commit actually executing on
09/09, original snapshot SHA at execution, and any
post-import changes to date fields remain **unconfirmed**.
A matching expression cannot itself prove execution.
The fixed `phase2_import_completed` payload on that
date contains no SHA, and the receipts searched so far
do not cover the 09/09 run. The defensible next
milestone is source-bound business adjudication of
the periods or independent original execution logs,
**not unbounded filesystem searches**.

`historical_importer_commit_confirmed=false`,
`scalar_write_root_cause_confirmed=false`,
`migration_authorized=false`, `database_mutated=false`.
All 1,007 blocked cases remain blocked and 526
candidates remain unapproved. PR #754/#752 are Draft.
