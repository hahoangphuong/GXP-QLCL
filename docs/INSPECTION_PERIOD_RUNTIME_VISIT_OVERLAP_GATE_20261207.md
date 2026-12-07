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
