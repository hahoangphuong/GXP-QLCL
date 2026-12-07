# 06/12/2026 — historical period scalar morphology / NO-WRITE triage

Status: **SOURCE-VERIFIED READ-ONLY OBSERVATIONS; NO DATABASE CHANGE AUTHORIZED**

## Exact source and execution

- Historical snapshot: `/mnt/d/GXP-QLCL/.local-audit/inspection_case_lifecycle_legacy_snapshot.json`, SHA-256 `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`.
- Workbook provenance: SHA-256 `c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d`.
- Historical backend checkout: `1ee8f2f3a6459720ce1a9d9740605672fe1c45c1`.
- Rehearsal PostgreSQL `gxp_legacy_rehearsal` on Google Compute Engine instance `gxp-web-prod`, project `gxp-qlcl-vm`, zone `asia-southeast1-a`, accessed using **`gcloud compute ssh --tunnel-through-iap`**.
- PostgreSQL SELECTs ran in a transaction explicitly verified `READ ONLY`. No writes.

## Population and source parsing

| Item | Count |
|---|---:|
| db.ktra rows and distinct IDs | 1,533 |
| rehearsal Cases and distinct legacy IDs | 1,496 |
| unmatched source IDs | 37 |
| DB IDs not present in source | 0 |
| unmatched source IDs whose date source-state is MISSING | 37 |
| SOURCE KNOWN | 1,424 |
| SOURCE KNOWN single-day | 477 |
| SOURCE KNOWN continuous interval | 935 |
| SOURCE KNOWN multi-visit | 12 |
| source segment count | 1,437 |
| rehearsal outcomes with scalar inspected_on | 1,418 |
| actual inspection_period_segment rows | 0 |

These are independent population facts; *do not subtract the total of source-known records from the total of non-null scalar records to conclude exactly which IDs differ*.

## One-visit matched-identity scalar diagnosis

| Category | Records |
|---|---:|
| EXACT_MATCH | 269 |
| START_MATCH_END_NULL | 250 |
| BOTH_NULL | 1 |
| DB_START_EQUALS_SOURCE_END | **772** |
| START_DIFFERENT_END_NULL | **120** |
| **Total single-visit, KNOWN, present in rehearsal** | **1,412** |

Additionally 12 multi-visit rows exist in rehearsal: 6 no scalar and 6 scalar-bearing.
Other rehearsal source states: MISSING 12, NON_DATE_EXPRESSION 1,
NOT_APPLICABLE 4, PENDING_INPUT 54, UNRESOLVED 1.

### 892 former blanket conflicts

All 892 have `inspected_to_on = NULL`. The `DB_START_EQUALS_SOURCE_END`
pattern occurs in **772 / 892**. This establishes a repeatable storage
*morphology*, **not** proof of the historical import path that produced it.
The remaining 120 have `inspected_on` different from source start/end
and require separate source/field/provenance analysis.

Example, `legacy_inspection_id=1`:
source `26/08/2016–27/08/2016`; stored scalar start `27/08/2016`;
scalar end NULL. The stored date is source **end**, not source start.

Example `legacy_inspection_id=13`:
source `11/03/2016–12/03/2016`; stored scalar start `25/03/2016`;
scalar end NULL. The source end identity explanation does not apply.

### What we know versus what must be proved

- Source periods are parsed from **db.ktra.Ngày K.tra**, not QĐKT or BBKT dates.
- Present `backend.app.domain.phase2_import` explicitly projects a **single**
  source interval into both compatibility dates, and preserves multiple visits
  as ordered segments; it does not explain an existing database's historical
  partially-populated scalars without checking old import lineage.
- The 772 historical values look like end-as-start projections, but we have
  not proved the original writer or that the scalar carries no other meaning.
- **Do not** auto-convert 772 records, overwrite `inspected_on`, or
  change `inspection_period_state` based only on equality with source end.
- The backend planner deliberately keeps `CONFLICT_SCALAR_DATE` as the
  admission gate and adds `scalar_conflict_morphology` as diagnostics only.
- The other 120 remain blocked. No inference from neighboring dates or
  decision/minutes dates; no blind one-day offset correction.
- 37 source-only rows are ALL source-state `MISSING` and must not be
  manufactured as Cases just to equalize the count.
- Do not collapse separate source visits into a bounding date range.

## Next evidence gates

1. Independently compare the 772 and 120 against the **original** legacy
   field values and historically audited scalar backfill/earlier import
   implementation, without interpreting scalar meanings speculatively.
2. Run `plan_segments` on canonical owner projections including LegacyIdMap,
   not only direct case IDs. Audit statuses and compare with this morphology.
3. Execute disposable PostgreSQL integration tests on WSL, and prove a separate
   `rollback` leaves schema/content untouched. No rehearsal write.
4. Collect authenticated canonical GET readback after *separately approved*
   segment materialization, with explicit transaction and backup gates.
5. PR #754 and PR #752 stay Draft until approval; GitHub required CI cannot
   be silently replaced by local receipts. Local QA runs on an independent
   no-PR branch while paid GitHub compute is unavailable.


## Verified no-write QA and 120-case evidence (06/12/2026)

- Focused QA at `64d1fbaec29c2c3efd97813b741db4c8a46d8aed`: **48 passed in 1.39 s** on WSL Python 3.12.3/pytest 9.1.1.
- SQL READ ONLY actual 1,496 rows: `END_AS_START=772`,
  `OTHER_START_END_NULL=120`, `EXACT=269`,
  `START_ONLY=250`, `BOTH_NULL=1`,
  `MULTI_VISIT_NO_SCALAR=6`, `MULTI_VISIT_SCALAR_REVIEW=6`.
- The 120 split by relationship to source visit as **114 AFTER_SOURCE_END**
  and **6 BEFORE_SOURCE_START**; no INSIDE interval examples.
- `secondary_source_date_matches={}`: **zero matches found among dates that
  `parse_dt` can parse from `submitted_at` and `assessed_at`**. This
  does not establish that an unparsed nonstandard date or a different
  historical source field was never used.
- The new delta/calendar diagnostics enumerate exact day differences and
  plausible day/month swaps *without changing source or write eligibility*.
- The current `phase2_import` explicitly builds a one-visit `inspected_on`
  from the source **start date**, and `inspected_to_on` from its **end date**.
  Thus the present importer does not encode the observed 772-case
  end-as-start behavior. Determining the historical writer remains open.

### Safety restrictions

The read-only morphology tool can verify its own transaction but is **not** a
full `LegacyIdMap` owner-qualified release gate. Its output may not be
used as an approved migration plan. Only a separately reviewed owner-bound
plan followed by explicit manual approval, database backup and rollback
procedure could qualify a future rehearsal write.


## Batch III: operator triage (unverified code pending local QA)

The audited population includes **120** `OTHER_START_END_NULL` dates,
from −365 to +3,653 days relative to the source end (read-only WSL receipt,
`7b79661366e3374bc1c7679cf70f1b4fe7ddbb51`, 50 tests PASS).
The earlier detailed histogram also contains a 365-day/371-day shift and
small 1–10-day offsets. These are descriptive relationships, not a temporal
repair policy.

`tools/audit_inspection_period_scalar_morphology.py` now partitions
all 120 into non-overlapping absolute-delta bands, lists only legacy IDs
for the >90-day outliers, and cross-tabs the persisted
`inspection_period_state` (including NULL). Fail-closed counters assert
all 120 are accounted for. Tests cover positive/negative offsets, very
large offsets and state mismatch without authorizing any writes.

Any future recovery of scalar-conflicting records requires separately
proved source provenance and approved source-authoritative correction;
these diagnostics are not executable materialization approvals.


## Batch IV: source owner confirmation, pending local QA

Latest observed actual IAP read-only audit at `648ee0f54620881247b2fe7b43d6d9f7c6f78f13`:
**52/52 PASS** on WSL; `inspection_period_state = NULL` on **all
1,496** rehearsal InspectionOutcomes. This is an unclassified legacy
source-state, not permission to infer KNOWN in a runtime GET.

`OTHER_START_END_NULL=120`: delta bands 42 (1–7 d), 52 (8–31 d),
21 (32–90 d), 3 (91–365 d), 2 (>365 d). Notable outliers:
91–365 days: legacy IDs **685, 744, 1263**;
>365 days: **216, 850**. These five must stay blocked pending
source-specific inspection. Unmatched source-only IDs are all source MISSING.

The new `tools/audit_inspection_period_owner_bound_iap.py` executes
four owner-table projections (`case`, `legacy_id_map`,
`inspection_outcome`, `inspection_period_segment`) in **one explicit
PostgreSQL READ ONLY transaction through IAP**. It then invokes the
same `plan_segments` planner that governs future guarded migration.
The resulting statuses distinguish owner/lineage conflicts, cardinality,
non-date source, segment conflicts and scalar conflicts.

Owner reconciliation **has not yet been run on rehearsal**. The result
must not be represented as a completed gate, nor should it be used to
approve a write by itself: canonical identity and source must be locked
and revalidated on any future separately approved transaction. Current
PR #754 remains Draft and frontend #752 remains Draft.


## Batch V — owner-bound rehearsal evidence; materializer race fix

Observed at `2e484e857ea463dbcebc421ef9d9b0242d81fb77`
with WSL-focused QA **62 passed** and IAP PostgreSQL READ ONLY:

- 1,533 source rows, 1,496 Cases, 1,496 Case LegacyIdMap rows,
  1,496 InspectionOutcomes, zero persisted canonical segments.
- **526 source-verified eligible preview records**, split into
  520 one-visit and 6 multiple-visit cases.
- **892** `CONFLICT_SCALAR_DATE` records (772 end-as-start, 120 other);
  **6** `BLOCKED_MULTI_WITH_SCALAR`; **109**
  `BLOCKED_SOURCE_UNRESOLVED` (37 source-only MISSING included).
- No Case identity/cardinality failures observed in this audited snapshot;
  this does **not** waive those guards for future source/DB changes.
- All 526 candidates are **provisional**, not an approved write set.

### Additional materialization integrity issue addressed (pending new WSL QA)

The previous guarded writer only rechecked status and source-visit
identity. Two distinct observed persisted scalar states can both qualify
as `CANDIDATE_SINGLE_SOURCE_VERIFIED`: (start=NULL,end=NULL) and
(start=source_start,end=NULL). Therefore a real scalar change between
approval and locked admission could escape the status-only comparison.

The planner now records the observed `inspected_on`,
`inspected_to_on` and `inspection_period_state` for the exact Outcome
in the reviewed plan, and the writer refuses the transaction if any
of those observed facts differ under lock. A missing old-style evidence
field also blocks. The existing `ALREADY_MATCHES` path stays
idempotent for an already completed source-equivalent write.

The owner-bound summary now independently classifies the 520
one-visit candidates by stored scalar facts (269 EXACT / 250 START_ONLY
/ 1 BOTH_NULL is the expected rehearsal partition), plus the number of
source visits across the six eligible multi-visit cases. These counts
must be verified by executing the updated code on rehearsal before
claiming success.

No rehearsal mutation, no authorization to run the writer, no
additional push workflows, no PR #754 merge.


## Batch VI — 65-pass owner projection confirmed; evidence digest pending QA

Observed on rehearsal using IAP READ ONLY at
`03316e34b48e41c7dc44bee2a2fd8854c427b049`:
- **65/65 tests PASS**.
- **520 single-visit candidates = 269 EXACT + 250 START_ONLY + 1 BOTH_NULL**.
- **6 multi-visit candidates**, preserving **12 independent segments**.
- Total **526 candidate Cases, 532 candidate segments**.
- 1,496 Cases, 1,496 Case LegacyIdMap rows, 1,496 Outcomes, zero segments.
- 892 scalar conflicts, 6 blocked multi-visits with scalar, 109 unknown source
  rows all remain blocked.

`tools/audit_inspection_period_owner_bound_iap.py` now computes a
canonical SHA-256 of *all* 526 candidate records' source visits,
Case ID, Outcome ID, scalar dates and source-owned state, in stable
legacy-ID order. This makes a scalar/owner/source drift detectable even
when the candidate counts remain unchanged. The output has schema
`gxp-period-candidate-evidence/v1`. The value is a drift detector,
not an authorization token or proof of transactional consistency
between independent audit runs.

A future separate and explicitly approved migration must still
revalidate exact locked owner evidence, independently verify database
backup and rollback capability, and cannot act on this digest alone.
This change and its regression tests await a new WSL QA result.


## Batch VII — expected-source candidate baseline, full drift protection

WSL/READ ONLY evidence at `f6f9471509a6586674988861945a49329faa88f4`:
**69/69 PASS**, 526 owner-qualified preview candidates, 532 source
segments, 1,496 Case/Outcome/LegacyIdMap rows, 0 stored segments.
The SHA-256 of the exact 526 candidate owner/source/scalar set is:

`3c2445afbec5bf9608e660b2306cf35291e772ed622b96288cd73534a5717168`

**Pending independent WSL verification**, the IAP audit now emits
three disjointly meaningful fingerprints:

1. `candidate_evidence_sha256` — qualified 526 Case/Outcome/source/scalar
   tuple set; expected above.
2. `owner_evidence_sha256` — ALL canonical owners, mappings, outcomes
   and persisted segment representations, even when records are blocked.
3. `all_plan_evidence_sha256` — planner's 1,533 source-bound results
   including blocked records, reason classifications and observed scalars.

The latest IAP CLI accepts optional
`--expect-candidate-evidence-sha256`,
`--expect-owner-evidence-sha256` and
`--expect-all-plan-evidence-sha256` gates. Mismatch fails with a nonzero
exit **before successful report emission**. The two additional digests
must first be obtained from a complete successful read-only run and
recorded as independent baseline values. Never fill them with guesses.

These digests only detect drift, not prove permission to apply or
transactional safety during a future materialization. Historical source
snapshot integrity is separately checked using its pinned SHA-256.
No database writes or changes to PR #754/#752 are authorized.


## Batch VIII — validated 74/74 and pinned complete read-only baseline

WSL QA at `9a2beda848aca4e1a55ffb7f0b2eec316b8328b1`:
**74 PASS** and `database_mutated=false`, IAP READ ONLY.

Three SHA-256 values from that exact rehearsal projection:

- candidate: `3c2445afbec5bf9608e660b2306cf35291e772ed622b96288cd73534a5717168`
- owner: `06c431591a6ae87738630c8a7bb74a9a0f986632413e3544240d0b3c4fc7febb`
- all-plan: `06014d8f5b51d2cb4be67f8e56285b9b25cd66e23f2d388c67ffe7e7e95a19c3`

The full read-only receipt is pinned as
`docs/inspection-period-rehearsal-baseline-20261206.json`, including
the exact source-snapshot hash, Case/Outcome/map/segment counts,
candidate counts and statuses. The IAP audit CLI has an
`--expect-baseline-file` gate that matches all three digests,
counts and statuses and refuses to report a match otherwise. This
change is **pending new WSL QA**, and a matching receipt is still
not a migration approval.

To check the pinned file after local QA:
```bash
python -B -m tools.audit_inspection_period_owner_bound_iap \
  --snapshot /mnt/d/GXP-QLCL/.local-audit/inspection_case_lifecycle_legacy_snapshot.json \
  --expect-baseline-file docs/inspection-period-rehearsal-baseline-20261206.json
```

A drift mismatch must be investigated against the live owner/source
rather than weakening/removing the gate or silently refreshing the
baseline. PR #754 and PR #752 remain Draft.


## Batch IX — isolated PostgreSQL transaction test (pending WSL verification)

The baseline at `81e6f7fd0021acb34ffcda6c2008150ce842a001`
is confirmed by the user's WSL run: **77 PASS**, all three
SHA-256s MATCHED; no rehearsal writes.

The new opt-in test `tests/test_inspection_period_disposable_postgres.py`
uses PostgreSQL **only with explicit**
`GXP_QA_DISPOSABLE_POSTGRES=YES_DISPOSABLE_ONLY`
and `DATABASE_URL` pointing to localhost/`gxp_qlcl_test`.
It creates a fresh UUID-named schema, seeds synthetic owners,
runs the real SQLAlchemy materializer and verifies:

1. Staged one-visit/multi-visit writes disappear on outer ROLLBACK.
2. Injected failure on second owner rolls back first owner's
   successfully staged scalar/segment writes.
3. An explicit commit to the isolated disposable schema alone
   persists exactly three source-ordered segments for two Cases.
4. Re-running with the original approved preview is idempotent.
5. A conflicting third owner remains blocked.
6. Disposable schema cleanup happens even after failure.

`tools/local_inspection_period_qa.sh postgres EXACT_SHA` uses this
single test and records PostgreSQL integration success separately from
the offline focused suite. It is **not** run automatically by
`focused` and will refuse nonlocal or non-test database URLs.

None of the new PostgreSQL integration code has yet been run on WSL.
Do not use the user's rehearsal Cloud VM to host this test, do not
run it against `gxp_legacy_rehearsal` or `gxp_qlcl`, and do not
treat passing integration tests as authorization to migrate.


### Batch IX safety qualification refinements

The disposable PostgreSQL fixture now includes the `ProductionLine` table
because `Case.production_line_id` has a foreign-key dependency, and
explicitly ends read transactions before opening write transactions.
The QA runner has an explicit `postgres` mode (separate from
`focused`) with a local/test DB URL guard. An offline focused test
also exercises the guard to reject `gxp_legacy_rehearsal`, `gxp_qlcl`,
remote hosts, and SQLite URLs.

These changes remain **unverified by WSL runtime** until the user runs
the next exact-HEAD QA. The user may run `focused` without PostgreSQL;
the opt-in `postgres` mode requires an existing local disposable
`gxp_qlcl_test` database. Do not create or replace any DB on
`gxp-web-prod` to make the test work.


## Batch X — offline 83-pass; disposable PostgreSQL not yet provisioned

WSL reported on `0a98f96305eaee8a864949ca15d5e7442f29ed8e`:
**83 PASS, 0 FAIL** for focused offline QA; PostgreSQL integration
`NOT_RUN` because the local disposable test DB was not configured.
No rehearsal writes, no migration.

Further review of the opt-in PostgreSQL fixture uncovered a
transaction-ownership defect in fixture seeding: SQLAlchemy's Session
bound to an externally owned Connection must not be relied upon to
commit that Connection. The fixture now flushes its synthetic rows and
explicitly commits its Connection only after seeding, so each
subsequent rollback test has a real durable synthetic baseline.

The fixture also checks PostgreSQL's own current database name and
loopback server endpoint BEFORE any schema creation. This deliberately
rejects forwarded or non-loopback endpoints even if the DATABASE_URL
host text says localhost; a local Docker bridge with a non-loopback
server endpoint may be refused. These changes are **not yet WSL tested**.

The disposable DB fixture is isolated from the authoritative
rehearsal: explicit opt-in, exact `gxp_qlcl_test` name, random test
schema, cleanup, no production or rehearsal migration.


## Batch XI — owner write admission and transaction false-positive hardening

The last user WSL result confirmed **83/83 offline tests PASS** at
`0a98f96305eaee8a864949ca15d5e7442f29ed8e`; optional real
PostgreSQL tests remain NOT_RUN.

Review of the materializer identified two owner-layer defects, now
fixed in code **pending another WSL test**:

1. The source-bound planner accepts `LegacyIdMap`-only Case identity
   even when `case.legacy_inspection_id` is NULL. The materializer
   previously rejected this same valid candidate. It now allows a
   NULL direct legacy ID **only when the exact CASE LegacyIdMap
   mapping is successfully locked**; a wrong direct ID or missing
   mapping fails closed.
2. `_locked_case_projection` performs database locks but its ORM
   object values may be stale in a preloaded SQLAlchemy Session.
   The materializer now reads Case and Outcome with
   `populate_existing=True` and checks exact scalar/state under
   their row locks. For the `ALREADY_MATCHES` idempotent path, it
   checks the freshly loaded persisted segment ordinals and dates
   rather than trusting only the cached projection.
   Changes after approval within the same candidate status remain
   rejected.

The disposable PostgreSQL fixture had a related transaction-ownership
risk: `Session.close()` can rollback a Connection-owned transaction
begun by the Session. Synthetic fixture seed writes now
`conn.commit()` **before closing** the seeding Session. Offline
SQLAlchemy transaction tests demonstrate both the positive
commit-before-close and negative close-before-commit behavior.

New regression tests cover valid and invalid lineage-only identity,
fresh scalar and state drift, re-associated Case, and stale idempotent
segment evidence. These are not a rehearsal migration authorization.
The full PostgreSQL test still requires a separate local disposable DB
and has not been reported passing on WSL.


Additional real disposable PostgreSQL regression now exercises a
`Case.legacy_inspection_id=NULL` owner connected only by an exact
locked `LegacyIdMap(entity_type=CASE, target_table=case)` row. The
source-bound writer must create one segment inside the synthetic
transaction, and caller rollback must leave zero segments. This remains
opt-in and unverified until local test PostgreSQL is available.


## Batch XII — resolve 91-test offline regression failure (pending WSL rerun)

User ran focused QA at `5a170cd0f2a56429ae8b523e6dccded8d4970710`:
**90 PASS, 1 FAIL**, aborting before optional PostgreSQL integration.
The failed test `test_same_candidate_status_with_changed_scalar_fails_closed`
injected a changed planner projection, but its mock SQLAlchemy
`Session.scalar(... FOR UPDATE)` returned unchanged NULL/NULL scalar
values. The new real writer intentionally reads and validates the
**fresh locked Outcome**, not the possibly stale preliminary projection,
so it rightly did not raise.

The test now alters the *locked* Outcome scalar as well, which must
cause `PeriodMaterializationConflict` before staging writes. A second,
positive test explicitly retains a stale preliminary projection but
unchanged locked scalar evidence, and asserts that the writer may still
proceed. This distinguishes genuine persisted drift from stale
identity-map reads and prevents both false passes and false blocks.

No real PostgreSQL transaction qualification is claimed yet. No DB
writes, rehearsal migration, or PR merge is authorized.


## Batch XIII — 92-pass owner lock QA and self-contained disposable DB

WSL result at `07e1623955ea8157013679f687c8b94ab41ce8e7`:
**92 PASS, 0 FAIL**, no PostgreSQL integration environment,
no rehearsal or production writes. All three rehearsal hashes
were verified in the preceding readonly baseline run.

To eliminate dependency on an existing test database, a new
`tools/run_inspection_period_ephemeral_postgres_qa.sh` runs only
under a non-root WSL account with local `initdb`, `pg_ctl`,
`createdb`, `pg_isready` executables and installed psycopg/
SQLAlchemy/pytest. It refuses an inherited DATABASE_URL, creates a
random private temporary PostgreSQL cluster with a fresh password,
binds only `127.0.0.1`, creates **only**
`gxp_qlcl_test`, and invokes the existing exact-HEAD postgres
integration QA runner. The server and its private data are stopped
and removed by the EXIT trap. If server shutdown fails, it retains
the private cluster rather than deleting files used by a live server.

The script neither installs PostgreSQL nor modifies any existing
database, Docker container, rehearsal VM, or production service.
The targeted integration tests exercise real transactions against
a random schema inside this temporary database; the focused
offline QA additionally tests launcher syntax and safety checks.
The ephemeral launcher itself has **not yet been executed on WSL**.
If local PostgreSQL binaries are missing, the script fails closed
with a named preflight error; it does not attempt apt/sudo.

Run only on a clean detached checkout of the exact commit:
```bash
bash tools/local_inspection_period_qa.sh focused EXACT_SHA
bash tools/run_inspection_period_ephemeral_postgres_qa.sh EXACT_SHA
```
A passing offline test is NOT a passing PostgreSQL integration test
and neither one is an approval to migrate rehearsal.


## Batch XIV — PostgreSQL 16.15 loopback guard correction

User WSL run of the ephemeral PostgreSQL 16.15 cluster at
`7d2405eaf057c4b99229e122bf5ff930eb647881`:
offline **95 PASS**; the local PostgreSQL server and disposable
`gxp_qlcl_test` database started successfully, but **both integration
tests ERROR at fixture setup** before creating any test schema.
The failing check compared PostgreSQL's
`inet_server_addr()::text` to literal `127.0.0.1` / `::1`.
The PostgreSQL inet textual format can include its `/32` or
`/128` prefix length; therefore a genuine loopback server can be
rejected even though the URL and temporary cluster are correct.

The fixture now queries `host(inet_server_addr())`, which returns
the IP address without a prefix length, and compares it using Python
`ipaddress.ip_address` to **only** `127.0.0.1` or `::1`.
It rejects malformed addresses, missing values, IPv4-mapped IPv6,
all non-loopback addresses and wrong database names. Offline
positive/negative tests cover the guard, but the integration suite
must be re-run on the WSL temporary server for actual proof.

No rehearsal or production writes or migrations occurred. The
pinned 526-Case / 532-segment rehearsal baseline remains unchanged.


## Batch XV — first successful disposable PostgreSQL qualification

User-provided WSL execution on exact source commit
`4aa73d18b3f6df35d6ce2e3bd1461a69c78ee4c6`,
using Ubuntu 24.04.4 and PostgreSQL 16.15, reported:

- Focused backend regression: **104 passed, 0 failed**.
- PostgreSQL integration: **2 passed, 0 failed** on
  `gxp_qlcl_test` created in a fresh ephemeral loopback-only
  PostgreSQL cluster.
- PostgreSQL fixture executed, including commit, rollback,
  injected second-owner failure, idempotent rerun, a disallowed
  conflicting owner, and a `LegacyIdMap`-only owner.
- Launcher reported `POSTGRES_QUALIFICATION=COMPLETE` and
  `TEMP_CLUSTER_REMOVED_ON_EXIT`.
- User log reported `REHEARSAL_WRITES=NONE` and
  `MIGRATION_PERFORMED=NO`.

The confirmed test receipts are stored locally on the user's WSL at:
`/home/phuong/gxp-qa-receipts/inspection-period/4aa73d18b3f6-focused-xrdfSXSZ/receipt.json`
and
`/home/phuong/gxp-qa-receipts/inspection-period/4aa73d18b3f6-postgres-5dRLJYSm/receipt.json`.

**Qualification boundary:** these are synthetic, isolated database
integration tests, not transactional evidence for all 526 real
candidates or approval to write rehearsal. The existing pinned
read-only owner/candidate/all-plan hashes remain the data baseline.
PR #754 and #752 remain Draft. No merge or migration is authorized.


## Batch XVI — full 526-candidate shadow ROLLBACK rehearsal (pending WSL qualification)

After the user confirmed **104/104 offline PASS** and **2/2 real PostgreSQL
integration PASS** at `4aa73d18b3f6df35d6ce2e3bd1461a69c78ee4c6`,
a new optional shadow-replay path was added:

- `tools/shadow_replay_inspection_periods.py` reads the exact audited
  source snapshot and performs the existing **IAP READ ONLY** owner query
  against `gxp_legacy_rehearsal`. It never connects to that remote DB
  with SQLAlchemy or a write-capable role.
- Before opening any disposable write connection, it recomputes all
  **three pinned evidence hashes, source SHA256, counts and statuses**
  with `verify_rehearsal_baseline`. Any drift blocks the entire test.
- It creates an isolated schema in the existing **ephemeral WSL
  PostgreSQL gxp_qlcl_test** cluster. It copies *only* the 526
  eligible Case identities, Outcome scalar evidence, and associated
  CASE LegacyIdMap identities; one dummy Site/Company satisfies FKs.
  This synthetic wrapper is NOT a clone of the full canonical DB.
- It calls the **actual guarded** `materialize_approved_periods`
  implementation once for the exact 526 approved candidate IDs,
  verifies 532 source-ordered rows, scalar mirrors, and source-owned
  state, and then **unconditionally ROLLBACKs** the entire transaction.
- It verifies the rollback left zero segment rows and restored every
  seeded Outcome scalar/state, drops the isolated schema, and the
  parent launcher stops/deletes its temporary PostgreSQL cluster.
- Only aggregate counters are printed; no business source text,
  dates, or UUIDs appear in reports.

The new mode requires both
`GXP_QA_DISPOSABLE_POSTGRES=YES_DISPOSABLE_ONLY` (set by the
ephemeral launcher) and
`GXP_QA_SHADOW_REPLAY=YES_EXPLICIT_SHADOW_ONLY`, plus an explicit
`GXP_QA_SHADOW_SNAPSHOT=/mnt/d/GXP-QLCL/.local-audit/inspection_case_lifecycle_legacy_snapshot.json`.
The same launcher still runs its previously qualified 2 synthetic
PostgreSQL tests before starting shadow replay. No writing to
`gxp_legacy_rehearsal`, `gxp_qlcl`, or VM-hosted databases is allowed.

This batch is **not yet WSL tested**. Full shadow replay is a dry-run
qualification, not approval to migrate rehearsal. PR #754 and #752
remain Draft.


### Batch XVI final safety refinements

- The shadow CLI now suppresses untrusted SQLAlchemy exception text:
  SQL parameter values can contain sensitive source/canonical IDs or dates.
  Unexpected failures print a classification-only `BLOCKED` status.
- An independent offline regression asserts this confidentiality contract.
- Shadow verification compares actual SQLAlchemy Row tuples to pinned
  expected source visits; the seed-count check is an explicit fail-closed
  exception (not a removable Python assertion).
- **Still pending exact-HEAD WSL QA** (both focused offline tests and
  the ephemeral PostgreSQL test followed by full 526/532 shadow rollback).

The existing source snapshot stays on WSL; it is not committed or
uploaded to GitHub. The read-only IAP owner payload stays in memory.
The disposable schema contains only eligible canonical owner IDs,
dates, and visit rows, and is destroyed after unconditional rollback.


## Batch XVII — 526-case full shadow verified; idempotency and midway failure added

User WSL receipt at `1311232ecfffd3f1496e6e1e8c2722f48890a2a0`:

- Focused regression: **126 PASS / 0 FAIL**.
- Real ephemeral PostgreSQL 16.15: **2 PASS / 0 FAIL**.
- Full source-bound shadow: baseline **MATCHED**, exactly **1,533**
  source rows; **526** source-eligible Case owners; **532** materialized
  segments checked individually; disposable shadow **ROLLBACK VERIFIED**.
- No rehearsal or production DB writes, no migration, and temporary
  PostgreSQL cluster was removed by the launcher.

The next qualification hardening adds TWO validations to the same
disposable shadow run, without adding any real DB write path:

1. **Full cohort idempotency**: invoke the actual owner-layer writer
   a SECOND time inside the same uncommitted synthetic transaction
   using the originally reviewed plan. Exactly 526 cases must be
   `already_materialized`, with **0 new segments and 0 new Outcome
   updates**; the 532 visits must remain identical.
2. **Midway failure rollback**: after rolling back the first full
   candidate pass, begin another disposable transaction and inject a
   known error when the median candidate ID is reached. Some
   synthetic segments must already be staged; rollback must restore
   every original Outcome scalar and leave **0** segments.

These two extensions are **pending exact-HEAD WSL verification**.
Neither extends approval to write rehearsal. PR #754 and #752
remain Draft.


## Batch XVII — verified WSL full-cohort idempotency and atomic failure

User-provided exact-HEAD qualification on
`f0347ef498e7554808f34f47252bb6249f259862`
reported **127/127 focused offline PASS** and **2/2 PostgreSQL 16.15
integration PASS** on a newly created, loopback-only, disposable WSL
cluster. Full source-bound shadow reported:

```json
{
  "baseline_check": "MATCHED",
  "source_rows": 1533,
  "candidates_verified": 526,
  "segments_verified": 532,
  "idempotent_candidates_verified": 526,
  "disposable_shadow_rollback": "VERIFIED",
  "midway_failure_rollback": "VERIFIED",
  "migration_authorized": false,
  "real_rehearsal_database_mutated": false
}
```

The ephemeral test runner reported
`POSTGRES_QUALIFICATION=COMPLETE; TEMP_CLUSTER_REMOVED_ON_EXIT`.
Local WSL test receipts:
`/home/phuong/gxp-qa-receipts/inspection-period/f0347ef498e7-focused-wulYhfFz/receipt.json`
and
`/home/phuong/gxp-qa-receipts/inspection-period/f0347ef498e7-postgres-xtMGbJ7e/receipt.json`.

This is a *dry-run qualification* on a minimized synthetic schema
seeded from verified read-only rehearsal owner evidence, not a
rehearsal migration approval. PR #754 and #752 remain Draft.
No live database writes or migration occurred.


## Batch XVIII — private, non-authorizing decision dossier (pending WSL QA)

After the user confirmed exact SHA `f0347ef498e7554808f34f47252bb6249f259862`
with **127 PASS offline, 2 PASS real PostgreSQL, 526/532 full cohort,
526 idempotent owners and midway failure rollback verified**, a
read-only human decision dossier generator was added:

- `tools/build_inspection_period_decision_dossier.py`
- `tests/test_inspection_period_decision_dossier.py`
- `docs/INSPECTION_PERIOD_MIGRATION_DECISION_DOSSIER_20261206.md`

The tool uses the existing canonical source snapshot + IAP read-only
owner query and verifies the exact pinned source/owner/candidate/all
plan digests and all 1,533-record counts before creating two private
WSL files. It creates one deterministic manifest listing precisely
526 `PENDING_HUMAN_APPROVAL` and 1,007 `DO_NOT_MIGRATE`, with all
per-source owner/visit/observed scalar evidence, plus a count/hash-only
aggregate receipt. It forbids overwriting an existing output, creating
outputs in shared directories, and giving either artifact migration
authorization. Source IDs, UUIDs and dates are never pushed to GitHub.

This artifact is **pending one WSL focused QA run and a one-time IAP
read-only manifest generation**. It is NOT a runner to write actual
rehearsal rows, and does not allow merging PR #754/#752.
