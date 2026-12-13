# V107 — Verified read-only decision relation cross-check for two Site-sibling pairs

## Evidence baseline

The V106 VM qualification on pinned snapshot SHA256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296` confirmed 112 exact folder metadata candidates, 29 unfound in approved years, and three unavailable-year Cases, with 748 P3 never probed on SMB. Four Site-only folders remained; two used another Case's KT code on the same Site. For those two Case pairs, one had recorded decision metadata for both Cases, and one had it for one Case. The source visit order could be resolved for only one pair. One unrelated KT code's lexical numeric part was outside the frozen 1,496 IDs; it is **not** proof that the external historical folder is invalid.

## V107 independent metadata owner

The V102 audit's existing `REPEATABLE READ READ ONLY` SQL transaction, pinned to `gxp_legacy_rehearsal` and the known Alembic revision, conditionally executes one **bounded SQL SELECT** when V107 opts into `set_readonly_decisions`. It selects only `inspection_decision.id`, `related_decision_id`, `relation_type`, `reference` and the associated legacy Case ID via `inspection_plan`. It limits results to fewer than 20,001 rows, validates unique decision IDs and relationship shapes, and requires counts for every Case to agree with the independently retrieved recorded decision counts. It does not read PDF versions, file names, storage paths, document bodies, event logs, or credentials.

The stored `related_decision_id` with `REPLACES`/`AMENDS` is a **decision-to-decision relation**, not a Case parent-child or reinspection FK. V107 checks both directions of explicit cross-Case relations for the two known same-Site Case pairs. If no relation exists, it checks equality of recorded reference strings solely as an ambiguity signal. Possible aggregate classifications are one/both/no decisions, an explicit cross-Case decision relation, a shared reference without relation, or separate decision records. None authorizes assigning the folder to the currently unmatched Case.

V107 inherits all earlier frozen V102–V106 cohort gates and SMB limits. The two current Case pairs remain in manual review; the 1 unrelated KT code is not traceable beyond the pinned corpus and approved metadata, and the no-KT folder, 25 neither-token Cases, and three inaccessible-year Cases remain unknown. No new years, folder paths or NAS recursion.

## Qualification and prohibition

Use pinned candidate SHA, synthetic and negative regression gates, frozen snapshot hash and one bounded VM read-only replay. Print only aggregate counts; no individual legacy IDs, decision numbers, relation IDs, names, dates, share locations, credentials or filenames. Check no writes and unchanged active release. A success means **decision metadata reviewed**, not original inspection decision verified, signed document found, Case lineage proved, date corrected, storage binding authorized or historical records migrated.

Do not deploy or merge PR #755 before complete CI and VM qualification of latest code.
