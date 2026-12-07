# Batch XXXII — 526 candidate inspections: offline decision-readiness packets

**Status: source-only / pending WSL qualification. No approval or migration.**

## Verified input evidence

At exact-head WSL `7c9c9e3b071669c5891a3afd49abec714bd0ccfe`,
**334/334 focused tests PASS**. All 892 scalar-conflict review packets
have been prepared in 15 nonoverlapping private worklists, with **zero**
business adjudications. These must remain blocked.

The independent legacy rehearsal evidence classified 1,533 records:
520 `CANDIDATE_SINGLE_SOURCE_VERIFIED`, 6
`CANDIDATE_MULTI_SOURCE_VERIFIED` (candidate total **526**,
expected **532 source period segments**), and 1,007 blocked. All
526 candidates are `PENDING_HUMAN_APPROVAL`, not approved.

Canonical private manifest:
`0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
Canonical candidate cohort:
`0dd0eef17b2359fc843778c96a85b8673b17f73dca7625b040eaf70ef81541f6`.

## Independent candidate review projection

New tool `tools/build_inspection_period_candidate_review.py`
uses only the **original** 1,533-row private manifest,
the original aggregate receipt, and the pinned
`docs/inspection-period-rehearsal-baseline-20261206.json`.
It re-runs `verify_private_dossier` before projection,
checks exact source/owner/candidate digests, source visit
ordinals, nonoverlapping visits, valid dates, correct
Case/Outcome identity, no existing period segments, fixed
cohort counts, and absence of any authorization.

Two outputs are created **exclusively and privately**:

- `candidate-review-packets.json`: all 526 candidate
  IDs, canonical Case/Outcome identity, each original visit
  start/end, observed scalar, original status, and explicit
  evidence-review requirements; none is marked approved.
- `candidate-review-summary.json`: aggregate status counts,
  526/532 accounting and the private file digest. Contains
  no source IDs, dates, reviewer names or site addresses.

The output has fixed attributes:
`review_state=UNREVIEWED`,
`reviewer_conclusion=null`,
`approval_granted=false`,
`migration_decision=PENDING_HUMAN_APPROVAL`,
`approved_count=0`, `business_approval_verified=false`,
`write_authorized=false`, `migration_authorized=false`,
`database_mutated=false`.

No human approval data are inferred from candidate
classification. A reviewer will still need to inspect
original documentary evidence, confirm Case/Site/Outcome
identity and any later amendments, and explicitly record
approval via a separate authorized workflow. The current
tool **does not implement approval, migration or an apply
runner**. A valid candidate packet is only a review aid;
all 1,007 blocked records remain wholly outside it.

## One-time WSL offline run (only after QA passes)

From exact-HEAD checkout:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.build_inspection_period_candidate_review \
  --private-manifest "$OUT/private-manifest.json" \
  --receipt "$OUT/aggregate-receipt.json" \
  --baseline docs/inspection-period-rehearsal-baseline-20261206.json \
  --private-output "$OUT/candidate-review-packets.json" \
  --summary-output "$OUT/candidate-review-summary.json"
```

The output files must be **new**, not existing, mode 0600
in the WSL private directory 0700. Do not upload them
to GitHub, email or public chat. Only aggregate receipt
is appropriate for a text status report.

## Scope of claims

The previous 334-test QA and full 892-file preparation
are verified on WSL; Batch XXXII code and tests have
**not yet been executed on the operator WSL**. The tool
does not connect to IAP, PostgreSQL, rehearsal or
production and cannot authorize any database writes.
Do not merge Draft PR #754/#752 or deploy from this
verification alone.


## Batch XXXII — verified operator WSL evidence (07/12/2026 local)

On exact commit `f73df74039a97fc6ac63223091e6b7d773576324`,
the operator's WSL completed **366/366 focused offline regression
tests PASS**, 0 failures, in 25.92 seconds. QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/f73df74039a9-focused-BryJ6x5Q/receipt.json`.

The same run created the 526-case private candidate review projection.
The aggregate output establishes:

- `candidate_count=526`, `segment_count=532`.
- `CANDIDATE_SINGLE_SOURCE_VERIFIED=520`,
  `CANDIDATE_MULTI_SOURCE_VERIFIED=6`.
- `source_manifest_sha256=0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
- `candidate_cohort_sha256=0dd0eef17b2359fc843778c96a85b8673b17f73dca7625b040eaf70ef81541f6`.
- `private_review_sha256=6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`.
- `reviewed_count=0`, `approved_count=0`,
  `business_approval_verified=false`,
  `write_authorized=false`,
  `migration_authorized=false`, `database_mutated=false`.

The two new private outputs are local only:
`/home/phuong/gxp-inspection-review.Q9haysrw/candidate-review-packets.json`
and `candidate-review-summary.json`. Do not upload detailed
candidate records, case identities or source visit dates.

This evidence establishes the correctness of offline source-bound
candidate packet preparation only. It is **not a human approval**,
does not attest to current rehearsal owner state after the pinned
snapshot, and does not authorize deployment or migration.
All 526 candidates still await business review and explicit
authorization; all 1,007 previously blocked records remain
`DO_NOT_MIGRATE`. PR #754 and #752 remain Draft.


## Batch XXXIII — four scalar/visit evidence cohorts for 526 pending candidates

The operator verified Batch XXXII at
`f73df74039a97fc6ac63223091e6b7d773576324`:
**366/366 focused regression tests PASS**, private 526-case
review packet produced, 532 expected segments and 0 approvals.
The private candidate review packet's verified SHA-256 is
`6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`.

Batch XXXIII introduces the **separate read-only diagnostic**
`tools/analyze_inspection_period_candidate_shapes.py`.
It accepts only this exact WSL-verified candidate packet,
its matching private summary, and private mode 0600/0700.
It independently checks date and interval geometry,
Case/Outcome uniqueness, candidate classifications and
current scalar states for all 526 records. It counts
four explicit, non-overlapping categories:

- `SCALAR_EXACT_SOURCE_INTERVAL`: one-visit candidate,
  scalar start and end match original visit.
- `SCALAR_SOURCE_START_ONLY`: one-visit candidate, scalar
  start matches original visit and scalar end is null.
- `SCALAR_BOTH_NULL`: one-visit candidate, both scalar fields
  are null.
- `MULTI_SCALAR_BOTH_NULL`: two-visit candidate with
  both scalar fields null; visits must not overlap.

The four groups must sum to **526** and their total source
segments to **532**; the first three sum to **520** singles,
and the fourth must be **6** multi-visits. The diagnostic
emits **counts only** and the pinned SHA, with no IDs,
dates, names or source worksheets. It does not invent
document evidence, perform IAP, or confirm current
owner state. It always reports
`owner_freshness_verified=false`,
`business_documents_reviewed=false`,
`business_approval_verified=false`,
`migration_authorized=false`,
`database_mutated=false`.

Run **after** new source SHA passes the combined focused
offline tests:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.analyze_inspection_period_candidate_shapes \
  --private-candidates "$OUT/candidate-review-packets.json" \
  --candidate-summary "$OUT/candidate-review-summary.json"
```

The output can be used to prioritize manual source verification:
start-only and both-null scalar dates call for careful document
comparison, multi-visits need each separate inspection interval,
and even exact scalar match is **not** documentary approval.
Owner evidence is historical; use a separate READ ONLY
IAP fresh-owner requalification before **any future**
authorization or migration design.

**Not yet executed on WSL.** The current verified baseline
remains 366 PASS; no new database write, merge or deploy.


## Batch XXXIII — verified WSL candidate shape triage and fresh READ ONLY owner comparison

Operator WSL exact-head run at
`aa4a5ec72124c7b2993fd1d13ca1d7c6201da15d`
completed **388/388 focused regression PASS**, 0 failures,
in **25.72 seconds**. QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/aa4a5ec72124-focused-JhSuD3Xh/receipt.json`.

The independent private candidate shape analyzer returned:

| Shape | Case count |
|---|---:|
| `SCALAR_EXACT_SOURCE_INTERVAL` | 269 |
| `SCALAR_SOURCE_START_ONLY` | 250 |
| `SCALAR_BOTH_NULL` | 1 |
| `MULTI_SCALAR_BOTH_NULL` | 6 |
| **Total** | **526** |

There are **532 source visits**, comprising 520 single-visit
candidates and six two-visit candidates. Private review packet
SHA-256 remained
`6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`;
candidate cohort SHA-256 remained
`0dd0eef17b2359fc843778c96a85b8673b17f73dca7625b040eaf70ef81541f6`.

The same run performed a fresh remote IAP **READ ONLY** rehearsal
comparison against the pinned snapshot and baseline, yielding
`rehearsal_baseline_check=MATCHED`.
Recorded projected owner counts: **1,496 canonical Case**,
**1,496 InspectionOutcome**, **1,496 legacy Case mappings**,
**0 InspectionPeriodSegment**, **1,533 source rows**. Pinned
candidate/owner/all-plan evidence SHA-256 values remained:

- Candidate evidence: `3c2445afbec5bf9608e660b2306cf35291e772ed622b96288cd73534a5717168`.
- Owner evidence: `06c431591a6ae87738630c8a7bb74a9a0f986632413e3544240d0b3c4fc7febb`.
- All-plan evidence: `06014d8f5b51d2cb4be67f8e56285b9b25cd66e23f2d388c67ffe7e7e95a19c3`.

**Interpretation:** no drift was detected within the captured
read-only owner projection at the audit time. The separate
offline triage output correctly says
`owner_freshness_verified=false` because that output did not
itself contact the rehearsal DB; the subsequent IAP operation
supplied the independent fresh baseline check. Neither operation
has proven documentary business dates or authority for data
changes.

There remain **0 business reviews, 0 approvals, no DB writes and no
migration**. The 1,007 blocked records remain blocked; all 526
candidates remain `PENDING_HUMAN_APPROVAL`. Fresh owner
requalification and explicit authorized business approval would
still be required before any future write transaction. Draft
PR #754/#752 must not be merged from this evidence alone.

This commit updates **documentation only** and does not require
another run of focused QA.


## Batch XXXIV — preparing the 526-case evidence review by exact scalar shape

The exact-head operator WSL qualification for Batch XXXIII
(`aa4a5ec72124c7b2993fd1d13ca1d7c6201da15d`)
returned **388/388 focused regression PASS** and a fresh
IAP READ ONLY rehearsal comparison **MATCHED**.
The separate private candidate shape counts are
**269 exact intervals, 250 start-only, 1 both-null single,
and 6 both-null multi-visit**.

The next source-only batch adds four non-overlapping,
independently pinned worklists and four separate private
Markdown worksheets, detailed at
`docs/INSPECTION_PERIOD_CANDIDATE_WORKLISTS_20261207.md`.
The 257 candidate cases lacking scalar date completeness
(250 + 1 + 6) are prioritized for documentary review;
the 269 exact matches also require independent confirmation.

This is not a workflow for granting migration access.
The worklists are prepared without any populated reviewer
conclusion; no blocked record is promoted and the
owner remains untouched. The local outputs require
WSL focused QA on the current exact commit before use.
