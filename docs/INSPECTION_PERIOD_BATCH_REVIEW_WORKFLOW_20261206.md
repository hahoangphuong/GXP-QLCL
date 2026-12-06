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
