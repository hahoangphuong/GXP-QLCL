# Batch XXXIV — Source-pinned manual-review queues for all 526 candidate inspections

**Scope:** offline preparation for authorized document review only. **No case approvals, no migration, no database writes.**

## Starting point (operator-verified)

At exact HEAD `aa4a5ec72124c7b2993fd1d13ca1d7c6201da15d` the operator WSL reported:

- **388/388 focused offline tests PASS**.
- Live READ ONLY rehearsal audit `rehearsal_baseline_check=MATCHED` for all 1,533 source records, 1,496 canonical Case/Outcome, and zero current segments.
- Candidate review packet 526 Case/532 source segments, pinned private SHA-256:
  `6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`.
- Four mutually exclusive candidate scalar shapes: **269** exact interval; **250** source start only; **1** both scalar null; **6** multi-visit scalar null.
- All 526 remain `PENDING_HUMAN_APPROVAL`; all 1,007 other records remain `DO_NOT_MIGRATE`.

This evidence proves technical alignment, **not the true dates of inspection**, documentary authenticity, current continuing DB identity, or business approval.

## New operational tools

`tools/build_inspection_period_candidate_worklists.py` independently revalidates the exact original private candidate packet and original summary; confirms four shape counts, source visit geometry, each Case/Outcome identity and 526/532 accounting. It then creates, exclusively, four private, immutable-by-convention JSON worklists and an aggregate receipt, in the original private WSL folder:

| Review group | Cases | Primary source verification |
|---|---:|---|
| `SCALAR_SOURCE_START_ONLY` | 250 | Actual final inspection day; distinguish visit date from signed-minutes date |
| `SCALAR_BOTH_NULL` | 1 | Both source visit dates; verify why scalar absent |
| `MULTI_SCALAR_BOTH_NULL` | 6 | Each visit independently; no envelope across separate inspection trips |
| `SCALAR_EXACT_SOURCE_INTERVAL` | 269 | Both matching dates against original documents, not only against source database |

Prioritize the **257** cases with incomplete scalar fields; the 269 exact matches still require source-document confirmation. The prior count of 892 blocked conflicts is separate and unchanged.

`tools/render_inspection_period_candidate_worklists.py` rechecks all four JSON worklists **against the pinned source packet** and aggregate receipt before rendering. It creates four separate private UTF-8 Markdown review sheets, each showing Case/Outcome, exact source intervals, observed scalar, and blanks for documentary evidence/reviewer. Dates are presented as **dd/mm/yyyy**. The paper/Markdown worksheets are review aids only: they contain no completed decisions, are not approvals, and are not a source of truth.

Files and resulting worksheets are private, created with permissions **0600** under a **0700** WSL folder, without overwriting any existing files. Standard output reports **aggregate counts and hashes only**, not case IDs, dates, names, or reviewer data. Do not upload private JSON or Markdown documents to GitHub or chat.

## One-time operator workflow, after a combined QA PASS

Run in an isolated exact-HEAD checkout with the WSL QA virtualenv:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"

python -B -m tools.build_inspection_period_candidate_worklists \
  --private-candidates "$OUT/candidate-review-packets.json" \
  --candidate-summary "$OUT/candidate-review-summary.json" \
  --private-output-dir "$OUT"

python -B -m tools.render_inspection_period_candidate_worklists \
  --private-candidates "$OUT/candidate-review-packets.json" \
  --candidate-summary "$OUT/candidate-review-summary.json" \
  --private-output-dir "$OUT"
```

The two commands are intentionally non-overwriting. If any destination is present, they **fail closed** rather than deleting or overwriting prior review material. The operation does not create or update a reviewer register, does not mark any cases reviewed, and does not assume any legal approval authority.

Manual review must still independently check the original decision, minutes, visits, amendments, Case/Site/Outcome ownership, and record an identifiable authorized reviewer and traceable evidence reference. Before a future migration discussion, owners must be requalified again READ ONLY against current DB state, and any write plan must have a separately approved operational authorization.

## Integrity and QA gates

The batch adds regression coverage for independent group accounting, disjointness across all 526 cases, source-shape tampering, duplicate owner identities, false reviewer states, audit hash drift, output permission 0700/0600, exact four-sheet validation, nonoverwriting behavior and sanitized errors.

**Status of this batch:** source implementation committed; **not yet qualified by WSL**. Last operator-verified baseline remains **388 PASS**. PR #754 and #752 remain Draft. No merge, migration, deployment or database write has occurred.
