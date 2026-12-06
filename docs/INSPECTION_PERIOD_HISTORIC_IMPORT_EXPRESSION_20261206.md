# Historical importer expression — investigation, not attribution

## Confirmed observations

On 06/12/2026, at exact SHA
`3aad863a4eefeb2712ae51cce6156b248c5768f9`:
**181/181** focused offline tests passed.
The source-bound cohort report contains 1,533 rows:
935 known single-visit nonzero-duration, 477 zero-duration,
12 multi-visit and 109 with no known visit. In the 935 valid
nonzero-duration comparison rows, 772 (82.57%) had
`inspected_on == source visit end != source visit start`.
No owner modifications or migration were performed.

A direct code-history inspection of
`backend/app/domain/phase2_import.py` found an earlier import
expression:

| Source commit | Observation |
|---|---|
| `80e9fb643b5a88953c9eb1fb390de32922078c24` (21/08/2026) | `inspected_on=parse_date(bbkt_reference) or parse_date(inspected_at)` |
| `198717de44119ac6d2dcce6911d54a99e7e53b27` (24/08/2026) | Same priority expression for `InspectionOutcome` |
| `519741de4690fa6ba5860d4f0e51eaeb469e58de` (15/10/2026) | Single-visit `inspected_on=inspection_period[0]` (source visit start), `inspected_to_on=inspection_period[1]` |

The older code is a **plausible write-path hypothesis**:
a parseable date in legacy `bbkt_reference` could take precedence over
`inspected_at`. It is **not proof that the August importer ran on
the rehearsal database**, nor proof that any `bbkt_reference`
was a real inspection end date. Historical data may have been
imported from a different snapshot or edited later.

## Batch XXIII — offline expression comparison

`tools/audit_inspection_period_historic_import_expression.py`
runs on the *pinned original legacy snapshot*, previously verified
private manifest/receipt and read-only baseline. For each of 1,533
source rows it computes exactly the old code's expression:

```python
parse_date(row["bbkt_reference"]) or parse_date(row["inspected_at"])
```

It compares the expression result to the observed owner
`InspectionOutcome.inspected_on` from the verified manifest and
reports only aggregate counts by morphology. For end-as-start cases
it separately counts whether `bbkt_reference` parses exactly to the
source visit end, parses to a different date, or cannot be parsed.
Neither matching a date nor matching the expression proves actual
historical execution.

Safety: exact snapshot SHA-256, independently verified owner
manifest, explicit source Legacy ID one-to-one equality, count
partition, no database connection or migration authorization.
Output is summary-only, kept private (0700 directory, 0600 file)
without legacy identifiers or individual dates.

New code and tests are **pending one offline WSL qualification run**.
Do not change the 1,007 blocked records or the 526 pending
candidates. PR #754 and #752 remain Draft; rehearsal and production
writes are prohibited.

Next evidence after running the report: establish the actual import
run SHA, invocation arguments and original snapshot from deployment
receipts; compare audit/event history if present, without inferring
write provenance merely from the current database contents.
