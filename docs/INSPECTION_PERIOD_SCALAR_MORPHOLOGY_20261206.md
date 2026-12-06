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
