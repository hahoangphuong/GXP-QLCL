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
