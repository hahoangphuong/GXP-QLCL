"""Forensic end-as-start analysis remains observational and fail-closed."""
import copy
from datetime import date

import pytest

from tools import analyze_inspection_period_end_as_start as forensic
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture_rows():
    def row(ident, morphology, source_start, source_end, scalar):
        return {
            "legacy_inspection_id": ident, "planner_status": "CONFLICT_SCALAR_DATE",
            "review_group": "SCALAR_SOURCE_CONFLICT",
            "scalar_conflict_morphology": morphology,
            "source_visits": [{
                "ordinal": 1, "started_on": source_start, "ended_on": source_end,
            }],
            "observed_scalar_start": scalar, "observed_scalar_end": None,
            "migration_decision": "DO_NOT_MIGRATE", "auto_resolved": False,
            "review_state": "UNREVIEWED",
        }
    queue = {
        "migration_authorized": False,
        "source_manifest_sha256": "a" * 64,
        "entries": [
            row(41, "SCALAR_START_EQUALS_SOURCE_END",
                "2011-10-20", "2011-10-21", "2011-10-21"),
            row(42, "SCALAR_START_EQUALS_SOURCE_END",
                "2012-12-20", "2012-12-26", "2012-12-26"),
            row(43, "SCALAR_START_DIFFERENT_END_NULL",
                "2013-10-20", "2013-10-21", "2013-11-01"),
        ],
    }
    summary = {
        "private_triage_sha256": _hash(queue),
        "source_manifest_sha256": "a" * 64,
        "source_dossier_integrity": "VERIFIED",
        "migration_authorized": False,
        "morphology_counts": {
            "SCALAR_START_EQUALS_SOURCE_END": 2,
            "SCALAR_START_DIFFERENT_END_NULL": 1,
        },
        "category_counts": {"SCALAR_SOURCE_CONFLICT": 3},
    }
    receipt = {"blocked_count": 3, "private_manifest_canonical_sha256": "a" * 64}
    verified = {"private_dossier_integrity": "VERIFIED",
                "baseline_check": "MATCHED",
                "trusted_manifest_sha256": "a" * 64}
    return queue, summary, receipt, verified


def test_forensic_year_duration_and_other_start_partition():
    args = fixture_rows()
    untouched = copy.deepcopy(args[0])
    result = forensic.analyze_end_as_start(*args)
    assert args[0] == untouched
    assert result["end_as_start_count"] == 2
    assert result["other_start_count"] == 1
    assert result["end_as_start_source_start_years"] == {"2011": 1, "2012": 1}
    assert result["end_as_start_duration_days"] == {"1": 1, "6": 1}
    assert result["end_as_start_duration_bands"] == {
        "FOUR_TO_SEVEN": 1, "ONE": 1,
    }
    assert result["other_start_relation"] == {"AFTER_END": 1}
    assert result["other_start_delta_bands"] == {"ABS_8_TO_31": 1}
    assert result["root_cause_confirmed"] is False
    assert result["auto_resolved_count"] == 0
    assert result["migration_authorized"] is False
    assert result["database_mutated"] is False
    assert "entries" not in result and "legacy_inspection_id" not in result


@pytest.mark.parametrize("tamper,expected", [
    ("queue_hash", "FORENSIC_QUEUE_HASH_DRIFT"),
    ("manifest_hash", "FORENSIC_MANIFEST_HASH_DRIFT"),
    ("approval", "FORENSIC_UNSAFE_APPROVAL"),
    ("unverified", "FORENSIC_SOURCE_NOT_VERIFIED"),
    ("date", "FORENSIC_END_AS_START_DRIFT"),
    ("count", "FORENSIC_POPULATION_DRIFT"),
    ("decision", "FORENSIC_DECISION_DRIFT"),
    ("dup", "FORENSIC_DUPLICATE_ID"),
    ("morph_count", "FORENSIC_CATEGORY_COUNTS_DRIFT"),
])
def test_forensic_input_drift_fail_closed(tamper, expected):
    queue, summary, receipt, verified = fixture_rows()
    if tamper == "queue_hash":
        summary["private_triage_sha256"] = "0" * 64
    elif tamper == "manifest_hash":
        queue["source_manifest_sha256"] = "b" * 64
        summary["private_triage_sha256"] = _hash(queue)
    elif tamper == "approval":
        queue["migration_authorized"] = True
        summary["private_triage_sha256"] = _hash(queue)
    elif tamper == "unverified":
        verified["private_dossier_integrity"] = "NO"
    elif tamper == "date":
        queue["entries"][0]["observed_scalar_start"] = "2011-10-20"
        summary["private_triage_sha256"] = _hash(queue)
    elif tamper == "count":
        receipt["blocked_count"] = 4
    elif tamper == "decision":
        queue["entries"][0]["migration_decision"] = "APPROVED"
        summary["private_triage_sha256"] = _hash(queue)
    elif tamper == "dup":
        queue["entries"][1]["legacy_inspection_id"] = 41
        summary["private_triage_sha256"] = _hash(queue)
    elif tamper == "morph_count":
        summary["morphology_counts"]["SCALAR_START_EQUALS_SOURCE_END"] = 999
    with pytest.raises(DossierIntegrityError, match=expected):
        forensic.analyze_end_as_start(queue, summary, receipt, verified)


def test_forensic_output_must_be_new_and_private(tmp_path):
    directory = tmp_path / "public"
    directory.mkdir(mode=0o755)
    directory.chmod(0o755)
    with pytest.raises(DossierIntegrityError, match="FORENSIC_OUTPUT_NOT_PRIVATE_NEW"):
        forensic.create_forensic_report(
            tmp_path / "source", tmp_path / "receipt", tmp_path / "baseline",
            tmp_path / "queue", tmp_path / "summary", directory / "output.json")


def test_forensic_cli_never_exposes_private_parameters(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(forensic, "create_forensic_report",
        lambda *args: (_ for _ in ()).throw(RuntimeError("PRIVATE_DATE_2011")))
    monkeypatch.setattr(sys, "argv", [
        "forensic", "--private-manifest", "a", "--receipt", "b",
        "--baseline", "c", "--queue", "d", "--queue-summary", "e",
        "--output", "f",
    ])
    with pytest.raises(SystemExit) as exc:
        forensic.main()
    assert exc.value.code == 2
    assert "PRIVATE_DATE_2011" not in capsys.readouterr().err


def test_forensic_end_to_end_private_report_no_overwrite(monkeypatch, tmp_path):
    import json
    from tools.build_inspection_period_decision_dossier import _exclusive_private_output
    queue, summary, receipt, verified = fixture_rows()
    source_dir = tmp_path / "source"
    output_dir = tmp_path / "private"
    source_dir.mkdir(mode=0o700)
    output_dir.mkdir(mode=0o700)
    source_dir.chmod(0o700)
    output_dir.chmod(0o700)
    inputs = []
    for name, payload in (
        ("queue.json", queue), ("queue-summary.json", summary),
        ("receipt.json", receipt),
    ):
        path = source_dir / name
        _exclusive_private_output(path, payload)
        inputs.append(path)
    monkeypatch.setattr(forensic, "verify_private_dossier", lambda *a: verified)
    # The fixture bypasses the independent dossier verifier, so provide the
    # equivalent derived queue function without weakening production logic.
    monkeypatch.setattr(forensic, "build_triage_queue",
                        lambda *args: (queue, summary))
    manifest_path = source_dir / "manifest.json"
    _exclusive_private_output(manifest_path, {"dummy": "owner"})
    receipt["private_manifest_canonical_sha256"] = _hash({"dummy": "owner"})
    queue["source_manifest_sha256"] = receipt["private_manifest_canonical_sha256"]
    summary["source_manifest_sha256"] = receipt["private_manifest_canonical_sha256"]
    summary["private_triage_sha256"] = _hash(queue)
    inputs[0].write_text(__import__("json").dumps(queue), encoding="utf-8")
    inputs[1].write_text(__import__("json").dumps(summary), encoding="utf-8")
    inputs[2].write_text(__import__("json").dumps(receipt), encoding="utf-8")
    verified["trusted_manifest_sha256"] = receipt["private_manifest_canonical_sha256"]
    destination = output_dir / "report.json"
    result = forensic.create_forensic_report(
        source_dir / "manifest.json", inputs[2],
        source_dir / "baseline.json", inputs[0], inputs[1], destination)
    assert result == json.loads(destination.read_text(encoding="utf-8"))
    assert (destination.stat().st_mode & 0o777) == 0o600
    with pytest.raises(DossierIntegrityError, match="FORENSIC_OUTPUT_NOT_PRIVATE_NEW"):
        forensic.create_forensic_report(
            source_dir / "manifest.json", inputs[2],
            source_dir / "baseline.json", inputs[0], inputs[1], destination)


def test_forged_self_consistent_queue_and_summary_blocked_by_verified_manifest(
        monkeypatch, tmp_path):
    """Rehashing both edited files must not bypass the source owner boundary."""
    import json
    from tools.build_inspection_period_decision_dossier import _exclusive_private_output
    from tools.build_inspection_period_blocked_review_queue import build_triage_queue

    queue, summary, receipt, verified = fixture_rows()
    # Build one genuine baseline manifest using full fields expected by triage.
    entries = []
    for row in queue["entries"]:
        entries.append({
            "legacy_inspection_id": row["legacy_inspection_id"],
            "case_id": "case-" + str(row["legacy_inspection_id"]),
            "outcome_id": "outcome-" + str(row["legacy_inspection_id"]),
            "planner_status": row["planner_status"],
            "decision": "DO_NOT_MIGRATE",
            "source_state": "KNOWN",
            "scalar_conflict_morphology": row["scalar_conflict_morphology"],
            "source_visits": row["source_visits"],
            "observed_scalar_start": row["observed_scalar_start"],
            "observed_scalar_end": row["observed_scalar_end"],
            "observed_period_state": None,
        })
    manifest = {"records": entries}
    manifest_hash = _hash(manifest)
    receipt["private_manifest_canonical_sha256"] = manifest_hash
    receipt["candidate_cohort_sha256"] = "c" * 64
    receipt["blocked_count"] = len(entries)
    genuine_queue, genuine_summary = build_triage_queue(manifest, receipt, verified)

    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    paths = {
        "manifest": directory / "manifest.json",
        "receipt": directory / "receipt.json",
        "queue": directory / "queue.json",
        "summary": directory / "summary.json",
    }
    for name, data in (
        ("manifest", manifest), ("receipt", receipt),
        ("queue", genuine_queue), ("summary", genuine_summary),
    ):
        _exclusive_private_output(paths[name], data)

    monkeypatch.setattr(forensic, "verify_private_dossier", lambda *args: verified)
    # Tamper one source date but rebuild all queue-side hashes and counts.
    altered = copy.deepcopy(genuine_queue)
    for row in altered["entries"]:
        if row["scalar_conflict_morphology"] == "SCALAR_START_EQUALS_SOURCE_END":
            row["source_visits"][0]["started_on"] = "2011-10-19"
            break
    forged_summary = copy.deepcopy(genuine_summary)
    forged_summary["private_triage_sha256"] = _hash(altered)
    paths["queue"].write_text(json.dumps(altered), encoding="utf-8")
    paths["summary"].write_text(json.dumps(forged_summary), encoding="utf-8")
    output = directory / "forensics.json"
    with pytest.raises(DossierIntegrityError, match="FORENSIC_QUEUE_NOT_SOURCE_DERIVED"):
        forensic.create_forensic_report(
            paths["manifest"], paths["receipt"], directory / "baseline.json",
            paths["queue"], paths["summary"], output)
    assert not output.exists()
