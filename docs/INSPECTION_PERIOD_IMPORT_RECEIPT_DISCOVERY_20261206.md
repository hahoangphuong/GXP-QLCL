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
