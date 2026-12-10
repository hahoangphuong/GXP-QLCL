# V88 — audit-event footprint triage; no historic writes

## Previous, independently qualified baseline

V87 read-only VM qualification (1,496 unique canonical Cases) passed:
- independent `Kết quả` alternate-owner evidence: 764, all correct assessment-result targets empty;
- independent `Đ. giá` in `final_evaluation`: 370, split into 21 empty `outcome_result` targets and 349 already-populated different targets;
- overlap of both phenomena: 1 Case, so union = 1,133 Cases;
- visit source KNOWN: 1,424; no materialized segments; 269 with two scalars, 1,148 with one scalar, and 7 with no scalars;
- remaining 72 source visits not KNOWN;
- V85 sentinel regression and V86 joint matrix PASS, writes = 0.

These are observations, not authorization to change persisted records.

## V88 scope

`audit_legacy_business_facts_readonly` now queries only aggregate event counts by persisted assessment and outcome owner ID within the same **repeatable-read read-only transaction**. It does not retrieve or export event actors, action descriptions, payloads, historical values, dates, or Case IDs. It publishes a disjoint `owner_audit_footprint_disjoint` table:

- `ASSESSMENT_EVENT_PRESENT` / `ASSESSMENT_NO_EVENT_OBSERVED`;
- `OUTCOME_EVENT_PRESENT` / `OUTCOME_NO_EVENT_OBSERVED`;
- `CHILD_MISSING` where relevant;
- `NOT_QUERIED` only for pure unit-test calls to the classifier without DB evidence.

The event query matches persisted owner entity IDs, **not a change to a specific field**. An event could be unrelated to `assessment_result`, `outcome_result`, or `final_evaluation`. The absence of an event does not prove the history is complete, nor does an event prove operator modification. No set can be called automatically recoverable from this measurement.

The matrix must sum to 1,496 and independently match the V86 four-cohort marginal counts. Test coverage includes four event-presence combinations, an empty footprint, missing Cases, and invalid counts.

## Required next evidence before any historical correction

Independent, source-version-bounded legacy row/field provenance; an immutable record of importer write for each canonical owner/value; authoritative field-level subsequent changes; owner version collision checks; and explicit human-approved decisions. Until these are shown, leave `historical_writes_authorized=0`. Do not use timestamps alone, event existence, or `final_evaluation` string coincidence to infer restoration eligibility.

The document describes read-only analysis only. PR #755 remains Draft, and active release/database are unchanged.
