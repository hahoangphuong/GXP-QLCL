"""Candidate reviewer Markdown must come only from exact pinned private worklists."""
from __future__ import annotations

import copy
import json
import stat

import pytest

from tools import build_inspection_period_candidate_worklists as work
from tools import analyze_inspection_period_candidate_shapes as triage
from tools import render_inspection_period_candidate_worklists as renderer
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture(monkeypatch):
    specs=[
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED","2020-02-01","2020-02-02"),
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED","2020-02-01",None),
        ("CANDIDATE_SINGLE_SOURCE_VERIFIED",None,None),
        ("CANDIDATE_MULTI_SOURCE_VERIFIED",None,None),
    ]
    rows=[]
    for i,(status,start,end) in enumerate(specs,1):
        visits=[{"ordinal":1,"started_on":"2020-02-01","ended_on":"2020-02-02"}]
        if i==4:
            visits.append({"ordinal":2,"started_on":"2020-02-10","ended_on":"2020-02-11"})
        rows.append({
            "legacy_inspection_id":i,"case_id":f"case-{i}","outcome_id":f"out-{i}",
            "planner_status":status,"source_visits":visits,
            "observed_scalar_start":start,"observed_scalar_end":end,
            "observed_period_state":"KNOWN","review_state":"UNREVIEWED",
            "reviewer_conclusion":None,"reviewer_evidence_reference":None,
            "migration_decision":"PENDING_HUMAN_APPROVAL",
            "approval_granted":False,"auto_resolved":False,
        })
    p={
        "schema_version":"gxp-inspection-period-private-candidate-review/v1",
        "candidate_count":4,"expected_segments":5,
        "candidate_cohort_sha256":"b"*64,"source_manifest_sha256":"a"*64,
        "approval_state":"NOT_APPROVED","write_authorized":False,
        "entries":rows,
    }
    s={
        "schema_version":"gxp-inspection-period-candidate-review-summary/v1",
        "private_review_sha256":_hash(p),"approved_count":0,"reviewed_count":0,
        "business_approval_verified":False,"write_authorized":False,
        "migration_authorized":False,"database_mutated":False,
        "status_counts":{"CANDIDATE_SINGLE_SOURCE_VERIFIED":3,
                         "CANDIDATE_MULTI_SOURCE_VERIFIED":1},
    }
    for m in (triage,work):
        monkeypatch.setattr(m,"PINNED_CANDIDATES",4)
        monkeypatch.setattr(m,"PINNED_SEGMENTS",5)
        monkeypatch.setattr(m,"PINNED_COHORT_SHA","b"*64)
        monkeypatch.setattr(m,"PINNED_MANIFEST_SHA","a"*64)
        monkeypatch.setattr(m,"PINNED_PRIVATE_REVIEW_SHA",_hash(p))
    monkeypatch.setattr(work,"PINNED_SHAPE_COUNTS",{k:1 for k in triage.SHAPES})
    return p,s


def test_private_markdown_contains_dates_evidence_fields_but_no_decision(monkeypatch):
    p,s=fixture(monkeypatch)
    original=copy.deepcopy((p,s))
    groups,receipt=work.build_queues(p,s)
    assert (p,s)==original
    start=renderer.markdown(groups["SCALAR_SOURCE_START_ONLY"])
    multi=renderer.markdown(groups["MULTI_SCALAR_BOTH_NULL"])
    assert "01/02/2020" in start
    assert "02/02/2020" in start
    assert "case-2" in start
    assert "case-1" not in start
    assert "Đợt 2: 10/02/2020" in multi
    assert "CHƯA PHÊ DUYỆT" in start
    assert "migration" in start.lower()
    assert "Người rà soát" in start


def test_outputs_are_0600_and_original_files_unchanged(monkeypatch,tmp_path):
    p,s=fixture(monkeypatch)
    tmp_path.chmod(0o700)
    a,b=(tmp_path/n for n in ("candidate-review-packets.json",
                             "candidate-review-summary.json"))
    for path,obj in ((a,p),(b,s)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    work.create_queues(a,b,tmp_path)
    before={p.name:p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    receipt=renderer.create_sheets(a,b,tmp_path)
    assert receipt["created_worksheets"]==4
    assert receipt["candidate_count"]==4
    assert receipt["approved_count"]==0
    assert receipt["migration_authorized"] is False
    sheets=list(tmp_path.glob("candidate-sheet-*.md"))
    assert len(sheets)==4
    for sheet in sheets:
        assert stat.S_IMODE(sheet.stat().st_mode)==0o600
        assert sheet.read_text(encoding="utf-8").startswith("# PHIẾU")
    for n,raw in before.items():
        assert (tmp_path/n).read_bytes()==raw
    with pytest.raises(DossierIntegrityError,match="SHEET_OUTPUT_EXISTS"):
        renderer.create_sheets(a,b,tmp_path)


def test_tampered_worklist_cannot_be_printed(monkeypatch,tmp_path):
    p,s=fixture(monkeypatch)
    tmp_path.chmod(0o700)
    a,b=tmp_path/"private.json",tmp_path/"summary.json"
    for path,obj in ((a,p),(b,s)):
        path.write_text(json.dumps(obj)); path.chmod(0o600)
    work.create_queues(a,b,tmp_path)
    path=tmp_path/"candidate-worklist-scalar-source-start-only.json"
    data=json.loads(path.read_text())
    data["entries"][0]["case_id"]="spoofed"
    path.write_text(json.dumps(data)); path.chmod(0o600)
    with pytest.raises(DossierIntegrityError,match="SHEET_SOURCE_TAMPER"):
        renderer.create_sheets(a,b,tmp_path)
    assert not list(tmp_path.glob("candidate-sheet-*.md"))


def test_tampered_aggregate_receipt_blocks_all_prints(monkeypatch,tmp_path):
    p,s=fixture(monkeypatch)
    tmp_path.chmod(0o700)
    a,b=tmp_path/"private.json",tmp_path/"summary.json"
    for path,obj in ((a,p),(b,s)):
        path.write_text(json.dumps(obj)); path.chmod(0o600)
    work.create_queues(a,b,tmp_path)
    path=tmp_path/"candidate-worklists-receipt.json"
    value=json.loads(path.read_text())
    value["approved_count"]=1
    path.write_text(json.dumps(value)); path.chmod(0o600)
    with pytest.raises(DossierIntegrityError,match="SHEET_RECEIPT_TAMPER"):
        renderer.create_sheets(a,b,tmp_path)


def test_renderer_never_exposes_raw_case_errors(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(renderer,"create_sheets",
        lambda *args: (_ for _ in ()).throw(RuntimeError("PRIVATE_CASE_05")))
    monkeypatch.setattr(sys,"argv",[
        "render","--private-candidates","p","--candidate-summary","s",
        "--private-output-dir","o"])
    with pytest.raises(SystemExit) as result:
        renderer.main()
    assert result.value.code==2
    assert "PRIVATE_CASE_05" not in capsys.readouterr().err
