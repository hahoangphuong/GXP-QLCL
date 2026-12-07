#!/usr/bin/env bash
# Offline exact-HEAD evidence for historical inspection-period backend.
# Focused mode makes NO network calls and writes NO database.
# Postgres mode is opt-in and writes only to an isolated disposable local test schema.
set -Eeuo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1

MODE="${1:-focused}"
EXPECTED_SHA="${2:-}"
if [[ ! "$MODE" =~ ^(focused|postgres|full)$ || ! "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash tools/local_inspection_period_qa.sh focused|postgres|full EXPECTED_40_HEX_COMMIT_SHA" >&2
  exit 2
fi

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
CURRENT="$(git rev-parse HEAD)"
if [[ "$CURRENT" != "$EXPECTED_SHA" ]]; then
  echo "BLOCKED=HEAD_MISMATCH expected=$EXPECTED_SHA actual=$CURRENT" >&2
  exit 2
fi
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "BLOCKED=TRACKED_WORKTREE_DIRTY; do not test a mixed SHA" >&2
  exit 2
fi

if [[ -n "${GXP_QA_PYTHON:-}" ]]; then
  PYTHON="$GXP_QA_PYTHON"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
else
  PYTHON="$(command -v python3 || true)"
fi
if [[ -z "$PYTHON" ]] || ! "$PYTHON" -B -m pytest --version >/dev/null 2>&1; then
  echo "BLOCKED=PYTEST_NOT_INSTALLED; prepare Python 3.12 and dependencies on WSL first" >&2
  exit 2
fi

RUN_ROOT="${GXP_QA_REPORT_DIR:-$HOME/gxp-qa-receipts/inspection-period}"
mkdir -p "$RUN_ROOT"
RUN="$(mktemp -d "$RUN_ROOT/${CURRENT:0:12}-${MODE}-XXXXXXXX")"
LOG="$RUN/pytest.log"
echo "QA_MODE=$MODE"
echo "QA_HEAD=$CURRENT"
echo "QA_RECEIPT_DIR=$RUN"
"$PYTHON" --version
"$PYTHON" -B -m pytest --version

TEST_ARGS=(
  tests/test_inspection_periods.py
  tests/test_inspection_period_draft_admission.py
  tests/test_inspection_period_http_asgi_contract.py
  tests/test_inspection_period_composite_ui_script.py
  tests/test_inspection_period_cached_child_refresh.py
  tests/test_plan_inspection_period_segment_reconciliation.py
  tests/test_materialize_inspection_period_segments.py
  tests/test_audit_inspection_period_scalar_morphology.py
  tests/test_audit_inspection_period_owner_bound_iap.py
  tests/test_inspection_period_disposable_postgres_guard.py
  tests/test_inspection_period_ephemeral_pg_script.py
  tests/test_shadow_replay_inspection_periods.py
  tests/test_inspection_period_decision_dossier.py
  tests/test_verify_inspection_period_decision_dossier.py
  tests/test_inspection_period_blocked_review_queue.py
  tests/test_analyze_inspection_period_end_as_start.py
  tests/test_analyze_inspection_period_year_cohorts.py
  tests/test_audit_inspection_period_historic_import_expression.py
  tests/test_audit_inspection_period_import_provenance_iap.py
  tests/test_discover_inspection_historic_import_receipts_iap.py
  tests/test_discover_inspection_alternate_import_roots_iap.py
  tests/test_build_inspection_period_scalar_decision_packets.py
  tests/test_verify_inspection_period_human_adjudications.py
  tests/test_manage_inspection_period_review_batch.py
  tests/test_render_inspection_period_review_batch.py
  tests/test_build_inspection_period_candidate_review.py
  tests/test_analyze_inspection_period_candidate_shapes.py
  tests/test_build_inspection_period_candidate_worklists.py
  tests/test_render_inspection_period_candidate_worklists.py
  tests/test_verify_inspection_period_candidate_human_reviews.py
)
if [[ "$MODE" == "postgres" ]]; then
  if [[ "${GXP_QA_DISPOSABLE_POSTGRES:-}" != "YES_DISPOSABLE_ONLY" ]]; then
    echo "BLOCKED=POSTGRES_SUITE_REQUIRES_DISPOSABLE_OPT_IN" >&2
    exit 2
  fi
  "$PYTHON" -B - <<'PY'
import os
from sqlalchemy.engine import make_url
raw = os.environ.get("DATABASE_URL", "")
if not raw:
    raise SystemExit("BLOCKED=DATABASE_URL_REQUIRED")
url = make_url(raw)
if (not url.drivername.startswith("postgresql")
        or url.database != "gxp_qlcl_test"
        or url.host not in {"127.0.0.1", "localhost"}):
    raise SystemExit("BLOCKED=NOT_LOCAL_DISPOSABLE_POSTGRES")
print("DISPOSABLE_DB=localhost/gxp_qlcl_test")
PY
  TEST_ARGS=(tests/test_inspection_period_disposable_postgres.py)
fi

if [[ "$MODE" == "full" ]]; then
  if [[ "${GXP_QA_DISPOSABLE_POSTGRES:-}" != "YES_DISPOSABLE_ONLY" ]]; then
    echo "BLOCKED=FULL_SUITE_REQUIRES_EXPLICIT_DISPOSABLE_POSTGRES" >&2
    exit 2
  fi
  # Never allow the full tests to touch a live, rehearsal or production DB.
  "$PYTHON" -B - <<'PY'
import os
from sqlalchemy.engine import make_url
url_text = os.environ.get("DATABASE_URL", "")
if not url_text:
    raise SystemExit("BLOCKED=DATABASE_URL_REQUIRED")
url = make_url(url_text)
if url.database != "gxp_qlcl_test" or url.host not in {"127.0.0.1", "localhost"}:
    raise SystemExit("BLOCKED=NOT_LOCAL_DISPOSABLE_POSTGRES")
print("DISPOSABLE_DB=localhost/gxp_qlcl_test")
PY
  TEST_ARGS=(tests)
fi

set +e
"$PYTHON" -B -m pytest -q -p no:cacheprovider "${TEST_ARGS[@]}" >"$LOG" 2>&1
TEST_EXIT=$?
set -e

# Fail closed if test execution modified tracked source or HEAD.
if [[ "$(git rev-parse HEAD)" != "$EXPECTED_SHA" ]] ||
   ! git diff --quiet || ! git diff --cached --quiet; then
  TEST_EXIT=2
  echo "BLOCKED=CODE_CHANGED_DURING_QA" >>"$LOG"
fi

GXP_QA_HEAD="$CURRENT" GXP_QA_MODE="$MODE" GXP_QA_EXIT="$TEST_EXIT" \
GXP_QA_LOG="$LOG" GXP_QA_RUN="$RUN" "$PYTHON" -B - <<'PY'
import hashlib
import json
import os
import re
from pathlib import Path

data = Path(os.environ["GXP_QA_LOG"]).read_bytes()
content = data.decode("utf-8", errors="replace")
totals = re.findall(r"(?m)^.*?(?:(\d+) passed|(?:\d+) failed|(?:\d+) skipped).*? in [0-9.]+s\s*$", content)
passed = [int(n) for n in totals if n]
result = {
    "schema_version": "gxp-local-qa-receipt/v1",
    "source": "local_unattested_execution",
    "head_sha": os.environ["GXP_QA_HEAD"],
    "mode": os.environ["GXP_QA_MODE"],
    "pytest_exit_code": int(os.environ["GXP_QA_EXIT"]),
    "passed_count_observed": passed[-1] if passed else None,
    "pytest_log_sha256": hashlib.sha256(data).hexdigest(),
    "postgres_integration_verified": (os.environ["GXP_QA_MODE"] == "postgres" and int(os.environ["GXP_QA_EXIT"]) == 0),
    "source_snapshot_verified": False,
    "github_required_checks_replaced": False,
}
Path(os.environ["GXP_QA_RUN"], "receipt.json").write_text(
    json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
print("QA_RECEIPT=" + str(Path(os.environ["GXP_QA_RUN"], "receipt.json")))
print("QA_TEST_EXIT=" + str(result["pytest_exit_code"]))
PY
tail -n 30 "$LOG"
exit "$TEST_EXIT"
