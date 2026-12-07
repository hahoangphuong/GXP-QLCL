# Batch XXXV — Bounded human evidence conclusions for 526 inspection candidates

**State:** source code and synthetic tests added to the Draft QA branch. Exact-HEAD WSL qualification **not yet performed**. Last operator-verified source baseline is **405/405 PASS** at `6c2e3f368d02f0dc851d4501f71dc005250d2abb`.

## Sources verified before this batch

- Private candidate packet: **526 Cases / 532 segments**; digest `6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`.
- Independent candidate source cohort: `0dd0eef17b2359fc843778c96a85b8673b17f73dca7625b040eaf70ef81541f6`.
- Exact scalar interval **269**, source start only **250**, both-null single **1**, two-visit null scalar **6**.
- Four source-pinned worklists and four Markdown reviewer worksheets created and verified at the prior source SHA; **0 actual human reviews, 0 approvals**.
- **1,007 blocked cases** remain outside this candidate workflow.

## Review register

New `tools/verify_inspection_period_candidate_human_reviews.py` manages the strictly **offline** private human-review register. Three mutually exclusive actions:

1. `--initialize-empty`: creates **one new** private `candidate-human-reviews.json` with `entries=[]`. Never overwrites an existing register, never infers a decision.
2. No flag: independently revalidates the private packet against the pinned 526-case SHA, every original source visit and the human entries. Returns counts/digests only.
3. `--review-additions` together with `--next-register`: accepts **1–60 manually authored review entries**, tied to the *exact SHA of the previous register*, validates the combined register, and creates a **new successor**. This does not edit the original register or any source/owner data. If the base SHA, case identity, date evidence, reviewer metadata, or input permissions are invalid, fails closed without creating the successor.

Supported review conclusion codes are:

- `SOURCE_VISITS_SUPPORTED`: the reviewer asserts **every original source visit interval**, exactly as in the source packet, based on documentary evidence. Must supply one matching `confirmed_visits` item per source ordinal, with valid start/end and strictly non-overlapping intervals.
- `CONTRADICTORY_EVIDENCE`: available documents conflict; **`confirmed_visits=null`**.
- `INSUFFICIENT_EVIDENCE`: the evidence is insufficient; **`confirmed_visits=null`**.

**None of these codes is a business approval or authority to migrate.** `SOURCE_VISITS_SUPPORTED` is merely a reviewer-reported source/date finding. In particular, a reviewer cannot approve based on technical scalar morphology alone.

## One complete human entry schema

Within the private additions file, each reviewed entry has exactly:

- `legacy_inspection_id`, `case_id`, `outcome_id`: must match the pinned candidate source.
- `decision`: one of the three exact conclusion codes above.
- `confirmed_visits`: exact list of `{ordinal, started_on, ended_on}` for a supported source-visit conclusion, otherwise `null`. All dates in machine-readable **YYYY-MM-DD** (readable worksheets remain `dd/mm/yyyy`).
- `reviewer_reference`, `reviewed_on`, `rationale`: mandatory dated reviewer identity/reference and reason.
- `evidence`: 1–20 distinct items, each with exactly `type`, `reference`, `location`, `observed_on`, and **`visit_ordinal`**. Evidence type must be in the existing allowable set: `INSPECTION_DECISION`, `INSPECTION_MINUTES`, `VISIT_RECORD`, `FORMAL_AMENDMENT`, `OTHER_PRIMARY_RECORD`.

For `SOURCE_VISITS_SUPPORTED`, at least **two evidence types** are needed. Crucially, **each original visit ordinal** must have at least one directly linked `INSPECTION_MINUTES` or `VISIT_RECORD` evidence item. Supporting inspection decisions may have a null `visit_ordinal`. A single minutes record attributed to visit 1 cannot substantiate visit 2 without its own linked primary record.

The tool checks the declared references and dates for consistency with the pinned source. It **cannot check document authenticity**, reviewer legal authority, actual original minutes contents or whether the source dates are materially correct. Its permanent aggregate receipt retains:

`business_approval_verified=false`,
`owner_freshness_verified=false`,
`source_owner_requalification_required=true`,
`migration_authorized=false`,
`database_mutated=false`.

## First operator action, after combined offline QA PASS

Only initialize the empty register:

```bash
OUT="$HOME/gxp-inspection-review.Q9haysrw"
python -B -m tools.verify_inspection_period_candidate_human_reviews \
  --private-candidates "$OUT/candidate-review-packets.json" \
  --candidate-summary "$OUT/candidate-review-summary.json" \
  --human-reviews "$OUT/candidate-human-reviews.json" \
  --initialize-empty
```

This step creates **zero** human conclusions and requires **no evidence records**. Never run the initializer again if a file already exists. Private source and register files must remain mode **0600** under directory **0700**. Never upload source packets, reviewer details, or registers into the repository, chat or public services.

## Later authorized manual review only (not part of QA)

A qualified reviewer can create a separate private `candidate-review-additions-01.json`, containing:

```json
{
  "schema_version": "gxp-inspection-period-candidate-human-review-additions/v1",
  "source_private_candidate_sha256": "6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7",
  "base_register_sha256": "SHA256_OF_ACTUAL_BASE_REGISTER",
  "entries": []
}
```

The `entries` above is **intentionally empty** as a non-operational schema illustration; commit with zero entries is blocked. Source-bound Case/Outcome, exact visit intervals and all documentary references must be manually supplied by an authorized reviewer, never fabricated by scripts. The reviewer can then validate the additions into a new register:

```bash
python -B -m tools.verify_inspection_period_candidate_human_reviews \
  --private-candidates "$OUT/candidate-review-packets.json" \
  --candidate-summary "$OUT/candidate-review-summary.json" \
  --human-reviews "$OUT/candidate-human-reviews.json" \
  --review-additions "$OUT/candidate-review-additions-01.json" \
  --next-register "$OUT/candidate-human-reviews-v2.json"
```

No approval action, apply option, DB query, migration script, or external connection is implemented. Any later migration would need **separate explicit business authorization**, a fresh owner requalification, and a different transaction safety design.

PR #754 and Codex UI PR #752 stay Draft; no deploy or merge occurs in this batch.


## Batch XXXV — WSL first qualification failure and owner-level fix (07/12/2026)

The operator ran exact HEAD `1ec09a2d7f3f759aa7827747f89a28b56142b605`.
The focused QA result was **438 PASS / 7 FAIL** (`QA_TEST_EXIT=1`).
The failure occurred **before** initialization of the real private candidate
review register, so there is no evidence of any newly created human
review record, successor register, database write or migration.

**Root cause:** Python evaluated
`def empty_register(source_sha=PINNED_PRIVATE_REVIEW_SHA)` at function
definition time. Test fixtures replace the cohort's pinned SHA at runtime,
but `empty_register()` continued to stamp the original production SHA
into synthetic registers. That caused the preflight
`BLOCKED=PERIOD_CANDIDATE_REVIEW_SCHEMA` and seven cascading failures
in initialization/successor/negative tests. It was a **wrong source
binding in the register owner**, not evidence that the seven records
were incorrectly adjudicated (there are no actual reviewer records).

**Fix:** `empty_register(source_sha=None)` resolves
`PINNED_PRIVATE_REVIEW_SHA` at invocation time unless an explicit
SHA is provided. The unchanged real production pin remains
`6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`.
No fallback, weakened source verification, hardcoded test SHA,
database changes or automatic review has been introduced.

Two additional regression tests explicitly check live default SHA
binding and an end-to-end synthetic initialization → human additions
→ immutable successor flow with multi-visit source evidence.
The preexisting seven tests remain present and must be rerun as part
of **one focused QA suite on the final exact commit** before any real
register initialization.

**New code is not yet verified on WSL**. The 405-test Batch XXXIV
remains the last fully verified source baseline. The 438 PASS/7 FAIL
run is a failed qualification, not a release. Do not initialize the
private register or promote/migrate any case until focused QA exits 0.


## Batch XXXV — final WSL verification of corrected source binding (07/12/2026)

The operator ran the exact commit
`4ac61228bbf79626e00742896d1bea339f9c706a`
on WSL. **447/447 focused offline tests PASS**,
0 failures, 5.33 seconds. QA receipt:
`/home/phuong/gxp-qa-receipts/inspection-period/4ac61228bbf7-focused-nWY2S3Wz/receipt.json`.

The post-QA initialization-or-verification step returned a
valid **empty** private 526-candidate human-review register:

- `candidate_count=526`
- `reviewed_count=0`, `unreviewed_count=526`
- `review_conclusion_counts={}`
- `source_private_candidate_sha256=6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7`
- `human_register_sha256=8d49cd1615cab2e6820e1b03c6d16da1431d403846e5d1aedb5106c0a9b9a26f`
- `business_approval_verified=false`
- `owner_freshness_verified=false`
- `source_owner_requalification_required=true`
- `migration_authorized=false`
- `database_mutated=false`

This confirms the previous 7 failures, caused by the
import-time default source SHA binding, no longer appear
in the combined QA. The operational run created or
verified the private register without any conclusions.
The output does not distinguish between creation and
verification of an already existing identical register,
so it must not be used to claim which branch ran.

This is **not** a documentary review or a business approval,
and no database writes or migration occurred. All 526
candidates still await an authorized reviewer; the
1,007 blocked cases remain blocked. Any later decision
must be source-linked to the specific Case/Outcome and
visit ordinal, and any migration would additionally
require fresh owner requalification and formal approval.
PR #754 and #752 remain Draft.

This commit is documentation only; the prior 447-pass
source SHA remains the qualified code commit.
