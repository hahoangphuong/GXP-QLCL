"""Batch XXXIII: candidate shape triage is no approval and never leaks IDs."""
from __future__ import annotations

import copy
import json

import pytest

from tools import analyze_inspection_period_candidate_shapes as triage
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture(monkeypatch):
    kinds = (
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED", "2021-01-10", "2021-01-12"),
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED", "2021-01-10", None),
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED", None, None),
        ("CANDIDATE_MULTI_SOURCE_VERIFIED", None, None),
    )
    cases = []
    for i, (status, start, end) in enumerate(kinds, 1):
        visits = [{"ordinal": 1, "started_on": "2021-01-10",
                   "ended_on": "2021-01-12"}]
        if i == 4:
            visits.append({"ordinal": 2, "started_on": "2021-02-01",
                           "ended_on": "2021-02-03"})
        cases.append({
            "legacy_inspection_id": i, "case_id": f"case-{i}",
            "outcome_id": f"outcome-{i}", "planner_status": status,
            "source_visits": visits, "observed_scalar_start": start,
            "observed_scalar_end": end, "review_state": "UNREVIEWED",
            "reviewer_conclusion": None,
            "reviewer_evidence_reference": None,
            "migration_decision": "PENDING_HUMAN_APPROVAL",
            "approval_granted": False, "auto_resolved": False,
        })
    packet = {
        "schema_version": "gxp-inspection-period-private-candidate-review/v1",
        "candidate_count": 4, "expected_segments": 5,
        "source_manifest_sha256": "a" * 64,
        "candidate_cohort_sha256": "b" * 64,
        "approval_state": "NOT_APPROVED",
        "write_authorized": False, "entries": cases,
    }
    summary = {
        "schema_version": "gxp-inspection-period-candidate-review-summary/v1",
        "private_review_sha256": _hash(packet),
        "approved_count": 0, "reviewed_count": 0,
        "business_approval_verified": False,
        "write_authorized": False,
        "migration_authorized": False,
        "database_mutated": False,
        "status_counts": {
            "CANDIDATE_SINGLE_SOURCE_VERIFIED": 3,
            "CANDIDATE_MULTI_SOURCE_VERIFIED": 1,
        },
    }
    monkeypatch.setattr(triage, "PINNED_MANIFEST_SHA", "a" * 64)
    monkeypatch.setattr(triage, "PINNED_COHORT_SHA", "b" * 64)
    monkeypatch.setattr(triage, "PINNED_CANDIDATES", 4)
    monkeypatch.setattr(triage, "PINNED_SEGMENTS", 5)
    monkeypatch.setattr(triage, "PINNED_PRIVATE_REVIEW_SHA", _hash(packet))
    return packet, summary


def test_all_four_scalar_shapes_counted_without_business_decision(monkeypatch):
    p,s = fixture(monkeypatch)
    old=copy.deepcopy((p,s))
    result=triage.analyze_candidate_shapes(p,s)
    assert (p,s)==old
    assert result["candidate_count"]==4
    assert result["source_segment_count"]==5
    assert result["candidate_scalar_shapes"] == {
        "SCALAR_EXACT_SOURCE_INTERVAL":1,
        "SCALAR_SOURCE_START_ONLY":1,
        "SCALAR_BOTH_NULL":1,
        "MULTI_SCALAR_BOTH_NULL":1,
    }
    assert result["business_documents_reviewed"] is False
    assert result["owner_freshness_verified"] is False
    assert result["business_approval_verified"] is False
    assert result["migration_authorized"] is False
    assert result["database_mutated"] is False
    assert "case-1" not in json.dumps(result)
    assert "2021-01-10" not in json.dumps(result)


@pytest.mark.parametrize("kind,expected", [
    ("summary_hash","SOURCE_INTEGRITY"),
    ("approval","UNAUTHORIZED_OR_DRIFT"),
    ("approved_count","UNAUTHORIZED_OR_DRIFT"),
    ("source_cohort","UNAUTHORIZED_OR_DRIFT"),
    ("missing","POPULATION"),
    ("decision","ROW_APPROVAL"),
    ("auto","ROW_APPROVAL"),
    ("duplicate_case","OWNER"),
    ("duplicate_outcome","OWNER"),
    ("wrong_status","VISIT_COUNT"),
    ("ordinal","VISIT_ORDINAL"),
    ("date","DATE"),
    ("reversed","VISIT_INTERVAL"),
    ("overlap","VISIT_INTERVAL"),
    ("scalar","SCALAR_MISMATCH"),
    ("multi_scalar","MULTI_SCALAR"),
    ("wrong_segment_count","UNAUTHORIZED_OR_DRIFT"),
    ("wrong_status_counts","STATUS_ACCOUNTING"),
])
def test_rejects_tamper_and_inconsistent_source_evidence(monkeypatch,kind,expected):
    p,s=fixture(monkeypatch)
    rows=p["entries"]
    if kind=="summary_hash":
        s["private_review_sha256"]="0"*64
    elif kind=="approval":
        p["approval_state"]="APPROVED"
    elif kind=="approved_count":
        s["approved_count"]=1
    elif kind=="source_cohort":
        p["candidate_cohort_sha256"]="0"*64
    elif kind=="missing":
        rows.pop()
    elif kind=="decision":
        rows[0]["migration_decision"]="MIGRATE"
    elif kind=="auto":
        rows[0]["auto_resolved"]=True
    elif kind=="duplicate_case":
        rows[1]["case_id"]=rows[0]["case_id"]
    elif kind=="duplicate_outcome":
        rows[1]["outcome_id"]=rows[0]["outcome_id"]
    elif kind=="wrong_status":
        rows[0]["planner_status"]="BLOCKED"
    elif kind=="ordinal":
        rows[0]["source_visits"][0]["ordinal"]=2
    elif kind=="date":
        rows[0]["source_visits"][0]["started_on"]="2021-99-10"
    elif kind=="reversed":
        rows[0]["source_visits"][0]["started_on"]="2021-01-15"
    elif kind=="overlap":
        rows[3]["source_visits"][1]["started_on"]="2021-01-12"
    elif kind=="scalar":
        rows[0]["observed_scalar_start"]="2021-01-11"
    elif kind=="multi_scalar":
        rows[3]["observed_scalar_start"]="2021-01-10"
    elif kind=="wrong_segment_count":
        monkeypatch.setattr(triage, "PINNED_SEGMENTS", 10)
    elif kind=="wrong_status_counts":
        s["status_counts"]["CANDIDATE_SINGLE_SOURCE_VERIFIED"]=2
    if kind != "summary_hash":
        s["private_review_sha256"] = _hash(p)
    with pytest.raises(DossierIntegrityError,match=expected):
        triage.analyze_candidate_shapes(p,s)


def test_pinned_cli_refuses_fake_self_signed_packet(monkeypatch,tmp_path):
    p,s=fixture(monkeypatch)
    tmp_path.chmod(0o700)
    a,b=tmp_path/"candidate.json",tmp_path/"summary.json"
    for path,obj in ((a,p),(b,s)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    monkeypatch.setattr(triage,"PINNED_PRIVATE_REVIEW_SHA","0"*64)
    with pytest.raises(DossierIntegrityError,match="PINNED_PRIVATE_REVIEW_DRIFT"):
        triage.run(a,b)


def test_private_input_and_no_network_or_db(monkeypatch,tmp_path):
    p,s=fixture(monkeypatch)
    tmp_path.chmod(0o755)
    a,b=tmp_path/"candidate.json",tmp_path/"summary.json"
    for path,obj in ((a,p),(b,s)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    with pytest.raises(DossierIntegrityError,match="PRIVATE_INPUT"):
        triage.run(a,b)
    import inspect
    code=inspect.getsource(triage)
    for name in ("subprocess.run(", "create_engine(", "Session(",
                 "gcloud", "INSERT INTO", "UPDATE inspection",
                 "DELETE FROM", "--apply"):
        assert name not in code


def test_cli_redacts_error_detail(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(triage,"run",lambda *a: (_ for _ in ()).throw(
        RuntimeError("PRIVATE_IDENTIFIERS_AND_DATES")))
    monkeypatch.setattr(sys,"argv",[
        "triage","--private-candidates","x","--candidate-summary","y"])
    with pytest.raises(SystemExit) as stop:
        triage.main()
    assert stop.value.code==2
    assert "PRIVATE_IDENTIFIERS_AND_DATES" not in capsys.readouterr().err
