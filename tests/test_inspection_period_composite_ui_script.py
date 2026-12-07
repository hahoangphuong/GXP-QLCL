"""Offline safeguards for disposable frontend/backend combined PR verification."""
from __future__ import annotations

from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/run_inspection_period_combined_ui_qa.sh"


def test_composite_qa_launcher_shell_syntax():
    run = subprocess.run(["bash", "-n", str(SCRIPT)], cwd=ROOT,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr


def test_composite_qa_fails_before_git_when_sha_missing():
    run = subprocess.run(["bash", str(SCRIPT), "not-a-sha", "also-not-a-sha"],
                         cwd=ROOT, capture_output=True, text=True,
                         check=False)
    assert run.returncode == 2
    assert "Usage:" in run.stderr


def test_composite_qa_never_merges_real_branches_or_deploys():
    source = SCRIPT.read_text(encoding="utf-8")
    assert 'merge --no-commit --no-ff "$FRONTEND_SHA"' in source
    assert 'clone --shared --quiet --no-checkout "$ROOT" "$TMP/source"' in source
    assert "BLOCKED=COMPOSITE_SOURCE_CONFLICT" in source
    assert 'pnpm install --offline --frozen-lockfile' in source
    assert 'DATABASE_OR_PRIVATE_SOURCE_ENV_SET' in source
    assert 'trap cleanup EXIT' in source
    assert 'MERGE_COMMIT_CREATED=NO' in source
    assert "git push" not in source
    assert "gcloud" not in source
    assert "firebase deploy" not in source
    assert "docker run" not in source
    assert "git merge --abort" not in source
