# InspectionPeriodSegment — runtime admission of distinct site visits

**07/12/2026 · Backend PR #754 · source-only change, pending exact-HEAD WSL test**

## Production-path defect

The authenticated `inspection.edit` request path
`backend/app/api/routers/workflow.py` →
`CaseWorkflowService.upsert_inspection_period_segments`
previously enforced contiguous ordinal values and
`started_on <= ended_on` for each segment separately.
It did **not** enforce that a subsequent visit begins
strictly after the preceding visit has finished.

Consequently, the authenticated operator's replace-all
could persist two visits overlapping on one or more days,
or an out-of-sequence visit, even though both individual
date ranges were valid. This is not a historical
source-evidence adjudication and must not be fixed by
silently merging, sorting by date, or replacing periods
with a synthetic envelope.

## Owner-layer fix

After sorting by explicitly supplied ordinal, and **before**
any deletions, insertions, Session flush or audit mutation,
the service now checks every successive pair:

```python
if current["started_on"] <= prior["ended_on"]:
    raise HTTPException(
        status_code=422,
        detail="Inspection period segments must be strictly ordered and non-overlapping.",
    )
```

This rejects both overlapping intervals and reverse-ordered
intervals. Separate visits on consecutive dates
(`prior.end = 13/11/2026`; `next.start = 14/11/2026`)
are allowed. No automatic date correction or alternate
source interpretation occurs. Two valid visits continue
to yield `inspected_on = inspected_to_on = None`
rather than an invented scalar envelope.

The focused QA suite now includes
`tests/test_inspection_period_draft_admission.py`
and `tests/test_inspection_period_cached_child_refresh.py`.
New real-service regression cases check same-day overlap,
nested intervals, reversed visit sequence,
no SQL write/autoflush of unrelated operator drafts on
rejection, unchanged Case/Outcome/Segment on rejection,
and successful commit/audit of two distinct visits
without a scalar envelope.

## Scope and safety

This fixes the actual interactive runtime writer.
It **does not** import 532 historical segments, promote
526 source-qualified candidate Cases, override the
1,007 blocked Cases, or change the offline source parser.
The read-only historical baseline, private documentary
review register, and required business authorization
remain as before.

**No deployment or database writes performed.**
This correction must be tested on an exact source commit
via operator WSL and does not by itself authorize merging
Draft PR #754 or deploying Draft UI PR #752.


## Operator WSL qualification — 07/12/2026

The operator executed the **exact source commit**
`272554dc5d3241ec50a0ba66cbaa5cb46620bba6`
using `tools/local_inspection_period_qa.sh focused` on WSL.

- `QA_TEST_EXIT=0`
- **463 tests passed, 0 failed**, in **32.03 seconds**
- QA receipt: `/home/phuong/gxp-qa-receipts/inspection-period/272554dc5d32-focused-egy3Q1Bu/receipt.json`
- The operator script reported `RUNTIME_OVERLAP_GUARD=IMPLEMENTED`, `DATABASE_WRITES=NONE`, `MIGRATION_PERFORMED=NO`, and `DEPLOYMENT_PERFORMED=NO`.

This qualifies the backend runtime service change under the focused offline
test suite, including the real ORM workflow service regressions for
overlapping/reverse visit intervals. It **does not** establish live Cloud Run
deployment, a PostgreSQL production acceptance test, approval of the
526 candidate Cases or any authority to materialize the historical 532 visits.
PR #754 remains Draft, and UI PR #752 remains Draft.

This appendix is documentation-only and does not invalidate the 463-pass
exact-code receipt; no further focused run is required solely for this note.
