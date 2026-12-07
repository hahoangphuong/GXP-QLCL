"""Offline syntax and fail-closed contracts for local-only Postgres QA launcher."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/run_inspection_period_ephemeral_postgres_qa.sh"


def test_disposable_launcher_parses_without_postgres():
    result = subprocess.run(["bash", "-n", str(SCRIPT)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_disposable_launcher_refuses_missing_exact_commit_before_any_db_access():
    result = subprocess.run(["bash", str(SCRIPT), "not-a-sha"],
                            cwd=ROOT, capture_output=True, text=True,
                            check=False)
    assert result.returncode == 2
    assert "Usage:" in result.stderr


def test_disposable_launcher_has_isolation_and_cleanup_gates():
    source = SCRIPT.read_text(encoding="utf-8")
    assert 'EXISTING_DATABASE_URL_PRESENT' in source
    assert 'DO_NOT_RUN_AS_ROOT' in source
    assert 'initdb' in source
    assert 'listen_addresses=127.0.0.1' in source
    assert 'gxp_qlcl_test' in source
    assert 'scram-sha-256' in source
    assert 'trap cleanup EXIT' in source
    assert 'rm -rf -- "$TMP"' in source
    assert 'local_inspection_period_qa.sh postgres' in source
    assert 'gcloud' not in source
    assert 'docker run' not in source.lower()
