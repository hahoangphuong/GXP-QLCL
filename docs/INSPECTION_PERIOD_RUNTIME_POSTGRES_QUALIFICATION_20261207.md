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
