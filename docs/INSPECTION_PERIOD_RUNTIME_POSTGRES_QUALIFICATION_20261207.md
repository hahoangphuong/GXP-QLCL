# Batch XXXVII — Actual runtime InspectionPeriodSegment on disposable PostgreSQL

Status: **implementation committed, pending operator exact-HEAD PostgreSQL QA**. The previously qualified runtime overlap fix at `272554dc5d3241ec50a0ba66cbaa5cb46620bba6` passed **463 focused tests**. This batch does not modify production logic or private human review dossiers.

## Why this integration gate is necessary

Previous runtime service tests exercised an isolated **SQLite** database.
The existing ephemeral PostgreSQL suite tested the source-bound historical
*materializer* (library-only, no runtime user). Neither exercise on its own
proved that the **authenticated CaseWorkflowService** `upsert_inspection_period_segments`
behaves correctly on PostgreSQL with its actual enum, foreign key, unique
ordinal, versioning, audit and transaction semantics.

The added tests reuse the existing `disposable_connection` fixture:
the launcher creates a fresh PostgreSQL cluster in a private temporary
WSL directory, listens **only** on `127.0.0.1`, creates a database named
`gxp_qlcl_test`, checks the server's reported database/address, and
creates a separate random test schema. They add actor and event tables
inside the isolated schema for the **real application runtime service**
and seed a synthetic Case, known Outcome and segment.

## Added PostgreSQL integration contracts

- Same-day overlapping visits, nested intervals and reverse chronology:
  HTTP **422**, no write, no implicit flush of an unrelated pending
  Company draft, previous Outcome/Segment unchanged and no audit/event.
- Two successive valid visit intervals: commits exactly two ordered
  segments, leaves both scalar compatibility columns **NULL** (never a
  fabricated visit envelope), increments Outcome version and writes
  exactly one audit with the accurate before/after visit sequence.
- Successful staged runtime replacement followed by **caller rollback**:
  the previously committed segment/Outcome and zero audit events remain
  intact after the rollback.
- Stale `expected_version`: **409** and no mutation.
- `inspection_period_state=NULL` (historical source-unclassified
  owner): **409** and no migration-style promotion or implicit
  transition into KNOWN.

These are additional integration tests of **the runtime operator writer**,
not a rehearsal/live data migration. The historical
`materialize_approved_periods` tests remain unchanged and are run
in the same ephemeral PostgreSQL suite.

## Operator verification

Run the exact-HEAD combined **focused** tests first. Then run the
separate ephemeral cluster suite:

```bash
unset DATABASE_URL GXP_QA_DISPOSABLE_POSTGRES
export GXP_QA_PYTHON="$HOME/.venvs/gxp-qlcl-qa/bin/python"
bash tools/local_inspection_period_qa.sh focused "$EXPECTED_SHA"
bash tools/run_inspection_period_ephemeral_postgres_qa.sh "$EXPECTED_SHA"
```

The PostgreSQL launcher rejects an externally provided `DATABASE_URL`,
requires non-root execution and local PostgreSQL binaries, creates a
new random temp cluster and tears it down on successful exit or failure.
On a **server stop failure**, it retains the private cluster for manual
inspection instead of deleting a running database. No cloud, VM, staging,
rehearsal or production PostgreSQL instance is touched.

Do **not** set `GXP_QA_SHADOW_SNAPSHOT` or enable shadow replay for
this batch. Results of any attempt should report separate focused and
PostgreSQL QA receipts. An optional Postgres gate can fail with local
missing binaries/dependencies; this is **not** an excuse to mark it
passed or to use the live rehearsal VM for testing.

## Release and data boundaries

- 526 source/owner-qualified candidate Cases remain unapproved.
- 532 source visits have **not** been materialized.
- 1,007 source rows remain blocked; 892 scalar conflicts are unchanged.
- Human review register contains 0 entries; no documentary business
  dates have been approved.
- PR #754 stays Draft; UI PR #752 stays Draft.
- No merge, deploy, production/rehearsal database mutation, or migration.

A PASS here qualifies synthetic PostgreSQL behavior of the runtime
service. It does **not** substitute genuine authenticated browser UAT
or explicit authorization for historical period restoration.


## Batch XXXVII first operator WSL result and fixture correction (07/12/2026)

Exact HEAD `90c89bca209b9327d8e7f813505a11ab8f45b749`:

- **Focused offline QA: 463/463 PASS**, 32.89 seconds; receipt `/home/phuong/gxp-qa-receipts/inspection-period/90c89bca209b-focused-0Skubmvf/receipt.json`.
- Local isolated Postgres launcher: successfully created a new loopback temporary cluster, correctly selected `gxp_qlcl_test`; 2 legacy materializer Postgres tests passed, **7 runtime integration tests errored at fixture setup**; receipt `/home/phuong/gxp-qa-receipts/inspection-period/90c89bca209b-postgres-C19Y7oSB/receipt.json`.
- The PostgreSQL cause was **duplicate schema DDL**, not a failed inspection-period service assertion. The pre-existing `disposable_connection` used one `Base.metadata.create_all(checkfirst=False)` to create initial source tables. The newly added runtime fixture then invoked another `create_all(checkfirst=False)` for actor/audit/event tables. Shared SQLAlchemy PostgreSQL `Enum` metadata issued `CREATE TYPE case_state` again and PostgreSQL correctly returned `DuplicateObject`.
- **No application Case/Outcome/Segment assertion ran in those 7 tests**. Do not claim PostgreSQL runtime verification yet. No rehearsal or production database used or modified.

### Root-owner change (no weakened production guard)

The shared `disposable_connection` creates all required **historical and runtime** tables in one metadata create-all pass, including `AppUser`, `AuditEvent`, and `InspectionEvent`. The `runtime_period_owner` fixture now only seeds its synthetic Case/Outcome/Segment and **never creates database schema**. This preserves `checkfirst=False` for an intentionally fresh disposable test schema. No `CREATE TYPE IF NOT EXISTS` rescue, exception-swallowing or external DB fallback was introduced.

An independent offline guard test now checks that exactly one `create_all` call is present and all runtime tables are in it. Re-run **Postgres qualification once on the corrected exact HEAD**, using the disposable launcher. The previously verified 463 focused tests apply to prior code; the newly introduced offline schema guard also needs qualification if running both suites. The target remains no actual documentary approvals, no migration and PR #754 Draft.


## Batch XXXVII — final operator WSL verification (07/12/2026)

The operator executed the full two-stage qualification on exact source SHA
`f01937c60c25ee3cd01dc215e42c92a3f7ee0ad6`, after the single-pass
PostgreSQL enum/schema fixture correction.

| Gate | Verified result | Receipt |
|---|---|---|
| Focused backend offline | **464 PASS, 0 FAIL**, 36.30 seconds | `/home/phuong/gxp-qa-receipts/inspection-period/f01937c60c25-focused-8krvp6wQ/receipt.json` |
| Disposable local PostgreSQL | **9 PASS, 0 FAIL**, 4.73 seconds | `/home/phuong/gxp-qa-receipts/inspection-period/f01937c60c25-postgres-JulL3YFq/receipt.json` |

The PostgreSQL launcher reported
`DISPOSABLE_POSTGRES=TEMP_CLUSTER_LOOPBACK_ONLY`,
`DISPOSABLE_DATABASE=gxp_qlcl_test`, and
`POSTGRES_QUALIFICATION=COMPLETE; TEMP_CLUSTER_REMOVED_ON_EXIT`.
This is a successful **synthetic isolated PostgreSQL integration test**
for both the source-bound materializer and the authenticated runtime period
service, including actual database transaction, rollback and audit checks.

The operator also reported `REHEARSAL_WRITES=NONE`,
`MIGRATION_PERFORMED=NO`, and `DEPLOYMENT_PERFORMED=NO`.
No live browser UAT or deployed Cloud Run build was verified by this run.

**Source qualification is complete for Batch XXXVII, but business approval
is not.** All 526 candidate Cases still require documentary review and
formal authorization; all 1,007 blocked cases remain blocked. The 532
historical segments have not been written to rehearsal. PR #754 and
UI PR #752 remain Draft. A future database write would require independent
owner freshness verification, a separately approved scope and controlled
transactional execution.

This appendix is documentation only. It does not require repeating the
464+9 tests for the already qualified code SHA.
