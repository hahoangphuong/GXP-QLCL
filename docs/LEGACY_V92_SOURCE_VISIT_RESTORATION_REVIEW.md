# V92 — restoration review: independent text owners and source-known visits

## Frozen qualified history

V89–V91 establish 1,496 canonical Cases; 764 alternate-owner assessment coincidences with missing intended assessment values, 370 alternative final-evaluation grade coincidences (21 intended grade empty and 349 populated/different, including one overlapping assessment Case), 363 other Cases. There are 1,424 Cases whose source inspection visit is KNOWN but without materialized segments. V91's read-only audit flags do not prove field-level edit history.

## V92 disjoint source-based review gates

The auditor computes a new `v92_visit_recovery_barriers_disjoint` independently of text-owner evidence:

- `SOURCE_NOT_KNOWN`: the frozen source cannot substantiate actual visit segments.
- `OWNER_MISSING_PROTECT`: no target inspection outcome child.
- `SEGMENTS_ALREADY_PRESENT_PROTECT`: never silently replace persisted segment children.
- `MULTI_VISIT_REVIEW_NO_ENVELOPE`: multiple source segments, no child segments; two scalar dates cannot be treated as a continuous visit or as proof of the ordered source sequence.
- `SINGLE_BOTH_SCALARS_EXACT_REVIEW_PROVENANCE`: one source visit and two scalar boundaries exactly agree; still requires source and post-import provenance review.
- `SINGLE_PARTIAL_SCALAR_EXACT_REVIEW_PROVENANCE`: one source visit and the only scalar agrees; never invent the missing boundary from a scalar.
- `SINGLE_NO_SCALARS_REVIEW_PROVENANCE`: single known source visit with no canonical scalar. A source date is not authorization to materialize.
- `SINGLE_SCALAR_DIFFERENT_PROTECT`: any disagreeing or invalid scalar in a one-visit source. The existing owner value is protected.

`v92_text_visit_review_cross_disjoint` crosses all five V89 owner recovery barriers against these visit gates; this **partitions all 1,496 Cases**, including absent canonical Case owners, and preserves both independent marginals. It is a privacy-preserving aggregate, not an export of source records.

The source parser `parse_legacy_inspection_periods` is reused: no custom date interpretation or synthetic envelope. Test fixtures cover 12+ positive and negative cases: singleton range (both/partial/absent scalar), scalar disagreements, multi-segment source, existing children, source unknown, missing owner and a joint text/visit contradiction.

## Mandatory recovery exclusions

No historical backfill is authorized, even for records whose source and scalar appear to agree. The existing `historical_recovery_review_barriers_disjoint` protects all 349 Cases with populated but divergent `outcome_result`. No source-date aggregation to a fabricated first-to-last envelope is permitted. Without verified frozen source version, complete field-level post-import history, row_version and human adjudication, any write remains closed.

The auditor publishes:
- `v92_review_queue_is_write_authorization=false`;
- `v92_source_version_equivalence_proven=false`;
- `historical_auto_recovery_eligible=0`;
- `historical_writes_authorized=0`;
- `database_writes=0`.

PR #755 remains Draft. Active release and frozen snapshot are not modified. V92 qualification is pending CI and rehearsal read-only VM replay.
