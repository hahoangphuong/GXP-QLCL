"""Non-adjudicating blocked-review triage: priority, completeness and privacy."""
import copy
import json

import pytest

from tools import build_inspection_period_blocked_review_queue as triage
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def _inputs():
    records = [
        {"legacy_inspection_id": 8, "case_id": "c8",
         "outcome_id": "o8", "planner_status": "CONFLICT_SCALAR_DATE",
         "decision": "DO_NOT_MIGRATE", "source_state": "KNOWN",
         "scalar_conflict_morphology": "SCALAR_START_EQUALS_SOURCE_END",
         "source_visits": [{"ordinal": 1, "started_on": "2011-10-20",
                            "ended_on": "2011-10-21"}],
         "observed_scalar_start": "2011-10-21",
         "observed_scalar_end": None, "observed_period_state": None},
        {"legacy_inspection_id": 9, "case_id": None,
         "outcome_id": None, "planner_status": "BLOCKED_SOURCE_UNRESOLVED",
         "decision": "DO_NOT_MIGRATE", "source_state": "UNKNOWN",
         "scalar_conflict_morphology": None, "source_visits": [],
         "observed_scalar_start": None, "observed_scalar_end": None,
         "observed_period_state": None},
        {"legacy_inspection_id": 7, "case_id": "c7",
         "outcome_id": "o7", "planner_status": "BLOCKED_MULTI_WITH_SCALAR",
         "decision": "DO_NOT_MIGRATE", "source_state": "KNOWN",
         "scalar_conflict_morphology": None,
         "source_visits": [{"ordinal": 1, "started_on": "2011-10-20",
                            "ended_on": "2011-10-21"},
                           {"ordinal": 2, "started_on": "2011-10-25",
                            "ended_on": "2011-10-26"}],
         "observed_scalar_start": "2011-10-20",
         "observed_scalar_end": "2011-10-26",
         "observed_period_state": None},
        {"legacy_inspection_id": 10, "case_id": "c10",
         "outcome_id": "o10", "planner_status": "CANDIDATE_SINGLE_SOURCE_VERIFIED",
         "decision": "PENDING_HUMAN_APPROVAL", "source_state": "KNOWN",
         "scalar_conflict_morphology": None, "source_visits": [{
             "ordinal": 1, "started_on": "2011-10-20",
             "ended_on": "2011-10-21",
         }], "observed_scalar_start": None, "observed_scalar_end": None,
         "observed_period_state": None},
    ]
    manifest = {"records": records}
    receipt = {
        "blocked_count": 3, "private_manifest_canonical_sha256": "a" * 64,
        "candidate_cohort_sha256": "b" * 64,
    }
    verified = {
        "private_dossier_integrity": "VERIFIED",
        "baseline_check": "MATCHED",
    }
    return manifest, receipt, verified


def test_triage_only_blocked_and_never_changes_migration_status():
    manifest, receipt, verified = _inputs()
    untouched = copy.deepcopy(manifest)
    private, summary = triage.build_triage_queue(manifest, receipt, verified)
    assert manifest == untouched
    assert [r["legacy_inspection_id"] for r in private["entries"]] == [7, 8, 9]
    assert [r["priority"] for r in private["entries"]] == [1, 2, 3]
    assert all(r["migration_decision"] == "DO_NOT_MIGRATE" for r in private["entries"])
    assert all(r["review_state"] == "UNREVIEWED" for r in private["entries"])
    assert all(r["auto_resolved"] is False for r in private["entries"])
    assert summary["category_counts"] == {
        "MULTI_SCALAR_CONFLICT": 1, "SCALAR_SOURCE_CONFLICT": 1,
        "SOURCE_DATE_UNRESOLVED": 1,
    }
    assert summary["morphology_counts"] == {
        "SCALAR_START_EQUALS_SOURCE_END": 1,
    }
    assert summary["private_triage_sha256"] == _hash(private)
    assert not summary["migration_authorized"]
    assert "entries" not in summary
    assert "source_visits" not in summary
    assert "case_id" not in summary


def test_triage_is_deterministic_independent_of_input_order():
    manifest, receipt, verified = _inputs()
    one = triage.build_triage_queue(manifest, receipt, verified)
    manifest["records"].reverse()
    two = triage.build_triage_queue(manifest, receipt, verified)
    assert one == two


@pytest.mark.parametrize("change,pattern", [
    ("verification", "TRIAGE_DOSSIER_NOT_VERIFIED"),
    ("count", "TRIAGE_BLOCKED_COUNT_DRIFT"),
    ("unknown_status", "TRIAGE_UNKNOWN_BLOCKING_STATUS"),
    ("foreign_morphology", "TRIAGE_UNTRUSTED_MORPHOLOGY"),
])
def test_triage_fails_closed_for_unverified_or_tampered_data(change, pattern):
    manifest, receipt, verified = _inputs()
    if change == "verification":
        verified["private_dossier_integrity"] = "NO"
    elif change == "count":
        receipt["blocked_count"] = 4
    elif change == "unknown_status":
        manifest["records"][0]["planner_status"] = "ALREADY_MATCHES"
    elif change == "foreign_morphology":
        manifest["records"][0]["scalar_conflict_morphology"] = "UNAPPROVED_HINT"
    with pytest.raises(DossierIntegrityError, match=pattern):
        triage.build_triage_queue(manifest, receipt, verified)


def test_triage_requires_existing_private_directory_before_input_read(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o755)
    with pytest.raises(DossierIntegrityError, match="TRIAGE_OUTPUT_NOT_PRIVATE_NEW"):
        triage.create_triage_queue(
            tmp_path / "missing.json", tmp_path / "receipt.json",
            tmp_path / "baseline.json", shared / "private.json",
            shared / "summary.json")
    assert list(shared.iterdir()) == []


def test_triage_cli_redacts_sensitive_errors(monkeypatch, capsys):
    import sys
    secret = "CASE_UUID_PRIVATE"
    def broken(*a, **kw):
        raise RuntimeError(secret)
    monkeypatch.setattr(triage, "create_triage_queue", broken)
    monkeypatch.setattr(sys, "argv", [
        "triage", "--private-manifest", "m", "--receipt", "r",
        "--baseline", "b", "--private-output", "p", "--summary-output", "s",
    ])
    with pytest.raises(SystemExit) as err:
        triage.main()
    assert err.value.code == 2
    assert secret not in capsys.readouterr().err


def test_triage_end_to_end_writes_only_new_private_files(monkeypatch, tmp_path):
    manifest, receipt, verified = _inputs()
    input_dir = tmp_path / "source"
    output_dir = tmp_path / "review"
    input_dir.mkdir(mode=0o700)
    output_dir.mkdir(mode=0o700)
    input_dir.chmod(0o700)
    output_dir.chmod(0o700)
    m = input_dir / "manifest.json"
    r = input_dir / "receipt.json"
    for path, data in ((m, manifest), (r, receipt)):
        triage._exclusive_private_output(path, data)
    monkeypatch.setattr(triage, "verify_private_dossier",
                        lambda *args: verified)
    output = output_dir / "blocked-review-queue.json"
    summary_path = output_dir / "blocked-review-summary.json"
    result = triage.create_triage_queue(
        m, r, tmp_path / "pinned-baseline.json", output, summary_path)
    private = json.loads(output.read_text(encoding="utf-8"))
    stored_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert result == stored_summary
    assert private["blocked_count"] == 3
    assert len(private["entries"]) == 3
    assert result["private_triage_sha256"] == _hash(private)
    assert (output.stat().st_mode & 0o777) == 0o600
    assert (summary_path.stat().st_mode & 0o777) == 0o600
    with pytest.raises(DossierIntegrityError, match="TRIAGE_OUTPUT_NOT_PRIVATE_NEW"):
        triage.create_triage_queue(
            m, r, tmp_path / "pinned-baseline.json", output, summary_path)
    assert json.loads(output.read_text(encoding="utf-8")) == private


def test_all_source_candidates_stay_out_of_review_queue():
    manifest, receipt, verified = _inputs()
    private, summary = triage.build_triage_queue(manifest, receipt, verified)
    included = {record["legacy_inspection_id"] for record in private["entries"]}
    assert included.isdisjoint({
        record["legacy_inspection_id"] for record in manifest["records"]
        if record["decision"] == "PENDING_HUMAN_APPROVAL"
    })
    assert summary["reviewed_count"] == 0
    assert private["reviewed_count"] == 0
