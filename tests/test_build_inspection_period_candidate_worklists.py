"""Candidate worklists remain private, disjoint and unapproved."""
from __future__ import annotations

import copy
import json
import stat

import pytest

from tools import build_inspection_period_candidate_worklists as queues
from tools import analyze_inspection_period_candidate_shapes as triage
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def evidence(monkeypatch):
    rows = []
    shapes = [
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED","2020-03-01","2020-03-03"),
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED","2020-03-01",None),
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED",None,None),
        ("CANDIDATE_MULTI_SOURCE_VERIFIED",None,None),
    ]
    for ident,(status,start,end) in enumerate(shapes,1):
        visits = [{"ordinal":1,"started_on":"2020-03-01","ended_on":"2020-03-03"}]
        if ident==4:
            visits.append({"ordinal":2,"started_on":"2020-04-07","ended_on":"2020-04-09"})
        rows.append({
            "legacy_inspection_id":ident,"case_id":f"case-{ident}",
            "outcome_id":f"outcome-{ident}",
            "planner_status":status,
            "source_visits":visits,
            "observed_scalar_start":start,
            "observed_scalar_end":end,
            "observed_period_state":"KNOWN",
            "review_requirements":["Original document"],
            "review_state":"UNREVIEWED",
            "reviewer_conclusion":None,
            "reviewer_evidence_reference":None,
            "migration_decision":"PENDING_HUMAN_APPROVAL",
            "approval_granted":False,
            "auto_resolved":False,
        })
    packet={
        "schema_version":"gxp-inspection-period-private-candidate-review/v1",
        "candidate_count":4,"expected_segments":5,
        "source_manifest_sha256":"a"*64,
        "candidate_cohort_sha256":"b"*64,
        "approval_state":"NOT_APPROVED",
        "write_authorized":False,
        "entries":rows,
    }
    summary={
        "schema_version":"gxp-inspection-period-candidate-review-summary/v1",
        "private_review_sha256":_hash(packet),
        "approved_count":0,"reviewed_count":0,
        "business_approval_verified":False,
        "write_authorized":False,
        "migration_authorized":False,
        "database_mutated":False,
        "status_counts":{
            "CANDIDATE_SINGLE_SOURCE_VERIFIED":3,
            "CANDIDATE_MULTI_SOURCE_VERIFIED":1,
        },
    }
    for module in (triage,queues):
        monkeypatch.setattr(module,"PINNED_PRIVATE_REVIEW_SHA",_hash(packet))
        monkeypatch.setattr(module,"PINNED_COHORT_SHA","b"*64)
        monkeypatch.setattr(module,"PINNED_MANIFEST_SHA","a"*64)
        monkeypatch.setattr(module,"PINNED_CANDIDATES",4)
        monkeypatch.setattr(module,"PINNED_SEGMENTS",5)
    monkeypatch.setattr(queues,"PINNED_SHAPE_COUNTS",{
        key:1 for key in triage.SHAPES
    })
    return packet,summary


def test_exact_four_way_partition_and_no_generated_review(monkeypatch):
    p,s=evidence(monkeypatch)
    original=copy.deepcopy((p,s))
    groups,receipt=queues.build_queues(p,s)
    assert (p,s)==original
    ids=[]
    assert set(groups)==set(triage.SHAPES)
    for shape,group in groups.items():
        assert group["case_count"]==1
        assert group["group"]==shape
        assert group["migration_authorized"] is False
        assert group["business_approval_verified"] is False
        assert group["database_mutated"] is False
        assert group["review_state"]=="UNREVIEWED"
        entry=group["entries"][0]
        assert entry["reviewer_conclusion"] is None
        assert entry["reviewer_evidence"] is None
        ids.append(entry["legacy_inspection_id"])
        assert receipt["group_private_sha256"][shape]==_hash(group)
    assert ids==[1,2,3,4]
    assert receipt["candidate_count"]==4
    assert receipt["segment_count"]==5
    assert receipt["approved_count"]==0
    assert receipt["reviewed_count"]==0
    assert "case-1" not in json.dumps(receipt)
    assert "2020-03-01" not in json.dumps(receipt)


@pytest.mark.parametrize("defect,gate",[
    ("candidate_removed","POPULATION"),
    ("scalar_changed","SCALAR_MISMATCH"),
    ("fake_review","ROW_APPROVAL"),
    ("fake_approval","UNAUTHORIZED_OR_DRIFT"),
    ("duplicate_case","OWNER"),
    ("overlap","VISIT_INTERVAL"),
    ("group_count","PINNED_COHORT"),
])
def test_review_queue_rejects_data_drift(monkeypatch,defect,gate):
    p,s=evidence(monkeypatch)
    if defect=="candidate_removed":
        p["entries"].pop()
    elif defect=="scalar_changed":
        p["entries"][1]["observed_scalar_start"]="2020-03-02"
    elif defect=="fake_review":
        p["entries"][0]["review_state"]="APPROVED"
    elif defect=="fake_approval":
        s["approved_count"]=1
    elif defect=="duplicate_case":
        p["entries"][1]["case_id"]=p["entries"][0]["case_id"]
    elif defect=="overlap":
        p["entries"][3]["source_visits"][1]["started_on"]="2020-03-03"
    elif defect=="group_count":
        queues.PINNED_SHAPE_COUNTS["SCALAR_SOURCE_START_ONLY"]=2
    if defect not in {"fake_approval","group_count"}:
        s["private_review_sha256"]=_hash(p)
    with pytest.raises(DossierIntegrityError,match=gate):
        queues.build_queues(p,s)


def test_output_is_private_atomic_and_refuses_existing(monkeypatch,tmp_path):
    p,s=evidence(monkeypatch)
    tmp_path.chmod(0o700)
    a=tmp_path/"candidate-review-packets.json"
    b=tmp_path/"candidate-review-summary.json"
    for path,value in ((a,p),(b,s)):
        path.write_text(json.dumps(value))
        path.chmod(0o600)
    old=(a.read_bytes(),b.read_bytes())
    receipt=queues.create_queues(a,b,tmp_path)
    assert receipt["candidate_count"]==4
    assert receipt["approved_count"]==0
    outputs=list(tmp_path.glob("candidate-worklist-*.json"))
    assert len(outputs)==4
    for f in outputs+[tmp_path/"candidate-worklists-receipt.json"]:
        assert stat.S_IMODE(f.stat().st_mode)==0o600
    assert (a.read_bytes(),b.read_bytes())==old
    with pytest.raises(DossierIntegrityError,match="OUTPUT_ALREADY_EXISTS"):
        queues.create_queues(a,b,tmp_path)
    assert len(list(tmp_path.glob("candidate-worklist-*.json")))==4


def test_public_directory_and_symlink_are_blocked(monkeypatch,tmp_path):
    p,s=evidence(monkeypatch)
    tmp_path.chmod(0o700)
    a,b=(tmp_path / n for n in ("candidate.json","summary.json"))
    for path,value in ((a,p),(b,s)):
        path.write_text(json.dumps(value))
        path.chmod(0o600)
    tmp_path.chmod(0o755)
    with pytest.raises(DossierIntegrityError,match="PRIVATE_INPUT"):
        queues.create_queues(a,b,tmp_path)
    tmp_path.chmod(0o700)
    link=tmp_path/"linked-candidate.json"
    link.symlink_to(a)
    with pytest.raises(DossierIntegrityError,match="PRIVATE_INPUT"):
        queues.create_queues(link,b,tmp_path)


def test_cli_redacts_private_runtime_failure(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(queues,"create_queues",
        lambda *a: (_ for _ in ()).throw(RuntimeError("PRIVATE_CASE_ABC")))
    monkeypatch.setattr(sys,"argv",[
        "queue","--private-candidates","p","--candidate-summary","s",
        "--private-output-dir","out",
    ])
    with pytest.raises(SystemExit) as exitinfo:
        queues.main()
    assert exitinfo.value.code==2
    assert "PRIVATE_CASE_ABC" not in capsys.readouterr().err


def test_no_database_or_network_access():
    import inspect
    source=inspect.getsource(queues)
    for token in ("subprocess.run(","create_engine(","Session(","gcloud",
                  "INSERT INTO","UPDATE inspection","DELETE FROM","--apply"):
        assert token not in source
