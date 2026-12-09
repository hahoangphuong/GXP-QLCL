# V91 — Case event metadata, historical sources, and business timeline

## Qualified V90 baseline (protected rehearsal only)

V90 CI and read-only VM qualification passed on 1,496 canonical Cases:
- `audit_event` matching **Case UUID** observed in exactly one Case; no assessment/outcome child UUID events;
- one aggregate `phase2_import_completed` marker for the workbook;
- V86 disjoint 1,133 cases with at least one alternate-owner symptom (764 assessment; 370 grade; one overlaps);
- V89 barriers: 763 assessment-only empty targets, 21 grade-only empty targets, 348 grade-only populated different targets, 1 overlapping protected Case, 363 cases without the two symptoms;
- auto-recovery eligible 0; writes 0.

The sole Case-level event is **not** evidence of a specific post-import field edit. The original importer emits a workbook-level audit marker, not an event per owner.

## V91 read-only classifications

This batch adds two complementary evidence shapes, both read within the same repeatable-read, read-only rehearsal transaction.

1. `case_event_metadata_disjoint` classifies Case UUID-matching `audit_event` structural metadata, *without exporting event actions, actor, field names/values, dates, or raw metadata*: `NO_CASE_EVENT_OBSERVED`, `NON_CASE_ENTITY_TYPE_REVIEW` (UUID match but not `entity_type=case`), `CASE_TYPED_NO_FIELD_METADATA`, `CASE_TYPED_METADATA_PRESENT_REVIEW`. `case_event_metadata_aggregate` reports only counts for: events matching Case UUID, correctly Case-typed events, events with nonempty changed-fields metadata, and events with both old/new JSON fields nonempty. These counts are neither proof the metadata is accurate nor that any particular field was changed. Source/entity-type classification is case-insensitive only for the exact literal `case`, not inferred from a UUID match alone.

2. `inspection_business_event_disjoint` reports existence of `inspection_event` rows scoped by `case_id`. These events reflect the timeline/business process; the importer itself creates `APPLICATION_SUBMITTED`, `ASSESSMENT_COMPLETED`, `INSPECTION_EXECUTED` from dates in the source. **A business event is not an audit log of an operator edit.** No event payload or person details are exposed.

Every matrix is disjoint and must sum to the 1,496 source Case cohort and independently reconcile to V86's four marginal categories. The Case event metadata `events` count must agree with the independently queried V90 Case footprint (fail closed on disagreement). Negative tests cover nonsensical counts, missing fields, contradictory marginal/case histories, missing canonical owners and invalid input shape.

## Provenance gate

`case_event_metadata_proves_field_history=false` and `inspection_business_event_proves_edit_history=false`; `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0`. Timestamp values, a workbook marker, generic Case-level event metadata, or a business event do not prove a field-level historical importer write or unchanged post-import state.

**No historical DB writes, migration, automatic backfill of 764+370 fields or 1,424 inspection visits, Case-specific output, merge, or deployment.** Frozen source/version equivalence remains unproven.

## Next admissible evidence

A candidate historical correction needs a frozen source row/version, exact importer image/build or immutable import audit, field-level change history with completeness proof, current row_version check and explicit per-field authorized review. Continue to preserve all existing nonempty owner values and multi-visit original source boundaries.
