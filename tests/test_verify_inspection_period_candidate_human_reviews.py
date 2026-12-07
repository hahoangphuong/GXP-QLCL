"""Candidate human documentary findings are not business approvals or migrations."""
from __future__ import annotations

import copy
import json
import stat

import pytest

from tools import verify_inspection_period_candidate_human_reviews as human
from tools import analyze_inspection_period_candidate_shapes as triage
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def sample(monkeypatch):
    rows=[]
    for i, multi in ((1,False),(2,True)):
        visits=[{"ordinal":1,"started_on":"2020-01-10",
                 "ended_on":"2020-01-12"}]
        if multi:
            visits.append({"ordinal":2,"started_on":"2020-02-10",
                           "ended_on":"2020-02-12"})
        rows.append({
            "legacy_inspection_id":i,
            "case_id":f"case-{i}",
            "outcome_id":f"outcome-{i}",
            "planner_status":("CANDIDATE_MULTI_SOURCE_VERIFIED"
                              if multi else "CANDIDATE_SINGLE_SOURCE_VERIFIED"),
            "source_visits":visits,
            "observed_scalar_start":None,
            "observed_scalar_end":None,
            "review_state":"UNREVIEWED",
            "reviewer_conclusion":None,
            "reviewer_evidence_reference":None,
            "migration_decision":"PENDING_HUMAN_APPROVAL",
            "approval_granted":False,
            "auto_resolved":False,
        })
    packet={"entries":rows}
    summary={"source": "synthetic"}
    digest=_hash(packet)
    monkeypatch.setattr(human,"PINNED_PRIVATE_REVIEW_SHA",digest)
    monkeypatch.setattr(human,"PINNED_CANDIDATES",2)
    monkeypatch.setattr(human,"PINNED_SEGMENTS",3)
    monkeypatch.setattr(human,"analyze_candidate_shapes",
        lambda p,s: {
            "candidate_count":2,"source_segment_count":3,
            "candidate_scalar_shapes":{},
        })
    summary["private_review_sha256"]=digest
    register=human.empty_register(digest)
    return packet,summary,register


def conclusion(row,code="SOURCE_VISITS_SUPPORTED"):
    return {
        "legacy_inspection_id":row["legacy_inspection_id"],
        "case_id":row["case_id"], "outcome_id":row["outcome_id"],
        "decision":code,
        "confirmed_visits":copy.deepcopy(row["source_visits"])
            if code=="SOURCE_VISITS_SUPPORTED" else None,
        "reviewer_reference":"INSPECTOR-EXAMPLE-001",
        "reviewed_on":"2026-12-07",
        "rationale":"Signed original inspection records support this exact visit.",
        "evidence":[
            {"type":"INSPECTION_MINUTES","reference":"MIN-1",
             "location":"p. 1", "observed_on":"2020-01-12",
             "visit_ordinal":1},
            {"type":"INSPECTION_DECISION","reference":"DEC-2",
             "location":"p. 2", "observed_on":None,
             "visit_ordinal":None},
        ] + ([
            {"type":"VISIT_RECORD","reference":"VISIT-2",
             "location":"p. 3", "observed_on":"2020-02-12",
             "visit_ordinal":2}
        ] if len(row["source_visits"]) > 1 else []),
    }


def test_empty_register_returns_no_business_decisions(monkeypatch):
    packet,summary,register=sample(monkeypatch)
    before=copy.deepcopy((packet,summary,register))
    result=human.validate_candidate_reviews(packet,summary,register)
    assert (packet,summary,register)==before
    assert result["candidate_count"]==2
    assert result["reviewed_count"]==0
    assert result["unreviewed_count"]==2
    assert result["review_conclusion_counts"]=={}
    assert result["business_approval_verified"] is False
    assert result["owner_freshness_verified"] is False
    assert result["migration_authorized"] is False
    assert result["database_mutated"] is False


def test_both_one_visit_and_two_visit_support_requires_exact_periods(monkeypatch):
    packet,summary,register=sample(monkeypatch)
    register["entries"]=[conclusion(row) for row in packet["entries"]]
    result=human.validate_candidate_reviews(packet,summary,register)
    assert result["reviewed_count"]==2
    assert result["review_conclusion_counts"]=={"SOURCE_VISITS_SUPPORTED":2}
    assert result["migration_authorized"] is False
    assert "case-1" not in json.dumps(result)
    assert "MIN-1" not in json.dumps(result)


@pytest.mark.parametrize("decision",["CONTRADICTORY_EVIDENCE","INSUFFICIENT_EVIDENCE"])
def test_unresolved_conclusions_do_not_assume_dates(monkeypatch,decision):
    packet,summary,register=sample(monkeypatch)
    register["entries"]=[conclusion(packet["entries"][0],decision)]
    result=human.validate_candidate_reviews(packet,summary,register)
    assert result["review_conclusion_counts"]=={decision:1}
    assert result["migration_authorized"] is False


@pytest.mark.parametrize("defect,gate",[
    ("unknown","REVIEW_CASE"),
    ("duplicate","REVIEW_CASE"),
    ("wrong_owner","REVIEW_OWNER_DRIFT"),
    ("extra","REVIEW_ENTRY_FIELDS"),
    ("approved","REVIEW_DECISION"),
    ("short_reviewer","REVIEW_METADATA"),
    ("invalid_day","DATE_FORMAT"),
    ("evidence_missing","REVIEW_EVIDENCE"),
    ("evidence_unknown","REVIEW_EVIDENCE_TYPE"),
    ("evidence_duplicate","REVIEW_EVIDENCE_DUPLICATE"),
    ("missing_visits","REVIEW_VISIT_COUNT"),
    ("wrong_ordinal","REVIEW_VISIT_ORDINAL"),
    ("reverse","REVIEW_VISIT_INTERVAL"),
    ("source_mismatch","REVIEW_SOURCE_MISMATCH"),
    ("one_kind","REVIEW_INDEPENDENT_EVIDENCE"),
    ("no_minutes","REVIEW_PRIMARY_VISIT_EVIDENCE"),
    ("missing_visit_ordinal","REVIEW_EVIDENCE_TYPE"),
    ("bad_visit_ordinal","REVIEW_EVIDENCE_VISIT_ORDINAL"),
    ("unbound_primary","REVIEW_EACH_VISIT_PRIMARY_EVIDENCE"),
    ("unresolved_dates","REVIEW_UNRESOLVED_VISITS"),
])
def test_bad_conclusions_rejected(monkeypatch,defect,gate):
    packet,summary,register=sample(monkeypatch)
    entry=conclusion(packet["entries"][0])
    register["entries"]=[entry]
    if defect=="unknown":
        entry["legacy_inspection_id"]=99
    elif defect=="duplicate":
        register["entries"].append(copy.deepcopy(entry))
    elif defect=="wrong_owner":
        entry["outcome_id"]="outcome-99"
    elif defect=="extra":
        entry["migration_authorized"]=True
    elif defect=="approved":
        entry["decision"]="APPROVED_FOR_MIGRATION"
    elif defect=="short_reviewer":
        entry["reviewer_reference"]="a"
    elif defect=="invalid_day":
        entry["reviewed_on"]="2026-99-01"
    elif defect=="evidence_missing":
        entry["evidence"]=[]
    elif defect=="evidence_unknown":
        entry["evidence"][0]["type"]="UNSUPPORTED"
    elif defect=="evidence_duplicate":
        entry["evidence"][1]=copy.deepcopy(entry["evidence"][0])
    elif defect=="missing_visits":
        entry["confirmed_visits"]=[]
    elif defect=="wrong_ordinal":
        entry["confirmed_visits"][0]["ordinal"]=2
    elif defect=="reverse":
        entry["confirmed_visits"][0]["started_on"]="2020-01-13"
    elif defect=="source_mismatch":
        entry["confirmed_visits"][0]["ended_on"]="2020-01-11"
    elif defect=="one_kind":
        entry["evidence"][1]["type"]="INSPECTION_MINUTES"
    elif defect=="no_minutes":
        entry["evidence"][0]["type"]="FORMAL_AMENDMENT"
    elif defect=="missing_visit_ordinal":
        del entry["evidence"][0]["visit_ordinal"]
    elif defect=="bad_visit_ordinal":
        entry["evidence"][0]["visit_ordinal"]=3
    elif defect=="unbound_primary":
        entry["evidence"][0]["visit_ordinal"]=None
    elif defect=="unresolved_dates":
        entry["decision"]="INSUFFICIENT_EVIDENCE"
    with pytest.raises(DossierIntegrityError,match=gate):
        human.validate_candidate_reviews(packet,summary,register)


def test_multipart_visit_swap_is_rejected(monkeypatch):
    packet,summary,register=sample(monkeypatch)
    row=packet["entries"][1]
    entry=conclusion(row)
    entry["confirmed_visits"][0]["started_on"]="2020-01-11"
    register["entries"]=[entry]
    with pytest.raises(DossierIntegrityError,match="REVIEW_SOURCE_MISMATCH"):
        human.validate_candidate_reviews(packet,summary,register)


def test_synthetic_private_initialization_and_successor(monkeypatch,tmp_path):
    packet,summary,reg=sample(monkeypatch)
    tmp_path.chmod(0o700)
    sources=[tmp_path/"packet.json",tmp_path/"summary.json"]
    for path,obj in zip(sources,(packet,summary)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    base=tmp_path/"human.json"
    initial=human.run(*sources,base,initialize=True)
    assert initial["reviewed_count"]==0
    assert stat.S_IMODE(base.stat().st_mode)==0o600
    with pytest.raises(DossierIntegrityError,match="REVIEW_INITIALIZE_OUTPUT"):
        human.run(*sources,base,initialize=True)
    additions=tmp_path/"additions.json"
    incoming={
        "schema_version":"gxp-inspection-period-candidate-human-review-additions/v1",
        "source_private_candidate_sha256":_hash(packet),
        "base_register_sha256":_hash(reg),
        "entries":[conclusion(packet["entries"][0])],
    }
    additions.write_text(json.dumps(incoming))
    additions.chmod(0o600)
    next_reg=tmp_path/"successor.json"
    result=human.run(*sources,base,successor=next_reg,additions=additions)
    assert result["reviewed_count"]==1
    assert result["newly_recorded_count"]==1
    assert result["source_register_unchanged"] is True
    assert json.loads(base.read_text())==reg
    assert stat.S_IMODE(next_reg.stat().st_mode)==0o600
    with pytest.raises(DossierIntegrityError,match="REVIEW_SUCCESSOR_OUTPUT"):
        human.run(*sources,base,successor=next_reg,additions=additions)


def test_stale_additions_and_replay_fail_closed(monkeypatch,tmp_path):
    packet,summary,reg=sample(monkeypatch)
    tmp_path.chmod(0o700)
    a,b,c,d,e=[tmp_path/n for n in
        ("packet.json","summary.json","original.json","add.json","new.json")]
    for path,obj in ((a,packet),(b,summary),(c,reg)):
        path.write_text(json.dumps(obj));path.chmod(0o600)
    update={
        "schema_version":"gxp-inspection-period-candidate-human-review-additions/v1",
        "source_private_candidate_sha256":_hash(packet),
        "base_register_sha256":"f"*64,
        "entries":[conclusion(packet["entries"][0])],
    }
    d.write_text(json.dumps(update));d.chmod(0o600)
    with pytest.raises(DossierIntegrityError,match="REVIEW_STALE_OR_INVALID_ADDITIONS"):
        human.run(a,b,c,successor=e,additions=d)
    assert not e.exists()
    update["base_register_sha256"]=_hash(reg)
    d.write_text(json.dumps(update))
    human.run(a,b,c,successor=e,additions=d)
    with pytest.raises(DossierIntegrityError,match="REVIEW_STALE_OR_INVALID_ADDITIONS"):
        human.run(a,b,e,successor=tmp_path/"replay.json",additions=d)


def test_existing_register_cannot_be_modified_through_reviewer_tool(monkeypatch):
    p,s,r=sample(monkeypatch)
    old=copy.deepcopy(r)
    r["entries"]=[conclusion(p["entries"][0])]
    human.validate_candidate_reviews(p,s,r)
    assert old["entries"]==[]
    assert human.empty_register(_hash(p))==old


def test_cli_redacts_untrusted_errors(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(human,"run",lambda *a,**k:
        (_ for _ in ()).throw(RuntimeError("SECRET_CASE_DATE")))
    monkeypatch.setattr(sys,"argv",[
        "review","--private-candidates","p","--candidate-summary","s",
        "--human-reviews","r"])
    with pytest.raises(SystemExit) as exc:
        human.main()
    assert exc.value.code==2
    assert "SECRET_CASE_DATE" not in capsys.readouterr().err


def test_no_database_or_apply_code():
    import inspect
    code=inspect.getsource(human)
    for banned in ("subprocess.run(","create_engine(","Session(","gcloud",
                   "INSERT INTO","UPDATE inspection","DELETE FROM","--apply"):
        assert banned not in code


def test_multivisit_primary_reference_must_cover_both_visits(monkeypatch):
    packet,summary,register=sample(monkeypatch)
    entry=conclusion(packet["entries"][1])
    entry["evidence"]=[e for e in entry["evidence"]
                       if e["visit_ordinal"] != 2]
    register["entries"]=[entry]
    with pytest.raises(DossierIntegrityError,
                       match="REVIEW_EACH_VISIT_PRIMARY_EVIDENCE"):
        human.validate_candidate_reviews(packet,summary,register)


def test_multivisit_primary_document_cannot_be_misattributed(monkeypatch):
    packet,summary,register=sample(monkeypatch)
    entry=conclusion(packet["entries"][1])
    entry["evidence"][-1]["visit_ordinal"]=1
    register["entries"]=[entry]
    with pytest.raises(DossierIntegrityError,
                       match="REVIEW_EACH_VISIT_PRIMARY_EVIDENCE"):
        human.validate_candidate_reviews(packet,summary,register)


@pytest.mark.parametrize("bad,expected",[
    ("duplicate_existing","REVIEW_DUPLICATE_EXISTING"),
    ("out_of_cohort","REVIEW_CASE"),
    ("wrong_owner","REVIEW_OWNER_DRIFT"),
    ("unsupported_conclusion","REVIEW_DECISION"),
    ("missing_evidence","REVIEW_EVIDENCE"),
    ("duplicate_new","REVIEW_CASE"),
])
def test_adversarial_successor_additions_cannot_bypass_original_owner(
        monkeypatch,tmp_path,bad,expected):
    packet,summary,register=sample(monkeypatch)
    tmp_path.chmod(0o700)
    a,b,c,d,e=[tmp_path / n for n in
               ("packet.json","summary.json","base.json","additions.json","next.json")]
    if bad=="duplicate_existing":
        register["entries"]=[conclusion(packet["entries"][0])]
    for path,object_ in ((a,packet),(b,summary),(c,register)):
        path.write_text(json.dumps(object_));path.chmod(0o600)
    one=conclusion(packet["entries"][0])
    if bad=="out_of_cohort":
        one["legacy_inspection_id"]=99
    elif bad=="wrong_owner":
        one["case_id"]="different-case"
    elif bad=="unsupported_conclusion":
        one["decision"]="APPROVED"
    elif bad=="missing_evidence":
        one["evidence"]=[]
    addition={
        "schema_version":"gxp-inspection-period-candidate-human-review-additions/v1",
        "source_private_candidate_sha256":_hash(packet),
        "base_register_sha256":_hash(register),
        "entries":[one,copy.deepcopy(one)] if bad=="duplicate_new" else [one],
    }
    d.write_text(json.dumps(addition));d.chmod(0o600)
    with pytest.raises(DossierIntegrityError,match=expected):
        human.run(a,b,c,successor=e,additions=d)
    assert not e.exists()
    assert json.loads(c.read_text())==register


def test_successor_caps_one_batch_at_sixty_manual_findings(monkeypatch,tmp_path):
    packet,summary,reg=sample(monkeypatch)
    tmp_path.chmod(0o700)
    a,b,c,d,e=[tmp_path/n for n in
                ("pack.json","summary.json","reg.json","add.json","out.json")]
    for path,obj in ((a,packet),(b,summary),(c,reg)):
        path.write_text(json.dumps(obj));path.chmod(0o600)
    addition={
        "schema_version":"gxp-inspection-period-candidate-human-review-additions/v1",
        "source_private_candidate_sha256":_hash(packet),
        "base_register_sha256":_hash(reg),
        "entries":[conclusion(packet["entries"][0])]*61,
    }
    d.write_text(json.dumps(addition));d.chmod(0o600)
    with pytest.raises(DossierIntegrityError,
                       match="REVIEW_STALE_OR_INVALID_ADDITIONS"):
        human.run(a,b,c,successor=e,additions=d)
    assert not e.exists()


def test_legacy_conflict_and_candidate_review_registers_remain_disjoint():
    assert human.SCHEMA == "gxp-inspection-period-private-candidate-human-reviews/v1"
    assert "candidate" in human.SCHEMA
    assert human.SUPPORTED == "SOURCE_VISITS_SUPPORTED"
    assert "APPROVED" not in human.DECISIONS


def test_register_default_source_digest_is_resolved_at_call_time(monkeypatch):
    """Regression for a captured module-level SHA in Python default args.

    Initialization and successor must use the same validated source cohort,
    including isolated synthetic cohorts, rather than a stale import-time SHA.
    """
    packet, summary, _ = sample(monkeypatch)
    sha = _hash(packet)
    assert human.empty_register()["source_private_candidate_sha256"] == sha
    changed = "d" * 64
    monkeypatch.setattr(human, "PINNED_PRIVATE_REVIEW_SHA", changed)
    assert human.empty_register()["source_private_candidate_sha256"] == changed
    assert human.empty_register(sha)["source_private_candidate_sha256"] == sha
    assert human.empty_register()["entries"] == []


def test_initialize_then_successor_use_identical_live_source_binding(
        monkeypatch, tmp_path):
    packet, summary, _ = sample(monkeypatch)
    tmp_path.chmod(0o700)
    a, b, base, additions, successor = [
        tmp_path / x for x in (
            "packets.json", "summary.json", "base.json",
            "additions.json", "successor.json"
        )
    ]
    for path, data in ((a, packet), (b, summary)):
        path.write_text(json.dumps(data))
        path.chmod(0o600)
    initial = human.run(a, b, base, initialize=True)
    assert initial["reviewed_count"] == 0
    original = json.loads(base.read_text())
    assert original["source_private_candidate_sha256"] == _hash(packet)
    manual = {
        "schema_version":
            "gxp-inspection-period-candidate-human-review-additions/v1",
        "source_private_candidate_sha256": _hash(packet),
        "base_register_sha256": _hash(original),
        "entries": [conclusion(packet["entries"][1])],
    }
    additions.write_text(json.dumps(manual))
    additions.chmod(0o600)
    result = human.run(a, b, base, successor=successor, additions=additions)
    assert result["reviewed_count"] == 1
    new = json.loads(successor.read_text())
    assert new["source_private_candidate_sha256"] == _hash(packet)
    assert new["entries"][0]["legacy_inspection_id"] == 2
    assert json.loads(base.read_text()) == original
    assert result["migration_authorized"] is False
