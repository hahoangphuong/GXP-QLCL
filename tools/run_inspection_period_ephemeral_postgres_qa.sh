#!/usr/bin/env bash
# Opt-in disposable PostgreSQL integration gate; NEVER reuses an existing DB.
# Creates a new non-root local cluster in a private temp directory, runs the
# one PostgreSQL transaction test, and removes the cluster on EXIT.
set -Eeuo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1

EXPECTED_SHA="${1:-}"
if [[ ! "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash tools/run_inspection_period_ephemeral_postgres_qa.sh EXACT_COMMIT_SHA" >&2
  exit 2
fi
if [[ "$(git rev-parse HEAD)" != "$EXPECTED_SHA" ]]; then
  echo "BLOCKED=HEAD_CHANGED" >&2
  exit 2
fi
if [[ "$(id -u)" == 0 ]]; then
  echo "BLOCKED=DO_NOT_RUN_AS_ROOT" >&2
  exit 2
fi
if [[ -n "${DATABASE_URL:-}" ]]; then
  echo "BLOCKED=EXISTING_DATABASE_URL_PRESENT; unset to prevent accidental reuse" >&2
  exit 2
fi

PYTHON="${GXP_QA_PYTHON:-$(command -v python3)}"
if ! "$PYTHON" -B -c 'import sqlalchemy, psycopg, pytest' >/dev/null 2>&1; then
  echo "BLOCKED=PYTHON_TEST_DEPENDENCIES_UNAVAILABLE" >&2
  exit 2
fi

find_pg_bin() {
  local name="$1" candidate
  if command -v "$name" >/dev/null 2>&1; then
    command -v "$name"
    return
  fi
  for candidate in /usr/lib/postgresql/*/bin/"$name"; do
    if [[ -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return
    fi
  done
  echo "BLOCKED=POSTGRES_BINARIES_MISSING:$name (install PostgreSQL locally on WSL, not the VM)" >&2
  return 2
}
INITDB="$(find_pg_bin initdb)"
PG_CTL="$(find_pg_bin pg_ctl)"
CREATEDB="$(find_pg_bin createdb)"
PG_ISREADY="$(find_pg_bin pg_isready)"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/gxp-period-pg.XXXXXXXX")"
PG_STARTED=0
cleanup() {
  local status="$?"
  trap - EXIT
  if [[ "$PG_STARTED" == 1 ]]; then
    # Do not delete data files if the server refuses to stop: leave the
    # private cluster on disk for safe manual recovery instead.
    if ! "$PG_CTL" -D "$TMP/data" -m immediate -w stop >/dev/null 2>&1; then
      echo "BLOCKED=EPHEMERAL_POSTGRES_STOP_FAILED; retained private data at $TMP" >&2
      exit 2
    fi
  fi
  rm -rf -- "$TMP"
  exit "$status"
}
trap cleanup EXIT

# No shell trace: password is a one-time secret, and is not logged.
PASSWORD="$("$PYTHON" -B -c 'import secrets; print(secrets.token_hex(24))')"
printf '%s\n' "$PASSWORD" >"$TMP/password"
PORT="$("$PYTHON" -B - <<'PY'
import socket
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1])
PY
)"

"$INITDB" -D "$TMP/data" -U gxp_qa --pwfile="$TMP/password" \
  --auth-local=trust --auth-host=scram-sha-256 --no-instructions \
  >"$TMP/initdb.log" 2>&1 || {
    echo "BLOCKED=LOCAL_INITDB_FAILED" >&2
    tail -n 12 "$TMP/initdb.log" >&2
    exit 2
  }
# Explicitly bind to loopback; no Cloud VM, Docker daemon or external network.
"$PG_CTL" -D "$TMP/data" -l "$TMP/postgres.log" \
  -o "-c listen_addresses=127.0.0.1 -c port=$PORT -c unix_socket_directories=$TMP" \
  -w start >/dev/null || {
    echo "BLOCKED=LOCAL_POSTGRES_START_FAILED" >&2
    tail -n 12 "$TMP/postgres.log" >&2
    exit 2
  }
PG_STARTED=1
"$PG_ISREADY" -h 127.0.0.1 -p "$PORT" -U gxp_qa >/dev/null
PGPASSWORD="$PASSWORD" "$CREATEDB" -h 127.0.0.1 -p "$PORT" \
  -U gxp_qa gxp_qlcl_test

export GXP_QA_DISPOSABLE_POSTGRES=YES_DISPOSABLE_ONLY
export DATABASE_URL="postgresql+psycopg://gxp_qa:$PASSWORD@127.0.0.1:$PORT/gxp_qlcl_test"
unset PASSWORD
echo "DISPOSABLE_POSTGRES=TEMP_CLUSTER_LOOPBACK_ONLY"
echo "DISPOSABLE_DATABASE=gxp_qlcl_test"
bash tools/local_inspection_period_qa.sh postgres "$EXPECTED_SHA"

if [[ -n "${GXP_QA_SHADOW_SNAPSHOT:-}" ]]; then
  if [[ "${GXP_QA_SHADOW_REPLAY:-}" != "YES_EXPLICIT_SHADOW_ONLY" ]]; then
    echo "BLOCKED=SHADOW_REQUIRES_EXPLICIT_OPT_IN" >&2
    exit 2
  fi
  if [[ ! -f "$GXP_QA_SHADOW_SNAPSHOT" ]]; then
    echo "BLOCKED=SHADOW_SOURCE_NOT_FOUND" >&2
    exit 2
  fi
  "$PYTHON" -B -m tools.shadow_replay_inspection_periods \\
    --snapshot "$GXP_QA_SHADOW_SNAPSHOT" \\
    --baseline docs/inspection-period-rehearsal-baseline-20261206.json
fi

echo "POSTGRES_QUALIFICATION=COMPLETE; TEMP_CLUSTER_REMOVED_ON_EXIT"
