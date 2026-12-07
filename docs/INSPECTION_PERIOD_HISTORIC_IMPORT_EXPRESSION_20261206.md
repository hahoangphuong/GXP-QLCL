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


## Batch XXIII — verified WSL results, 06/12/2026

The operator's exact-HEAD execution at
`281a89ee5fb414802c2e22fb2ea86a92fc8614c8` completed
**189/189 offline regression PASS** and generated
`/home/phuong/gxp-inspection-review.Q9haysrw/historic-import-expression.json`.
QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/281a89ee5fb4-focused-fmqjuOeU/receipt.json`.

Compared with the immutable, previously verified 1,533-row
source and owner manifest:

| Category | Rows | Historical expression match | Additional evidence |
|---|---:|---:|---|
| END_AS_START | 772 | **772** | **All 772** have parseable `bbkt_reference` date equal to source visit end |
| OTHER_START | 120 | **120** | The old expression reproduces their observed scalar start |
| CANDIDATE | 526 | **448** | 78 old expressions evaluate to NULL |
| OTHER_BLOCKED | 115 | **6** | 108 old expressions evaluate to NULL, and 1 observed scalar is NULL |

This is strong **expression compatibility evidence**: all 892 scalar
conflict records fall into the old expression's matching group.
It is **not historical execution provenance**. It does not
establish the original import SHA, date of execution, workbook
version at execution, subsequent updates, or independently confirm
that `bbkt_reference` is the authoritative inspection-end field.
Do not automatically overwrite data, reclassify blocked records,
or approve migration from this match alone.

Source snapshot SHA-256:
`234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`.
Owner manifest SHA-256:
`0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.

Next evidence priority: import invocation/deployment provenance and
rehearsal audit history, then an explicit business decision about
whether to correct canonical owner dates. This verified run performed
no DB writes and granted no migration authorization.
