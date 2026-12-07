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


## Batch XXXIV — verified operator WSL qualification (07/12/2026)

Exact HEAD `6c2e3f368d02f0dc851d4501f71dc005250d2abb` was
qualified on WSL: **405/405 focused regression tests PASS**,
0 failures, 4.85 seconds. Receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/6c2e3f368d02-focused-7tV9ErFI/receipt.json`.

The same exact-head run created four private candidate worklists
and four private Markdown reviewer worksheets. Verified
cohort accounting: `candidate_count=526`,
`segment_count=532`, with shapes
`SCALAR_EXACT_SOURCE_INTERVAL=269`,
`SCALAR_SOURCE_START_ONLY=250`,
`SCALAR_BOTH_NULL=1`,
`MULTI_SCALAR_BOTH_NULL=6`.
The pinned candidate packet SHA-256 remains
`6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`.

The four private worklist SHA-256 values, independently
returned by the worklist builder and Markdown renderer, are:

| Worklist group | SHA-256 |
|---|---|
| `SCALAR_EXACT_SOURCE_INTERVAL` | `32e167107d9c49c52208c3a17fb7134b80856ee437b72aa3e5c638542307a4e8` |
| `SCALAR_SOURCE_START_ONLY` | `7b9f48e98e4bcd414ac00139c19f934857105b7e58a992dd6aeb5613575ff64d` |
| `SCALAR_BOTH_NULL` | `364b18be9a0ab65db6c8bbec84088ae82df0b21467298c7eb20eacc196bbfb3d` |
| `MULTI_SCALAR_BOTH_NULL` | `168e623bd342773bad13eda20eacd3e1a2539e352c18cc01a5319910e562f9df` |

The run explicitly returned `approved_count=0`,
`reviewed_count=0`,
`business_approval_verified=false`,
`migration_authorized=false`, and `database_mutated=false`.

**Completion is limited to preparation:** files are ready for
documentary inspection by authorized reviewers, not reviewed
or approved. Existing 1,007 blocked cases stay blocked,
all 526 candidates still await human authorization, and no
write/migration has been performed. The last fresh IAP
READ ONLY rehearsal owner baseline was `MATCHED` in
Batch XXXIII; this Batch XXXIV execution did **not**
repeat that live owner check. Before any future migration
authorization the current owner data must be requalified
again. Do not expose private cases/worksheets on GitHub or
chat. PR #754 and #752 remain Draft.

This commit records documentation only, so the already
verified source SHA does not need new WSL regression.


## Batch XXXV — separate evidence-bound reviewer register (not a migration approval)

Batch XXXIV was verified with **405/405 offline tests PASS** at
`6c2e3f368d02f0dc851d4501f71dc005250d2abb`, and
all four candidate groups and worksheets were created.
The worklists contain **0 reviewer conclusions**.

New Batch XXXV only adds the ability to initialize a private,
empty 526-candidate human review register; audit manually
submitted documentary findings; and validate a maximum 60
new findings into a separate non-overwriting successor register.
Each supported source visit interval requires separate primary
minute/visit evidence tied to its visit ordinal. Reviewers may
also record `CONTRADICTORY_EVIDENCE` or
`INSUFFICIENT_EVIDENCE` without assigning dates.
This is intentionally **distinct** from the previously
built 892-conflict adjudication register. It never
changes candidate state to approved or authorizes migration.

See `docs/INSPECTION_PERIOD_CANDIDATE_HUMAN_REVIEWS_20261207.md`
for the exact source and reviewer evidence contract.
**WSL QA for Batch XXXV remains pending**; the last
verified count is 405 PASS. No reviewer evidence has been
received, so no conclusions can be legitimately populated.
