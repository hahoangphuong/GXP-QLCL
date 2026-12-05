# Historical inspection-date recovery — source-bound acceptance gate

Status: **NOT APPROVED FOR DATABASE WRITES**. Backend PR #754 is a candidate, not an executed migration.

## Rehearsal observations (operator, 05/12/2026)

- Database: `gxp_legacy_rehearsal`, queried within `BEGIN TRANSACTION READ ONLY`.
- `case`: 1,496; `inspection_outcome`: 1,496.
- Outcomes with `inspected_on`: 1,418.
- Outcomes with any `inspection_period_segment`: **0**.
- Scalar-only outcomes: 1,418; `KNOWN` with no segment: 0.
- These results **do not prove** that the workbook has only 1,418 source-known periods.
- The existing browser PR #752 intentionally does not consume legacy scalar dates directly.

## Source provenance

The authoritative original is `Danh sách Kiểm tra GPs.xlsb`, worksheet `db.ktra`,
relative column `Ngày K.tra`, separate from `Q. định` and `B. bản`.
The previously audited extraction has:
- workbook SHA-256 `c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d`;
- inspection lifecycle snapshot SHA-256 `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`.

Do not use another snapshot without an independently reviewed provenance rebaseline.
The snapshot is a private file, not present merely because the repository is checked out.
Never upload it or raw workbook contents to a PR.

## Implementation boundaries

- `tools/plan_inspection_period_segment_reconciliation.py`: read-only report, bounded to authenticated source hashes and a rehearsal PostgreSQL read-only transaction. Four bulk SELECTs avoid per-Case N+1 reads.
- `tools/materialize_inspection_period_segments.py`: **library primitive only**. It has no executable apply CLI. A future approved runner must validate the source hash, freeze the selected IDs and the plan fingerprint, own the transaction, take backup/recovery evidence, call this function, and verify parity after commit.
- No frontend, existing workflow mutation command, Case identity or go-live database modification.
- Every visit remains an ordered interval. Multi-visit source may not collapse into one bounding range.
- Legacy scalar values act as **conflict guards**, never a substitute source of new visits.
- No inferred dates from decisions, minutes or `executed_on`; non-date and unresolved source expressions remain blocked.
- Idempotence requires agreement on ordered segments, compatibility scalar and state; the writer never commits a caller-owned transaction and explicitly flushes only owned objects.

## Review checkpoints before any apply

1. Run exact-head unit, PostgreSQL and cross-head CI for PR #754; no `pending`, `cancelled` or skipped required gate counted as PASS.
2. On rehearsal, verify actual migration target, Alembic revision, PostgreSQL roles, runtime HEAD, current backup and durable restoration proof. Do not run against `gxp_qlcl`.
3. Locate the audited snapshot **without recreating source evidence**. Validate full SHA-256 and source-workbook lineage.
4. Run read-only planner; independently verify source/target population, candidate counts by status, cases with source-known multiple visits, and a representative range/date/no-date/multiple-visit sample.
5. Adjudicate conflicts and publish a bounded list of approved `legacy_inspection_id` values and plan fingerprint. Do not auto-approve all 1,418 rows.
6. Review a new explicitly invocable migration runner with transaction scope, concurrency admission, DB postcondition checks, audit lineage and rollback/recovery procedure.
7. Only after operator authorization may a rehearsal-only transaction create segments. Repeated execution must produce zero additional writes. Validate unchanged Case/Site, workflow state, QĐKT, BBKT, CAPA, events and certificate links.
8. Confirm authenticated `GET /cases/{case_id}/workspace` returns server-authorized visits in the same order, independently of editing readiness.
9. Recheck PR #752 in Chromium with real authenticated historical cases. No merge simply on green frontend fixtures.
10. Keep `AUTHENTICATED_UAT_BLOCKED`, `DURABLE_RECOVERY_NOT_PROVEN`, `UNVERIFIED_VERSION_BINDING` and `CUTOVER_NO_GO` until separately proved.

## How to perform a read-only plan after source availability is proved

From the checked-out repository, with a PostgreSQL **read-only** account:

```bash
umask 077
export PYTHONDONTWRITEBYTECODE=1
python -B -m tools.plan_inspection_period_segment_reconciliation \
  --database-url 'postgresql+psycopg://READONLY_USER@localhost/gxp_legacy_rehearsal' \
  --snapshot '/PATH/TO/PROVEN/inspection_case_lifecycle_legacy_snapshot.json' \
  --output '/PRIVATE/PATH/inspection-period-reconciliation.json'
```

The placeholder account/path must be supplied from the actual VM. Do not print passwords, invent snapshot paths, use the application database role for writes or treat this example as permission to alter the VM.

## Definition of done

- Source-correct segments have been materialized for the explicitly approved cohort, with no unsupported dates.
- GET workspace readback, PostgreSQL constraints and read-only independent comparisons agree.
- Write is idempotent with locked revalidation; collision and mismatched source fail closed.
- Authenticated historical UI passes correct single/range/multi/absent date scenarios.
- Exact-head required CI and post-merge CI PASS; PR #752 only becomes merge-eligible after those backend and UAT gates.
