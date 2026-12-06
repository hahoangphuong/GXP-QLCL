# Batch XXX — Review 892 inspection scalar conflicts in bounded human batches

**Status:** source-only implementation; WSL QA pending. Last exact-HEAD
verified baseline: **292/292 PASS** at
`d0ee210c70b04802ba0f84e9ce33001980f59663`,
with an **empty**, already initialized private review register:
`/home/phuong/gxp-inspection-review.Q9haysrw/human-adjudications.json`.

## Problem and operational scope

The source/owner-verified private corpus contains **892 blocked conflicts**:
772 `END_AS_START` and 120 `OTHER_START`. Every historical
`bbkt_reference`-first expression matches the observed scalar,
but this proves **compatibility**, not actual day-of-visit truth.
No authoritative source documents have been adjudicated yet.

Batch XXX prepares review in sets of **at most 60** cases. It prioritizes
`OTHER_START` (120) for manual source review because that group differs
from both source visit endpoints; the priority is **not** a verdict.
The `END_AS_START` group may be reviewed separately.

`tools/manage_inspection_period_review_batch.py` provides
two explicitly separated operations:

1. `prepare` creates a **new, private, non-overwriting** worklist
   limited to one group, sorted by legacy identity, excluding entries
   already present in the verified human-decision register.
   It has `review_candidates` with source visit, observed scalar,
   original BBKT parsed date and a document checklist;
   `completed_entries=[]` stays empty. No fabricated reviewer,
   document reference, confirmed date or business conclusion.
2. `commit` reads that prepared worklist after an authorized reviewer
   separately supplies fully completed entries. It validates the
   **entire** combined successor register using the existing strict
   independent `verify_inspection_period_human_adjudications`
   decision gate. It creates a **new** register file, leaving the old
   register, worklist, original source snapshot and owner unchanged.
   If a reviewer enters no conclusions, wrong Case/Outcome ID,
   a non-selected case, duplicate entry, fabricated date-approval flag,
   incorrect document structure or a stale base-register SHA,
   commit **fails closed**. Even a validated conclusion never grants
   permission to modify the canonical owner.

## Strict integrity and privacy conditions

The original 892-case packet must match its independently
WSL-verified digest:
`16fb59ebf77951032e532ca44adc45559c4b90872192e1d7817427005ab860c0`.
The baseline register begins with SHA-256:
`86ad0de620b024ebf3faf4371b8a0b8ac8738ee423111d76b7d4787ecf8aa6cc`.

`prepare` and `commit` both invoke the *pinned* existing
adjudication CLI gate before reading the sources. A prepared
worklist carries the source packet digest and the **exact canonical
digest of its base register**. Commit recomputes the expected
selection (including count, group and source rows) rather than
trusting a submitted worklist. A reviewer cannot add
a different case, silently skip base-register drift, or
rewrite an existing conclusion through this tool.
No source file, initial review register or prior successor
register is ever overwritten.

All detailed data stay in a private WSL directory
(mode 0700; input and output files 0600). Only aggregate
status receipts (counts and digests, not IDs or dates) go
to stdout; DO NOT upload worklists or conclusion registers
to GitHub, chat or shared drives. The tool makes no network
calls, no IAP connections and no SQL queries.

## Prepare the first 60-case batch, after exact-HEAD QA PASS

From a clean detached exact-HEAD working tree:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.manage_inspection_period_review_batch \
  --operation prepare \
  --private-packets "$OUT/scalar-decision-packets.json" \
  --packet-summary "$OUT/scalar-decision-summary.json" \
  --human-decisions "$OUT/human-adjudications.json" \
  --review-batch "$OUT/review-batch-other-start-01.json" \
  --group OTHER_START --limit 60
```

The worklist is a document-reference and human-review aid,
not a migration batch. An authorized reviewer must inspect
primary records, enter complete explicit objects in
`completed_entries`, and preserve all `review_candidates`
and identifying source metadata without edits.

## Accept a completed subset into a NEW successor register

Only **after** manual source review (not in the QA script):

```bash
python -B -m tools.manage_inspection_period_review_batch \
  --operation commit \
  --private-packets "$OUT/scalar-decision-packets.json" \
  --packet-summary "$OUT/scalar-decision-summary.json" \
  --human-decisions "$OUT/human-adjudications.json" \
  --review-batch "$OUT/review-batch-other-start-01.json" \
  --next-register "$OUT/human-adjudications-v2.json"
```

The `--next-register` file **must not exist** and is never
overwritten. After checking the private successor, use that
file as the `--human-decisions` input when preparing the next
batch. Do not edit or delete the original register. If there
is no completed entry, the commit command refuses to create
a replacement.

## Release gate

This is an offline operator-workflow batch, not a database
change. New focused regression covers bounded selection,
no auto-conclusion, exact stale-register SHA, deduplication,
tampering, human evidence requirements, successor retention,
non-overwrite and error redaction. **Batch XXX has not yet
been qualified on WSL**; no run or result is claimed.

Existing blocked cases remain `DO_NOT_MIGRATE` (1,007
in all), the 526 candidates remain pending and PR #754/#752
remain Draft. There is no apply or migration permission.


## Batch XXX — verified WSL result (06/12/2026)

Exact-head WSL qualification at `be2008f6d827727a81c0c05da075b0c2d72e3ab6`:

- **310/310 focused offline tests PASS**, 0 failures, 4.36 seconds.
- QA receipt: `/home/phuong/gxp-qa-receipts/inspection-period/be2008f6d827-focused-fg5PY8Zz/receipt.json`.
- Successfully prepared the first **60 of 120** `OTHER_START` cases; **60** remain unselected in this group.
- Private batch file (WSL only): `/home/phuong/gxp-inspection-review.Q9haysrw/review-batch-other-start-01.json`.
- Immutable base register digest: `86ad0de620b024ebf3faf4371b8a0b8ac8738ee423111d76b7d4787ecf8aa6cc`.
- Prepared batch digest: `d23869b9bdab60a5c4641702e3005a921a8385996f10ecadb846ac393b6a8603`.
- Output attested: `reviewed_or_approved_automatically=false`,
  `migration_authorized=false`, `database_mutated=false`.

**Prepared does not mean reviewed.** There are still zero operator-supplied conclusions. Do not run `commit` or create a successor register until an authorized reviewer has examined primary documentary evidence and entered completed entries deliberately. Never re-run the same `prepare` with the same output filename: worklists are private and non-overwriting.

The other 60 `OTHER_START` cases may be prepared independently as another immutable, separate private batch only if needed; however doing so **does not increase adjudicated case counts**. The remaining 772 `END_AS_START` cases are also blocked and await source-document review.

This documentation-only update does not modify the tool or tests and needs no repeat WSL QA. No database write, migration, merge or deploy occurred. PR #754/#752 remain Draft.


## Batch XXXI — paginated remaining 60 cases and private human-readable review sheet

The exact-head WSL report for Batch XXX verified **310/310 PASS**
at `be2008f6d827727a81c0c05da075b0c2d72e3ab6`
and already prepared a private first 60-case `OTHER_START`
worklist at `review-batch-other-start-01.json`. That **did not**
record any human conclusions.

An operational gap was identified: with the register still
empty, the earlier `prepare` implementation always selected
the first 60 items again and could not generate a disjoint
second 60-case worklist. Batch XXXI adds an explicit
`--offset` to `prepare` and validates its type and bounds
for the group. With `--offset 60` and `--limit 60`,
the remaining 60 `OTHER_START` cases can be prepared
without modifying the existing first worklist or empty
register. Nonzero-offset files use the v2 batch schema;
existing v1 batch JSON files remain valid and their
SHA-256 content is unchanged.

**Important:** the offset applies to the set of still
unreviewed cases in the **exact pinned base register**.
If any review conclusions are later appended, the base
register digest changes: old prepared batches become stale
for commit, and they must be regenerated against the
new register. An offset does not authorize reviewed cases
or automatically advance the work queue.

Batch XXXI also introduces
`tools/render_inspection_period_review_batch.py`.
It verifies the pinned original 892-case packet,
the current register and the exact batch selection,
then creates a new private **UTF-8 Markdown** sheet
at permission 0600. The sheet is readable/printable,
shows source start/end, observed scalar, parsed
`B. bản` date in **dd/mm/yyyy**, Case/Outcome IDs,
and blank prompts for documentary references,
reviewer decision and review date. It **does not
populate** `completed_entries` or create any
review conclusion. No private fields or dates appear
in stdout; only aggregate counts and SHA digests are
printed. Never upload/commit or share these sheets.

### WSL read-only execution after combined focused QA

Keep the existing first batch intact. Prepare the second
`OTHER_START` batch and render both as private sheets:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.manage_inspection_period_review_batch \
  --operation prepare \
  --private-packets "$OUT/scalar-decision-packets.json" \
  --packet-summary "$OUT/scalar-decision-summary.json" \
  --human-decisions "$OUT/human-adjudications.json" \
  --review-batch "$OUT/review-batch-other-start-02.json" \
  --group OTHER_START --limit 60 --offset 60

for N in 01 02; do
  python -B -m tools.render_inspection_period_review_batch \
    --private-packets "$OUT/scalar-decision-packets.json" \
    --packet-summary "$OUT/scalar-decision-summary.json" \
    --human-decisions "$OUT/human-adjudications.json" \
    --review-batch "$OUT/review-batch-other-start-$N.json" \
    --output "$OUT/review-sheet-other-start-$N.md"
done
```

**These commands only prepare 60 + 60 review documents.**
They do not read or validate original inspection minutes,
approve any inspection date, append a human conclusion,
write to the database, authorize a migration or change
either Draft PR. A qualified reviewer must examine
each original documentary source separately and manually
enter evidence-backed conclusions into the private batch
JSON to allow a later distinct validation-and-successor
register action. The first and second batches are
distinct but based on the *same empty register*; if
either one is committed, the other must be regenerated
against the new register before commit.

**Batch XXXI is not yet verified on WSL.** The last
independently verified QA remains 310 PASS. No merge
or deploy was performed.


### Batch XXXI — full-cohort offline worksheet preparation option

The exact, pinned corpus contains 120 `OTHER_START` and
772 `END_AS_START` cases. One approved **preparation-only**
operator pass can create:

- `OTHER_START`: preserve the previously prepared first 60,
  and create the second 60 with `--offset 60`.
- `END_AS_START`: 12 complete 60-item pages plus a final
  52-item page (`--offset` 0, 60, ..., 720).

This totals **15 worklists for 892 cases**, all still
unreviewed. Printing each to a separate private Markdown
worksheet makes it possible to distribute manual review
*within authorized internal controls* without exposing
private source data in the terminal output.

The operator should first run exact-HEAD QA; prepare/print
only after PASS. Existing files must never be overwritten.
A worklist that already exists may only be reused when its
entire canonical content matches the expected independently
reconstructed selection for the pinned source+register,
and printable text may only be reused when its full UTF-8
content matches the renderer output. An incomplete prior
run should not be handled by deleting private reviewed files.
All review batches are intentionally based on the current
empty base register and become stale if any successor
conclusion register is later committed.

This only schedules work for review; **0 of the 892 cases
have an independently verified business-date decision**.
For actual decisions, a qualified reviewer must inspect
the original documents and supply traceable evidence.
No SQL, IAP, migration runner, owner correction or
automatic business interpretation is introduced here.


## Batch XXXI — WSL-verified full 892-case worksheet inventory

The operator executed exact HEAD
`7c9c9e3b071669c5891a3afd49abec714bd0ccfe` on WSL,
with **334/334 focused offline tests PASS** (0 failed; 25.46 seconds).
The QA receipt is located at
`/home/phuong/gxp-qa-receipts/inspection-period/7c9c9e3b0716-focused-GvGLlRPX/receipt.json`.

The subsequent source-pinned offline worksheet pass returned:

- `BATCHES_VERIFIED=15`
- `REVIEW_CASES_PREPARED=892`
- `NEW_BATCH_FILES=14` (existing first batch preserved)
- `NEW_MARKDOWN_SHEETS=15`
- `BASE_REGISTER_SHA256=86ad0de620b024ebf3faf4371b8a0b8ac8738ee423111d76b7d4787ecf8aa6cc`
- `HUMAN_CONCLUSIONS_CREATED=0`
- `DATABASE_MUTATED=NO`
- `MIGRATION_AUTHORIZED=NO`

The 15 verified, nonoverlapping private worklists cover
120 `OTHER_START` and 772 `END_AS_START` records.
They are held under
`/home/phuong/gxp-inspection-review.Q9haysrw/` with private
access controls and must not be committed, uploaded or
shared externally.

This proves source-bound **preparation completeness**, not
documentary proof of the historical inspection dates.
No reviewer has supplied a conclusion. All 892 conflicts
remain `DO_NOT_MIGRATE`; the other 115 blocked records
also remain blocked, and 526 candidates still await human
approval. There was no database write, migration, merge or deploy.
PR #754 and #752 remain Draft.

**Next decision gate:** actual primary inspection documents
must be compared with each Case/Site/Outcome by an authorized
reviewer. Evidence location, reviewer, and reasoned conclusion
must be entered into a private batch, then validated into a
new (never overwritten) successor register. Do not auto-populate
completed entries from the importer-expression match or from
the printable Markdown sheets. Previously prepared batches
become stale if the base review register changes.
