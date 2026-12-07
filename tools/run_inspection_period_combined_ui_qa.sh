#!/usr/bin/env bash
# Composite source integration of backend PR #754 and frontend PR #752.
# Uses no remote deploy, network, existing database, merge commit, or branch rewrite.
set -Eeuo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1

BACKEND_SHA="${1:-}"
FRONTEND_SHA="${2:-}"
if [[ ! "$BACKEND_SHA" =~ ^[0-9a-f]{40}$ ||
      ! "$FRONTEND_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash tools/run_inspection_period_combined_ui_qa.sh BACKEND_SHA FRONTEND_SHA" >&2
  exit 2
fi
if [[ "$(id -u)" == 0 ]]; then
  echo "BLOCKED=RUN_NON_ROOT" >&2
  exit 2
fi
if [[ -n "${DATABASE_URL:-}" || -n "${GXP_QA_SHADOW_SNAPSHOT:-}" ]]; then
  echo "BLOCKED=DATABASE_OR_PRIVATE_SOURCE_ENV_SET" >&2
  exit 2
fi
ROOT="$(git rev-parse --show-toplevel)"
if [[ "$(git -C "$ROOT" rev-parse HEAD)" != "$BACKEND_SHA" ]]; then
  echo "BLOCKED=BACKEND_SHA_CHANGED" >&2
  exit 2
fi
for SHA in "$BACKEND_SHA" "$FRONTEND_SHA"; do
  git -C "$ROOT" cat-file -e "$SHA^{commit}" || {
    echo "BLOCKED=GIT_OBJECT_NOT_AVAILABLE" >&2
    exit 2
  }
done
if ! git -C "$ROOT" diff --quiet ||
   ! git -C "$ROOT" diff --cached --quiet; then
  echo "BLOCKED=BACKEND_WORKTREE_DIRTY" >&2
  exit 2
fi
if ! command -v pnpm >/dev/null 2>&1; then
  echo "BLOCKED=PNPM_NOT_INSTALLED" >&2
  exit 2
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/gxp-period-composite.XXXXXXXX")"
cleanup() {
  local exit_status="$?"
  trap - EXIT
  rm -rf -- "$TMP"
  exit "$exit_status"
}
trap cleanup EXIT

git clone --shared --quiet --no-checkout "$ROOT" "$TMP/source"
git -C "$TMP/source" checkout --quiet --detach "$BACKEND_SHA"

# No commit and no force: a merge conflict must block, not be auto-resolved.
# The composite checkout exists only for typechecking and frontend tests.
if ! git -C "$TMP/source" merge --no-commit --no-ff "$FRONTEND_SHA" \
        >"$TMP/merge.log" 2>&1; then
  echo "BLOCKED=COMPOSITE_SOURCE_CONFLICT" >&2
  cat "$TMP/merge.log" >&2
  exit 2
fi
if [[ "$(git -C "$TMP/source" rev-parse HEAD)" != "$BACKEND_SHA" ]]; then
  echo "BLOCKED=COMPOSITE_CHANGED_HEAD" >&2
  exit 2
fi
git -C "$TMP/source" diff --cached --check

cd "$TMP/source/frontend"
# Intentionally require an available offline pnpm cache; do not install
# new dependencies from the network or run a deployed app.
export CI=true
export npm_config_offline=true
pnpm install --offline --frozen-lockfile
pnpm typecheck
pnpm exec vitest run \
  src/features/search/CaseInspectionWorkspace.test.tsx \
  src/features/search/CaseInspectionParity.test.tsx \
  src/features/search/CaseProcessingTimeline.test.tsx \
  src/App.test.tsx
pnpm build

cd "$TMP/source"
test "$(git rev-parse HEAD)" = "$BACKEND_SHA"
git diff --cached --check
echo "BACKEND_SHA=$BACKEND_SHA"
echo "FRONTEND_SHA=$FRONTEND_SHA"
echo "COMPOSITE_SOURCE=MERGE_NO_COMMIT"
echo "FRONTEND_TYPECHECK=PASS"
echo "FRONTEND_SELECTED_TESTS=PASS"
echo "FRONTEND_BUILD=PASS"
echo "REHEARSAL_WRITES=NONE"
echo "MERGE_COMMIT_CREATED=NO"
echo "DEPLOYMENT_PERFORMED=NO"
