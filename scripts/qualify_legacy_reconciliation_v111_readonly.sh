#!/usr/bin/env bash
# V111: run ONLY from pinned temporary checkout. Never upgrade a real database.
set -Eeuo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1
ROOT="$(pwd -P)"
SNAP_SHA="$1"
ACTIVE="/opt/gxp/src/GXP-QLCL"
PY="/opt/gxp/current-venv/bin/python"
SNAP="$ROOT/artifacts/phase3c/legacy_snapshot.json"
exec 9>/tmp/gxp-v111-readonly.lock
flock -n 9 || { echo "BLOCKED=V111_ANOTHER_RUN"; exit 2; }
test -x "$PY" && test -d "$ACTIVE/.git" || { echo "BLOCKED=V111_ENVIRONMENT"; exit 2; }
test -f "$SNAP" && test "$(sha256sum "$SNAP" | cut -d' ' -f1)" = "$SNAP_SHA" || {
  echo "BLOCKED=V111_SNAPSHOT_HASH"; exit 2;
}
ga() { git -c safe.directory="$ACTIVE" -C "$ACTIVE" "$@"; }
BEFORE_HEAD="$(ga rev-parse HEAD)"
BEFORE_STATUS="$(ga status --porcelain=v1 --untracked-files=all | sha256sum | cut -d' ' -f1)"
BEFORE_DIFF="$(ga diff HEAD | sha256sum | cut -d' ' -f1)"
PRIVATE="$(mktemp -d /tmp/gxp-v111-private.XXXXXXXX)"
cleanup() {
  rc=$?
  trap - EXIT
  AFTER_HEAD="$(ga rev-parse HEAD 2>/dev/null || true)"
  AFTER_STATUS="$(ga status --porcelain=v1 --untracked-files=all 2>/dev/null | sha256sum | cut -d' ' -f1)"
  AFTER_DIFF="$(ga diff HEAD 2>/dev/null | sha256sum | cut -d' ' -f1)"
  if [[ "$BEFORE_HEAD" == "$AFTER_HEAD" && "$BEFORE_STATUS" == "$AFTER_STATUS" &&
        "$BEFORE_DIFF" == "$AFTER_DIFF" ]]; then
    echo "V111_ACTIVE_RELEASE=UNCHANGED"
  else
    echo "BLOCKED=V111_ACTIVE_RELEASE_DRIFT"
    rc=2
  fi
  rm -rf -- "$PRIVATE"
  exit "$rc"
}
trap cleanup EXIT

echo "=== V111 DISPOSABLE SCHEMA QUALIFICATION ==="
PYTHONPATH="$ROOT" "$PY" -B - "$ROOT" <<'PY'
import importlib.util
import sys
from pathlib import Path
from sqlalchemy.exc import DatabaseError
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from backend.app.db.models import Base
from backend.app.db.models.legacy_reconciliation import REVIEW_ROUTE_CODES, EVENT_TYPES

root=Path(sys.argv[1])
for path in (
    root/"backend/app/db/models/legacy_reconciliation.py",
    root/"migrations/versions/20261209_0035_legacy_reconciliation_review_ledger.py",
    root/"tools/audit_legacy_storage_ledger_v111_readonly.py",
    root/"tests/test_legacy_reconciliation_ledger_v111_schema.py",
    root/"tests/test_audit_legacy_storage_ledger_v111_readonly.py",
):
    compile(path.read_bytes(),str(path),"exec")
print("V111_SYNTAX=PASS")
p=root/"migrations/versions/20261209_0035_legacy_reconciliation_review_ledger.py"
spec=importlib.util.spec_from_file_location("v111_draft",p)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
assert m.revision=="20261209_0035" and m.down_revision=="20261125_0034"
assert len(REVIEW_ROUTE_CODES)==6 and len(m.TABLES)==3
assert "APPROVED" not in EVENT_TYPES and "MIGRATED" not in EVENT_TYPES
assert set(m.TABLES).issubset(Base.metadata.tables)
print("V111_MODEL_MIGRATION_CONTRACT=PASS")
engine=sa.create_engine("sqlite+pysqlite:///:memory:")
with engine.begin() as conn:
    conn.exec_driver_sql("PRAGMA foreign_keys=ON")
    for table in ("case","site","app_user"):
        conn.exec_driver_sql('CREATE TABLE "'+table+'" (id VARCHAR(36) PRIMARY KEY)')
        conn.execute(sa.text('INSERT INTO "'+table+'" (id) VALUES (:x)'),{"x":table+"-id"})
    with Operations.context(MigrationContext.configure(conn)):
        m.upgrade()
    assert all(t in sa.inspect(conn).get_table_names() for t in m.TABLES)
    assert len(conn.execute(sa.text(
        "SELECT name FROM sqlite_master WHERE type='trigger' AND "
        "(name LIKE 'trg_legacy_reconciliation_%' "
        "OR name = 'trg_legacy_review_event_insert_chain')"
    )).all())==7
    conn.execute(sa.text("""
      INSERT INTO legacy_reconciliation_review
      (id,case_id,site_id,source_snapshot_sha256,evidence_route,opened_by_user_id)
      VALUES ('test-review','case-id','site-id',:sha,
      'EXACT_IDENTITY_FOLDER_METADATA_ONLY','app_user-id')
    """),{"sha":"a"*64})
    try:
        with conn.begin_nested():
            conn.execute(sa.text("UPDATE legacy_reconciliation_review SET intake_version=2"))
    except DatabaseError:
        pass
    else:
        raise AssertionError("Append-only UPDATE unexpectedly succeeded")
    assert conn.scalar(sa.text(
        "SELECT intake_version FROM legacy_reconciliation_review"
    ))==1
engine.dispose()
print("V111_DISPOSABLE_SQLITE_SCHEMA=PASS")
print("V111_DISPOSABLE_APPEND_ONLY=PASS")
print("V111_REAL_DATABASE_MIGRATION=NOT_RUN")
PY

if "$PY" -B -c 'import pytest' >/dev/null 2>&1; then
  PYTHONPATH="$ROOT" timeout -k 5s 100s "$PY" -B -m pytest -q \
    -p no:cacheprovider \
    tests/test_legacy_reconciliation_ledger_v111_schema.py \
    tests/test_audit_legacy_storage_ledger_v111_readonly.py \
    >"$PRIVATE/pytest.private" 2>&1 || {
      echo "BLOCKED=V111_PYTEST_FAILED"; exit 2;
    }
  echo "V111_DISPOSABLE_PYTEST=PASS"
else
  echo "V111_DISPOSABLE_PYTEST=NOT_INSTALLED_CI_REQUIRED"
fi

echo "=== V111 READ-ONLY SOURCE QUALIFICATION ==="
set +e
timeout -k 5s 240s sudo -n env "PYTHONPATH=$ROOT" \
  "PYTHONDONTWRITEBYTECODE=1" "$PY" -B \
  -m tools.audit_legacy_storage_ledger_v111_readonly \
  --snapshot "$SNAP" --snapshot-sha256 "$SNAP_SHA" \
  --runtime-env /etc/gxp/runtime.env >"$PRIVATE/probe.private" 2>&1
rc=$?
set -e
if [[ "$rc" -ne 0 ]]; then
  "$PY" -B - "$PRIVATE/probe.private" "$rc" <<'PY'
import re,sys
from pathlib import Path
raw=Path(sys.argv[1]).read_text(encoding="utf-8",errors="replace")
codes=re.findall(r"BLOCKED=V1(?:0[2-9]|1[01])_[A-Z0-9_]+",raw)
print("BLOCKED=V111_TIMEOUT" if int(sys.argv[2]) in (124,137)
      else codes[-1] if codes else "BLOCKED=V111_RUNTIME_FAILED")
PY
  exit 2
fi
echo "V111_RUNTIME_EXECUTION=COMPLETED"

"$PY" -B - "$PRIVATE/probe.private" <<'PY'
import json,sys
from pathlib import Path
try:
    lines=Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    assert len(lines)==1
    r=json.loads(lines[0])
    assert isinstance(r,dict)
except Exception:
    print("BLOCKED=V111_OUTPUT_SHAPE")
    raise SystemExit(2)
expected={
  "schema":"gxp-legacy-v111-draft-ledger-contract/v1",
  "source_cases":1496,"scoped_cases":144,"p3_not_probed":748,
  "decision_metadata_rows_scanned":1220,
  "draft_ledger_schema_revision":"20261209_0035",
  "draft_ledger_table_count":3,
  "ledger_state_is_intake_only":True,
  "verified_document_status_supported_by_draft":False,
  "approval_or_migration_event_supported_by_draft":False,
  "ledger_revision_applied_by_this_run":False,
  "ledger_rows_inserted_by_this_run":0,
  "migration_execution_path_enabled":False,
  "live_database_schema_checked_by_this_run":False,
  "reconciliation_approval_permissions_installed":False,
  "reviewer_approver_separation_enforced_live":False,
  "storage_binding_write_gate_enabled":False,
  "additional_sql_queries_after_v110":0,
  "additional_smb_calls_after_v110":0,
  "additional_document_content_reads_after_v110":0,
  "database_writes":0,"storage_bindings_written":0,
  "document_binaries_opened":False,
}
if any(r.get(k)!=v for k,v in expected.items()):
    print("BLOCKED=V111_SAFETY_INVARIANT")
    raise SystemExit(2)
routes={
  "EXACT_IDENTITY_FOLDER_METADATA_ONLY":112,
  "OTHER_CASE_SAME_SITE_NEEDS_INDEPENDENT_LINEAGE":2,
  "KT_NOT_IN_FROZEN_OWNER_COHORT":1,
  "SITE_ONLY_WITHOUT_KT":1,
  "NO_SITE_TOKEN_IN_APPROVED_YEARS":25,
  "SOURCE_YEAR_NOT_ACCESSIBLE":3,
}
if r.get("review_workflow_intake_proposals_disjoint")!=routes:
    print("BLOCKED=V111_ROUTE_PARTITION")
    raise SystemExit(2)
print("V111_AGGREGATE="+json.dumps({
  "review_routes":routes,"decision_metadata_rows_scanned":1220,
  "draft_table_count":3,"review_proposals":144,
  "rows_persisted":0,"authorized_mutations":0,
  "migration_applied":False,
},sort_keys=True))
print("V111_V110_BASELINE=PASS")
print("V111_DRAFT_LEDGER_SCHEMA_GATES=PASS")
print("V111_NO_APPROVAL_OR_MIGRATION=PASS")
print("V111_QUALIFICATION=PASS_READONLY_DRAFT_LEDGER_ONLY")
print("V111_DATABASE_WRITES=0")
print("V111_STORAGE_WRITES=0")
print("V111_DOCUMENT_CONTENT_READS=0")
PY
