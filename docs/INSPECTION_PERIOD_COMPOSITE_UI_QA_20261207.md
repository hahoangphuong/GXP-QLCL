# Batch XXXIX — Backend/frontend composite integration gate (07/12/2026)

**Status:** implementation committed, **not yet qualified on WSL**.
Both PRs remain Draft. This is not deployment or browser/OIDC UAT.

## Actual frontend → backend wiring verified in source

At frontend PR #752, commit
`bd9a4b5edbcc1b45ce834b471419873cade74928`:

1. `frontend/src/features/search/CaseInspectionWorkspace.tsx` owns
   the ordered multi-visit editor. Save calls
   `onInspectionPeriodSegmentsSave({ expected_version, segments })`.
   Read display draws only `inspection.inspection_period_segments`,
   not old `inspected_on` scalar columns.
2. `frontend/src/pages/SearchPage.tsx` passes
   `handleInspectionPeriodSegmentsSave` to the editor and calls the
   API client `upsertInspectionPeriodSegments`.
3. `frontend/src/lib/api.ts` issues
   **PUT `/cases/{case_id}/outcome/period-segments`**.
4. Backend PR #754, `backend/app/api/routers/workflow.py`,
   registers the same route with an
   `InspectionPeriodSegmentsUpsertRequest` and
   `InspectionOutcomeRead` response.
5. `backend/app/services/catalog.py` reads ordered canonical segments
   and emits `inspection_period_edit_readiness` and
   `outcome_row_version` to the Case workspace.

This mapping was established by examining the exact code on both
branches, not by assuming a UI request had succeeded.

## Work delivered in this batch

- Extended the actual FastAPI ASGI regression (header-stub / synthetic
  SQLite) to test **write → GET Case workspace → read back**: two
  ordered visits, stable unique segment IDs, exact version, editable
  readiness and no fabricated scalar envelope.
- Added source-unclassified historical case regression: an old
  scalar `inspected_on` may be present, but when
  `inspection_period_state=NULL`, canonical visits must remain
  empty, edit readiness unavailable, and PUT 409 with no write.
- Added read-only `reader` Case workspace regression showing
  `inspection_period_edit_readiness.available=false` and
  `reason_code=missing_permission`.
- Added `tools/run_inspection_period_combined_ui_qa.sh`: disposable
  `git clone --shared`, backend HEAD **exact SHA**, and a
  **no-commit, no-FF** merge of exact frontend PR SHA. Fail closed on
  conflict, never alter either real branch. Requires an available
  offline pnpm dependency cache and runs TypeScript typecheck,
  selected frontend period/parity/processing/App tests, and frontend
  production build. It never deploys or starts a DB.
- Added shell syntax, invalid-SHA and isolation/regression guards,
  included in the focused backend QA.

The combined check **is not** a live browser screenshot, a
Google OIDC identity verification or an authenticated deployment.
It tests coexistence of the two source branches and the frontend
build/test contract with synthetic data.

## Operator exact-head qualification

Operator must first fetch both PR heads into their local checkout
before invoking the composite tool. Let `BACKEND_SHA` and
`FRONTEND_SHA` be the exact pinned 40-character commits. In a
disposable detached backend clone run:

```bash
unset DATABASE_URL GXP_QA_SHADOW_SNAPSHOT GXP_QA_SHADOW_REPLAY
export GXP_QA_PYTHON="$HOME/.venvs/gxp-qlcl-qa/bin/python"
bash tools/local_inspection_period_qa.sh focused "$BACKEND_SHA"
bash tools/run_inspection_period_ephemeral_postgres_qa.sh "$BACKEND_SHA"
bash tools/run_inspection_period_combined_ui_qa.sh "$BACKEND_SHA" "$FRONTEND_SHA"
```

Do not claim PASS until all three commands return exit code 0.
The integration script rejects a missing SHA, conflicts, non-root
violation, existing DB URL, missing pnpm and missing offline deps
rather than accessing external services or merging PRs.

## Outstanding release boundaries

- **526** source and owner candidates and **532** source visits still
  require documentary review and explicit approval.
- **1,007** historical rows remain blocked.
- No rehearsal or production writes, no migration and no deploy.
- UI PR #752 and backend PR #754 both remain Draft.
- Browser UAT against a controlled synthetic Case with authenticated
  identity remains a separate, not-yet-performed gate.
