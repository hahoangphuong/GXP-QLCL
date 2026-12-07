"""Batch XXVIII: no automatic owner rewrite from historical import expression."""
import copy
import json
from pathlib import Path

import pytest

from tools import build_inspection_period_scalar_decision_packets as packet
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture():
    source = [
        {"__source_ktra": {"ID": "1", "Ngày K.tra": "20-21/10/2011",
                           "B. bản": "21/10/2011"}},
        {"__source_ktra": {"ID": "2", "Ngày K.tra": "20-21/10/2011",
                           "B. bản": "30/10/2011"}},
        {"__source_ktra": {"ID": "3", "Ngày K.tra": "20-21/10/2011",
                           "B. bản": ""}},
    ]
    def row(i, observed, morphology, status="CONFLICT_SCALAR_DATE",
            decision="DO_NOT_MIGRATE"):
        return {
            "legacy_inspection_id": i, "case_id": f"case-{i}",
            "outcome_id": f"outcome-{i}", "planner_status": status,
            "decision": decision,
            "source_visits": [{"ordinal": 1, "started_on": "2011-10-20",
                               "ended_on": "2011-10-21"}],
            "observed_scalar_start": observed,
            "observed_scalar_end": None,
            "scalar_conflict_morphology": morphology,
        }
    rows = [
        row(1, "2011-10-21", "SCALAR_START_EQUALS_SOURCE_END"),
        row(2, "2011-10-30", "SCALAR_START_DIFFERENT_END_NULL"),
        row(3, "2011-10-20", None,
            "CANDIDATE_SINGLE_SOURCE_VERIFIED", "PENDING_HUMAN_APPROVAL"),
    ]
    manifest = {"records": rows}
    receipt = {
        "source_rows": 3,
        "planner_status_counts": {
            "CONFLICT_SCALAR_DATE": 2,
            "CANDIDATE_SINGLE_SOURCE_VERIFIED": 1,
        },
        "private_manifest_canonical_sha256": _hash(manifest),
    }
    verified = {"private_dossier_integrity": "VERIFIED",
                "baseline_check": "MATCHED"}
    return source, manifest, receipt, verified


def test_private_packet_reproduces_both_morphologies_without_promoting():
    args = fixture()
    original = copy.deepcopy(args)
    detail, summary = packet.build_decision_packets(*args)
    assert original == args
    assert len(detail["cases"]) == 2
    assert summary["conflict_count"] == 2
    assert summary["reviewed_count"] == 0
    assert summary["group_bbkt_counts"] == {
        "END_AS_START:BBKT_EQUALS_SOURCE_END": 1,
        "OTHER_START:BBKT_OTHER_PARSEABLE": 1,
    }
    assert summary["historic_expression_counts"] == {"MATCH": 2}
    assert detail["cases"][0]["bbkt_reference_parsed"] == "2011-10-21"
    assert detail["cases"][1]["bbkt_reference_parsed"] == "2011-10-30"
    assert all(c["migration_decision"] == "DO_NOT_MIGRATE"
               and c["auto_resolved"] is False
               and c["review_state"] == "UNREVIEWED"
               and c["reviewer_decision"] is None
               and c["reviewer_evidence_reference"] is None
               for c in detail["cases"])
    assert summary["historical_import_execution_confirmed"] is False
    assert summary["business_dates_adjudicated"] is False
    assert summary["migration_authorized"] is False
    assert summary["database_mutated"] is False
    assert "legacy_inspection_id" not in json.dumps(summary)
    assert "case-" not in json.dumps(summary)
    assert "2011-10-" not in json.dumps(summary)
    assert summary["private_packets_sha256"] == _hash(detail)


@pytest.mark.parametrize("change,gate", [
    ("receipt_hash", "DOSSIER_INTEGRITY"),
    ("verification", "DOSSIER_INTEGRITY"),
    ("source_duplicate", "SOURCE_IDENTITY"),
    ("source_missing", "SOURCE_COUNT"),
    ("owner_unmatched", "SOURCE_JOIN"),
    ("status_promoted", "STATUS_PROMOTED"),
    ("unknown_morphology", "UNKNOWN_MORPHOLOGY"),
    ("scalar_end", "UNSUPPORTED_SCALAR_END"),
    ("multi", "SOURCE_VISIT_CARDINALITY"),
    ("visit_reversed", "SOURCE_VISIT"),
    ("visit_invalid", "SOURCE_VISIT"),
    ("null_scalar", "OBSERVED_SCALAR"),
    ("morphology_lie", "MORPHOLOGY_CONTRADICTION"),
    ("count", "CONFLICT_POPULATION"),
])
def test_fail_closed_on_source_owner_or_morphology_drift(change, gate):
    source, manifest, receipt, verified = fixture()
    row = manifest["records"][0]
    if change == "receipt_hash":
        receipt["private_manifest_canonical_sha256"] = "0" * 64
    elif change == "verification":
        verified["private_dossier_integrity"] = "NOT_VERIFIED"
    elif change == "source_duplicate":
        source[1]["__source_ktra"]["ID"] = "1"
    elif change == "source_missing":
        source.pop()
    elif change == "owner_unmatched":
        source[0]["__source_ktra"]["ID"] = "9"
    elif change == "status_promoted":
        row["decision"] = "PENDING_HUMAN_APPROVAL"
    elif change == "unknown_morphology":
        row["scalar_conflict_morphology"] = "MYSTERY"
    elif change == "scalar_end":
        row["observed_scalar_end"] = "2011-10-21"
    elif change == "multi":
        row["source_visits"].append({
            "ordinal": 2, "started_on": "2011-11-01",
            "ended_on": "2011-11-02"})
    elif change == "visit_reversed":
        row["source_visits"][0]["started_on"] = "2011-10-25"
    elif change == "visit_invalid":
        row["source_visits"][0]["started_on"] = "2011-99-99"
    elif change == "null_scalar":
        row["observed_scalar_start"] = None
    elif change == "morphology_lie":
        row["observed_scalar_start"] = "2011-10-20"
    elif change == "count":
        receipt["planner_status_counts"]["CONFLICT_SCALAR_DATE"] = 1
    if change != "receipt_hash":
        receipt["private_manifest_canonical_sha256"] = _hash(manifest)
    with pytest.raises(DossierIntegrityError, match=gate):
        packet.build_decision_packets(source, manifest, receipt, verified)


def test_existing_or_shared_output_is_never_written(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    with pytest.raises(DossierIntegrityError, match="PRIVATE_OUTPUT_REQUIRED"):
        packet.create_packets(
            tmp_path / "source", tmp_path / "manifest", tmp_path / "receipt",
            tmp_path / "baseline", shared / "cases.json",
            shared / "summary.json")


def test_error_does_not_leak_row_or_source(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(packet, "create_packets",
                        lambda *a: (_ for _ in ()).throw(
                            RuntimeError("PRIVATE_LEGACY_ID_42")))
    monkeypatch.setattr(sys, "argv", [
        "packets", "--snapshot", "s", "--private-manifest", "m",
        "--receipt", "r", "--baseline", "b",
        "--private-output", "o", "--summary-output", "q"])
    with pytest.raises(SystemExit) as stopped:
        packet.main()
    assert stopped.value.code == 2
    assert "PRIVATE_LEGACY_ID_42" not in capsys.readouterr().err


def test_source_instrument_has_no_write_or_network_path():
    from inspect import getsource
    body = getsource(packet)
    for forbidden in ("create_engine(", "Session(", "psql", "gcloud",
                      "UPDATE inspection_outcome", "DELETE FROM",
                      "INSERT INTO", "subprocess.run("):
        assert forbidden not in body


def test_historical_expression_nonmatch_keeps_conflict_blocked():
    source, manifest, receipt, verified = fixture()
    source[1]["__source_ktra"]["B. bản"] = ""
    packets, summary = packet.build_decision_packets(
        source, manifest, receipt, verified)
    assert summary["historic_expression_counts"] == {"MATCH": 1, "NULL": 1}
    assert packets["cases"][1]["historical_expression_matches_scalar"] is False
    assert packets["cases"][1]["migration_decision"] == "DO_NOT_MIGRATE"
    assert packets["cases"][1]["review_state"] == "UNREVIEWED"
