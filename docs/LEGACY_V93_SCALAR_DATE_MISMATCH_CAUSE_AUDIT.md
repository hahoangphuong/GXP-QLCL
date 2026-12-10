# V93 — disjoint root-cause clues for 892 protected visit scalar mismatches

## Frozen baseline

V92 was qualified by both GitHub CI and rehearsal read-only VM run on 1,496 canonical Cases:
- 1,424 source-known visit rows: 269 singleton both scalars matching source, 250 singleton partial scalars matching source, 1 singleton without scalars, **892 singleton mismatching scalars**, 12 multiple source visits;
- 72 source visits not KNOWN;
- 784 missing intended text-owner fields require provenance review; 349 Cases with populated different outcomes remain protected. No historical repair authorization.

## V93 technical implementation

The auditor now produces `v93_scalar_mismatch_disjoint` to partition exactly the V92 `SINGLE_SCALAR_DIFFERENT_PROTECT` cohort. A second matrix `v93_mismatch_owner_cross_disjoint` correlates the disjoint scalar causes with the existing text-owner review barriers, including all already-populated intended outcomes. Both are aggregate only (no Case IDs, dates, raw source values, or sensitive fields).

The rules compare both expected dates parsed from the original frozen `db.ktra.Ngay K.tra` against the two observed canonical scalar dates:
- `START_EQUALS_SOURCE_END_REVIEW` / `END_EQUALS_SOURCE_START_REVIEW`: plausible boundary substitution, **not** evidence an importer made the substitution;
- `DAY_MONTH_TRANSPOSE_REVIEW`: plausible day/month inversion when both components are in 1–12 and differ, but no reinterpretation or correction;
- `TARGET_SCALAR_REVERSED_PROTECT`: observed start is after observed end;
- `START_ONLY_DIFFERENT_PROTECT` / `END_ONLY_DIFFERENT_PROTECT`: one of two boundaries differs while the other agrees;
- `BOTH_BOUNDARIES_DIFFERENT_PROTECT`: both observed boundaries fail to agree;
- `START_ONLY_OFFSET_*_DAYS_PROTECT` / `END_ONLY_OFFSET_*_DAYS_PROTECT`: only one scalar exists, with mismatches bucketed into 1–7, 8–31, 32–366, or >366 days; never export exact date or delta;
- `INVALID_TARGET_SCALAR_REVIEW`: target scalar not a valid date in the classifier.

Only source KNOWN single visits with absent child segment rows and the preexisting V92 mismatched-scalar gate may receive a V93 mismatch cause. Other cohorts, multiple separate visits, source unknown, and existing child rows return no mismatch class. The source remains the existing parser's strict output; no fabricated date envelope.

Every V93 matrix must sum exactly to the V92 mismatch count, each cause and existing text-owner cohort must have matching independent margins, and the existing V85–V92 gates remain intact. Regression tests cover positive and negative boundary substitutions, both-boundary divergences, day/month inversion, offsets, already-present segments, source unknown, missing Case owners and disjoint owner overlap.

## Explicit non-findings / no writes

`v93_mismatch_is_importer_proof=false`, `v93_scalar_repair_authorized=false`, `historical_auto_recovery_eligible=0`, `historical_writes_authorized=0`, `database_writes=0`. The V93 category is a reason to inspect source and importer history; it cannot establish later human edits or authorize replacing dates.

PR #755 remains Draft. Neither active release, historical DB nor the frozen snapshot is modified. Qualification must use the exact V93 commit pinned to the read-only VM auditor, aggregate output only.
