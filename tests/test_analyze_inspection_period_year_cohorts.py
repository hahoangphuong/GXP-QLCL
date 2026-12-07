"""Year-cohort denominators, provenance, exclusions and fail-closed tests."""
import copy
import json

import pytest

from tools import analyze_inspection_period_year_cohorts as years
from tools.build_inspection_period_blocked_review_queue import build_triage_queue
from tools.build_inspection_period_decision_dossier import _hash, _exclusive_private_output
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture():
    def record(ident, started, ended, status, morphology=None):
        return {
            "legacy_inspection_id": ident,
            "case_id": "c" + str(ident), "outcome_id": "o" + str(ident),
            "source_visits": ([{"ordinal": 1, "started_on": started,
                               "ended_on": ended}]
                              if started else []),
            "source_state": "KNOWN" if started else "UNKNOWN",
            "planner_status": status,
            "decision": ("PENDING_HUMAN_APPROVAL" if status.startswith("CANDIDATE_")
                         else "DO_NOT_MIGRATE"),
            "scalar_conflict_morphology": morphology,
            "observed_scalar_start": (ended if morphology ==
                "SCALAR_START_EQUALS_SOURCE_END" else started),
            "observed_scalar_end": None,
            "observed_period_state": None,
        }
    manifest = {"records": [
        record(1, "2010-01-01", "2010-01-02", "CONFLICT_SCALAR_DATE",
               "SCALAR_START_EQUALS_SOURCE_END"),
        record(2, "2010-01-04", "2010-01-05", "CANDIDATE_SINGLE_SOURCE_VERIFIED"),
        record(3, "2010-02-01", "2010-02-02", "CONFLICT_SCALAR_DATE",
               "SCALAR_START_DIFFERENT_END_NULL"),
        record(4, "2011-01-01", "2011-01-02", "CONFLICT_SCALAR_DATE",
               "SCALAR_START_EQUALS_SOURCE_END"),
        record(5, "2011-01-03", "2011-01-03", "CANDIDATE_SINGLE_SOURCE_VERIFIED"),
        record(6, None, None, "BLOCKED_SOURCE_UNRESOLVED"),
    ]}
    # Keep the mock 120-type scalar distinct from source both ends.
    manifest["records"][2]["observed_scalar_start"] = "2010-02-03"
    receipt = {
        "source_rows": 6, "blocked_count": 4,
        "private_manifest_canonical_sha256": _hash(manifest),
        "candidate_cohort_sha256": "c" * 64,
    }
    verified = {
        "private_dossier_integrity": "VERIFIED",
        "baseline_check": "MATCHED",
        "trusted_manifest_sha256": _hash(manifest),
    }
    queue, summary = build_triage_queue(manifest, receipt, verified)
    return manifest, receipt, queue, summary, verified


def test_year_rate_uses_all_known_single_nonzero_including_candidates():
    args = fixture()
    original = copy.deepcopy(args[0])
    result = years.cohort_rates(*args)
    assert args[0] == original
    assert result["source_rows"] == 6
    assert result["source_partition"] == {
        "KNOWN_SINGLE_NONZERO": 4,
        "NO_KNOWN_VISIT": 1,
        "ZERO_ELAPSED_DAY": 1,
    }
    assert result["known_single_nonzero_source_visits"] == 4
    assert result["end_as_start_count"] == 2
    assert result["year_cohorts"] == [
        {"source_start_year": "2010",
         "known_single_nonzero_source_visits": 3,
         "end_as_start": 1, "candidate": 1, "other_blocked": 1,
         "end_as_start_rate_pct": 33.33},
        {"source_start_year": "2011",
         "known_single_nonzero_source_visits": 1,
         "end_as_start": 1, "candidate": 0, "other_blocked": 0,
         "end_as_start_rate_pct": 100.0},
    ]
    assert result["duration_cohorts"] == [{
        "elapsed_day_band": "ONE",
        "known_single_nonzero_source_visits": 4,
        "end_as_start": 2,
        "candidate": 1,
        "other_blocked": 1,
        "end_as_start_rate_pct": 50.0,
    }]
    assert result["root_cause_confirmed"] is False
    assert result["migration_authorized"] is False
    assert result["database_mutated"] is False
    assert "case_id" not in json.dumps(result)


@pytest.mark.parametrize("kind,code", [
    ("manifest_hash", "YEAR_COHORT_UNVERIFIED_MANIFEST"),
    ("source_date", "YEAR_COHORT_QUEUE_SOURCE_DRIFT"),
    ("duplicate_id", "YEAR_COHORT_DUPLICATE_ID"),
    ("queue_hash", "YEAR_COHORT_QUEUE_SOURCE_DRIFT"),
    ("verification", "YEAR_COHORT_UNVERIFIED_MANIFEST"),
])
def test_year_cohort_fail_closed_for_incoherent_evidence(kind, code):
    manifest, receipt, queue, summary, verified = fixture()
    if kind == "manifest_hash":
        verified["trusted_manifest_sha256"] = "a" * 64
    elif kind == "source_date":
        manifest["records"][0]["source_visits"][0]["started_on"] = "2010-01-01"
        manifest["records"][0]["source_visits"][0]["ended_on"] = "2010-01-03"
    elif kind == "duplicate_id":
        manifest["records"][1]["legacy_inspection_id"] = 1
        receipt["private_manifest_canonical_sha256"] = _hash(manifest)
        verified["trusted_manifest_sha256"] = _hash(manifest)
        queue, summary = build_triage_queue(manifest, receipt, verified)
    elif kind == "queue_hash":
        summary["private_triage_sha256"] = "a" * 64
    elif kind == "verification":
        verified["private_dossier_integrity"] = "INVALID"
    with pytest.raises(DossierIntegrityError, match=code):
        years.cohort_rates(manifest, receipt, queue, summary, verified)


def test_year_cohort_output_private_and_never_overwritten(monkeypatch, tmp_path):
    manifest, receipt, queue, summary, verified = fixture()
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    for name, data in (("manifest", manifest), ("receipt", receipt),
                       ("queue", queue), ("summary", summary)):
        _exclusive_private_output(root / (name + ".json"), data)
    monkeypatch.setattr(years, "verify_private_dossier", lambda *args: verified)
    target = root / "year-cohorts.json"
    result = years.create_year_cohort_report(
        root / "manifest.json", root / "receipt.json",
        root / "baseline.json", root / "queue.json",
        root / "summary.json", target)
    assert result == json.loads(target.read_text(encoding="utf-8"))
    assert target.stat().st_mode & 0o777 == 0o600
    with pytest.raises(DossierIntegrityError, match="YEAR_COHORT_OUTPUT_NOT_PRIVATE_NEW"):
        years.create_year_cohort_report(
            root / "manifest.json", root / "receipt.json",
            root / "baseline.json", root / "queue.json",
            root / "summary.json", target)


def test_year_cohort_cli_never_prints_private_sql_exception(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(years, "create_year_cohort_report",
                        lambda *args: (_ for _ in ()).throw(
                            RuntimeError("PRIVATE_CASE_UUID")))
    monkeypatch.setattr(sys, "argv", [
        "year", "--private-manifest", "m", "--receipt", "r",
        "--baseline", "b", "--queue", "q", "--queue-summary", "s",
        "--output", "o",
    ])
    with pytest.raises(SystemExit) as raised:
        years.main()
    assert raised.value.code == 2
    assert "PRIVATE_CASE_UUID" not in capsys.readouterr().err


def test_duration_bands_and_multi_visit_are_partitioned_without_envelope():
    manifest, receipt, _, _, verified = fixture()
    manifest["records"].append({
        "legacy_inspection_id": 7, "case_id": "c7", "outcome_id": "o7",
        "source_visits": [
            {"ordinal": 1, "started_on": "2010-01-01", "ended_on": "2010-01-02"},
            {"ordinal": 2, "started_on": "2010-02-01", "ended_on": "2010-02-03"},
        ], "source_state": "KNOWN",
        "planner_status": "BLOCKED_MULTI_WITH_SCALAR",
        "decision": "DO_NOT_MIGRATE",
        "scalar_conflict_morphology": None,
        "observed_scalar_start": "2010-01-01",
        "observed_scalar_end": "2010-02-03",
        "observed_period_state": None,
    })
    manifest["records"].append({
        "legacy_inspection_id": 8, "case_id": "c8", "outcome_id": "o8",
        "source_visits": [{
            "ordinal": 1, "started_on": "2010-01-01",
            "ended_on": "2010-01-03",
        }], "source_state": "KNOWN",
        "planner_status": "CANDIDATE_SINGLE_SOURCE_VERIFIED",
        "decision": "PENDING_HUMAN_APPROVAL",
        "scalar_conflict_morphology": None,
        "observed_scalar_start": "2010-01-01",
        "observed_scalar_end": None,
        "observed_period_state": None,
    })
    receipt["source_rows"] = 8
    receipt["blocked_count"] = 5
    receipt["private_manifest_canonical_sha256"] = _hash(manifest)
    verified["trusted_manifest_sha256"] = _hash(manifest)
    queue, summary = build_triage_queue(manifest, receipt, verified)
    result = years.cohort_rates(manifest, receipt, queue, summary, verified)
    assert result["source_partition"]["MULTI_VISIT"] == 1
    assert result["known_single_nonzero_source_visits"] == 5
    assert result["duration_cohorts"] == [
        {
            "elapsed_day_band": "ONE",
            "known_single_nonzero_source_visits": 4,
            "end_as_start": 2, "candidate": 1, "other_blocked": 1,
            "end_as_start_rate_pct": 50.0,
        }, {
            "elapsed_day_band": "TWO_TO_THREE",
            "known_single_nonzero_source_visits": 1,
            "end_as_start": 0, "candidate": 1, "other_blocked": 0,
            "end_as_start_rate_pct": 0.0,
        },
    ]
    assert result["year_cohorts"][0]["known_single_nonzero_source_visits"] == 4
