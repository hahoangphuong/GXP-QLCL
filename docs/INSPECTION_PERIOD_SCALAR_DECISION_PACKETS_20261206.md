# Batch XXVIII — private, source-bound business decision packets for 892 scalar conflicts

## Objective

Turn the **892** already-reconciled historical `CONFLICT_SCALAR_DATE`
records into human-reviewable individual decision worksheets.
This is a **review preparation**, not a data repair or a migration plan
that can execute. Every record stays `DO_NOT_MIGRATE` and
`UNREVIEWED`.

**Last WSL evidence:** `af520af9fefe011626dc5cae31a3d9a54e2a17bd`,
**240/240 focused tests PASS**. The bounded alternative-root scan
visited 1,410 directories and found no new receipt root or receipt
(start-day 09/09/2026 remains untraced). This scan did not
mutate the database.

## Source and provenance boundary

The new owner is
`tools/build_inspection_period_scalar_decision_packets.py`.
It requires:

- The unchanged original private source snapshot with exact SHA-256
  `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`
  and the canonical workbook SHA-256.
- The 1,533-row, separately verified private manifest and aggregate
  receipt, including canonical manifest SHA-256
  `0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
- The immutable rehearsal baseline and its source/owner evidence hashes.
  It always invokes `verify_private_dossier` before generating any
  output, and independently verifies every source legacy ID maps
  one-to-one onto a manifest record.

Only exact `CONFLICT_SCALAR_DATE` records are selected:
772 `SCALAR_START_EQUALS_SOURCE_END` and
120 `SCALAR_START_DIFFERENT_END_NULL`. Source one-visit
cardinality, its start/end order, scalar morphology and the
absence of a competing scalar end are checked independently;
new or divergent morphology fails closed.

## Output and human-review content

This produces two **new**, non-overwriting files in a private
WSL directory (0700, files 0600):

- `scalar-decision-packets.json` — row-level private record
  for each of 892 cases: Case and Outcome ID, legacy source
  ID, visit start/end, scalar start, parsed `Ngày K.tra`
  date where directly parseable, parsed `B. bản` date,
  the old bbkt-first importer expression result and
  expression-match flag, review group and an explicit
  checklist of documents needed before any decision.
  The parser's inability to parse a free-form range remains
  a null value; it must not be taken as source date absence.
- `scalar-decision-summary.json` — only aggregate
  group × BBKT relation counts, old expression match/null/
  different counts, source/manifest SHA, private packet
  digest, and fixed non-authorization flags. No row ID,
  UUID, inspection date or raw text.

Both files are only artifacts for a human adjudicator:
`review_state=UNREVIEWED`,
`reviewer_decision=null`,
`reviewer_evidence_reference=null`,
`migration_decision=DO_NOT_MIGRATE`,
`auto_resolved=false`.
The private packet makes **no proposed corrected date**.
The observed 892/892 expression compatibility suggests an
import-history hypothesis, not legal/clinical/business evidence
of the actual visit dates or formal authorization to change
an existing canonical owner.

An operator must inspect contemporaneous inspection evidence,
check the original Case/Site/Outcome identity and any later
amendments, then record a reviewed conclusion **in a separate,
authorized decision workflow**. Editing the private worksheet
cannot grant approval; changes must be re-qualified at the
source/owner layer under the already-defined migration gates.

## Offline WSL run

From a clean exact-HEAD detached checkout with the QA Python
virtualenv (after focused test PASS):

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.build_inspection_period_scalar_decision_packets \
  --snapshot /mnt/d/GXP-QLCL/.local-audit/inspection_case_lifecycle_legacy_snapshot.json \
  --private-manifest "$OUT/private-manifest.json" \
  --receipt "$OUT/aggregate-receipt.json" \
  --baseline docs/inspection-period-rehearsal-baseline-20261206.json \
  --private-output "$OUT/scalar-decision-packets.json" \
  --summary-output "$OUT/scalar-decision-summary.json"
```

Do **not** upload the private packet to GitHub, chat,
email, cloud storage or any shared worktree. Only the
aggregate summary (without identifiers) is safe to share.

## Release and safety

Batch XXVIII code and tests are **pending WSL exact-HEAD
qualification**. The last independently verified population is
1,533 total, 526 pending candidates, 1,007 blocked, including
892 conflicts. The builder has no PostgreSQL/IAP connection
or `--apply` switch; it cannot write owners, perform migration,
approve cases, or modify the existing private manifest.
All 1,007 remain `DO_NOT_MIGRATE`, 526 remain pending human
approval, and PR #754/#752 remain Draft.


## Verified WSL result — 06/12/2026

The operator executed Batch XXVIII at exact commit
`96be2353757e418275074a7fe724ac530dfadbe6`.

- **259/259 focused offline regression tests PASS**, 0 FAIL,
  in 4.36 s.
- The private scalar decision packet and aggregate summary were
  created successfully against the same pinned evidence.
- **892/892** scalar-conflict records accounted for:
  **772** `END_AS_START:BBKT_EQUALS_SOURCE_END` and
  **120** `OTHER_START:BBKT_OTHER_PARSEABLE`.
- The historical expression matched **892/892** observed
  scalar starts. This is strong historical-source-code
  compatibility, **not verified causal execution**, and
  is not a decision on the correct business dates.
- The summary's canonical private packet digest is
  `16fb59ebf77951032e532ca44adc45559c4b90872192e1d7817427005ab860c0`.
  Source manifest digest is
  `0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363`.
  Snapshot digest is
  `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`.
- WSL offline QA receipt:
  `/home/phuong/gxp-qa-receipts/inspection-period/96be2353757e-focused-vV7fghfX/receipt.json`.

Confirmed output flags: `reviewed_count=0`,
`business_dates_adjudicated=false`,
`historical_import_execution_confirmed=false`,
`migration_authorized=false`, `database_mutated=false`.

All 1,007 blocked cases remain `DO_NOT_MIGRATE`.
The 526 separate candidates await human approval. No
rehearsal/production write was carried out, and PR #754
and #752 remain Draft.

**Next milestone:** authority review of contemporaneous
visit-date documentary evidence and explicit one-case
adjudications, rather than treating old-expression matches
as authorization to rewrite scalar dates. Preserve source,
observed owner and review decision as separate records.
