#!/usr/bin/env bash
# Run only from a pinned disposable checkout; no database mutations.
set -Eeuo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1
ROOT="$(pwd -P)"
PY="/opt/gxp/current-venv/bin/python"
ACTIVE="/opt/gxp/src/GXP-QLCL"
test "$(git rev-parse HEAD)" = "$1" || { echo "BLOCKED=V116_CANDIDATE_CHANGED"; exit 2; }
test "$(sha256sum artifacts/phase3c/legacy_snapshot.json | cut -d' ' -f1)" = "$2" || {
  echo "BLOCKED=V116_SNAPSHOT_HASH"; exit 2;
}
test -x "$PY" && test -d "$ACTIVE/.git" || { echo "BLOCKED=V116_VM_ENV"; exit 2; }
exec 9>/tmp/gxp-v116-readonly.lock
flock -n 9 || { echo "BLOCKED=V116_CONCURRENT_AUDIT"; exit 2; }
ga() { git -c safe.directory="$ACTIVE" -C "$ACTIVE" "$@"; }
BEFORE_HEAD="$(ga rev-parse HEAD)"
BEFORE_STATUS="$(ga status --porcelain=v1 --untracked-files=all | sha256sum | cut -d' ' -f1)"
BEFORE_DIFF="$(ga diff HEAD | sha256sum | cut -d' ' -f1)"
TMP="$(mktemp -d /tmp/gxp-v116.XXXXXXXX)"
cleanup() {
  rc=$?
  trap - EXIT
  AFTER_HEAD="$(ga rev-parse HEAD 2>/dev/null || true)"
  AFTER_STATUS="$(ga status --porcelain=v1 --untracked-files=all 2>/dev/null | sha256sum | cut -d' ' -f1)"
  AFTER_DIFF="$(ga diff HEAD 2>/dev/null | sha256sum | cut -d' ' -f1)"
  if [[ "$BEFORE_HEAD" == "$AFTER_HEAD" && "$BEFORE_STATUS" == "$AFTER_STATUS" &&
        "$BEFORE_DIFF" == "$AFTER_DIFF" ]]; then
    echo "V116_ACTIVE_RELEASE=UNCHANGED"
  else
    echo "BLOCKED=V116_ACTIVE_RELEASE_DRIFT"
    rc=2
  fi
  rm -rf -- "$TMP"
  exit "$rc"
}
trap cleanup EXIT
echo "V116_CANDIDATE_PIN=PASS"
echo "V116_SNAPSHOT_SHA=PASS"

PYTHONPATH="$ROOT" "$PY" -B - <<'PY'
from pathlib import Path
for path in (
  "tools/audit_legacy_reconciliation_privileges_v116_readonly.py",
  "tests/test_audit_legacy_reconciliation_privileges_v116_readonly.py",
  "backend/app/db/models/legacy_reconciliation.py",
):
    compile(Path(path).read_bytes(),path,"exec")
print("V116_SYNTAX=PASS")
PY

if "$PY" -B -c 'import pytest' >/dev/null 2>&1; then
  PYTHONPATH="$ROOT" timeout -k 5s 60s "$PY" -B -m pytest \
    tests/test_audit_legacy_reconciliation_privileges_v116_readonly.py \
    -q -p no:cacheprovider >"$TMP/pytest.private" 2>&1 || {
      echo "BLOCKED=V116_PYTEST_FAILED"; exit 2;
    }
  echo "V116_PYTEST=PASS"
else
  echo "V116_PYTEST=NOT_INSTALLED_CI_REQUIRED"
fi

set +e
timeout -k 5s 45s sudo -n env "PYTHONPATH=$ROOT" \
  "PYTHONDONTWRITEBYTECODE=1" "$PY" -B \
  -m tools.audit_legacy_reconciliation_privileges_v116_readonly \
  --runtime-env /etc/gxp/runtime.env >"$TMP/audit.private" 2>&1
RC=$?
set -e
if [[ "$RC" -ne 0 ]]; then
  "$PY" -B - "$TMP/audit.private" "$RC" <<'PY'
import re,sys
from pathlib import Path
raw=Path(sys.argv[1]).read_text(encoding="utf-8",errors="replace")
codes=re.findall(r"BLOCKED=V116_[A-Z0-9_]+",raw)
print("BLOCKED=V116_TIMEOUT" if int(sys.argv[2]) in (124,137)
      else codes[-1] if codes else "BLOCKED=V116_AUDIT_FAILED")
PY
  exit 2
fi

"$PY" -B - "$TMP/audit.private" <<'PY'
import json,sys
from pathlib import Path
try:
    lines=Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    assert len(lines)==1
    r=json.loads(lines[0])
    assert isinstance(r,dict)
except Exception:
    print("BLOCKED=V116_OUTPUT_INVALID")
    raise SystemExit(2)
checks={
    "schema":"gxp-legacy-v116-runtime-privilege-inventory/v1",
    "source_database":"rehearsal_only",
    "expected_revision":"20261125_0034",
    "transaction_read_only":True,
    "migration_applied":False,
    "permission_changes":0,
    "tables_modified":0,
    "database_writes":0,
    "documents_read":0,
    "smb_calls":0,
    "operator_identity_exported":False,
}
if any(r.get(k)!=v for k,v in checks.items()):
    print("BLOCKED=V116_INVARIANT")
    raise SystemExit(2)
fields=(
    "ledger_status","ledger_table_count_present","runtime_role_privileged",
    "runtime_role_elevated_flags_count","runtime_role_has_schema_create",
    "ledger_owner_or_mutation_privilege_risk",
    "storage_binding_table_present","storage_binding_runtime_owner",
    "storage_binding_runtime_write_permission_count",
)
print("V116_AGGREGATE="+json.dumps({k:r[k] for k in fields},sort_keys=True))
print("V116_CATALOG_READONLY=PASS")
print("V116_DATABASE_WRITES=0")
print("V116_PERMISSION_CHANGES=0")
print("V116_STORAGE_WRITES=0")
print("V116_DOCUMENT_CONTENT_READS=0")
PY
