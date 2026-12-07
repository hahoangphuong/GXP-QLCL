"""Batch XXXII: candidate packets do not confer approval or modify source owners."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import stat

import pytest

from tools import build_inspection_period_candidate_review as review
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture(monkeypatch):
    rows = []
    for i in range(1, 4):
        multiple = i == 3
        visits = [{"ordinal": 1, "started_on": "2020-01-10",
                   "ended_on": "2020-01-11"}]
        if multiple:
            visits.append({"ordinal": 2, "started_on": "2020-02-10",
                           "ended_on": "2020-02-12"})
        rows.append({
            "legacy_inspection_id": i,
            "case_id": f"case-{i}",
            "outcome_id": f"outcome-{i}",
            "planner_status": ("CANDIDATE_MULTI_SOURCE_VERIFIED"
                               if multiple else "CANDIDATE_SINGLE_SOURCE_VERIFIED"),
            "decision": "PENDING_HUMAN_APPROVAL",
            "source_visits": visits, "current_visits": [],
            "observed_scalar_start": None, "observed_scalar_end": None,
            "observed_period_state": None, "source_state": "KNOWN",
        })
    blocked = {
        "legacy_inspection_id": 4, "planner_status": "CONFLICT_SCALAR_DATE",
        "decision": "DO_NOT_MIGRATE", "case_id": "case-4",
        "outcome_id": "outcome-4",
    }
    records = rows + [blocked]
    cohort_digest = _hash(rows)
    manifest = {
        "records": records,
        "candidate_count": 3, "expected_candidate_segments": 4,
        "approval_state": "NOT_APPROVED", "write_authorized": False,
    }
    receipt = {
        "source_rows": 4,
        "private_manifest_canonical_sha256": _hash(manifest),
        "candidate_cohort_sha256": cohort_digest,
    }
    v = {"private_dossier_integrity": "VERIFIED",
         "baseline_check": "MATCHED"}
    monkeypatch.setattr(review, "PINNED_MANIFEST_SHA", _hash(manifest))
    monkeypatch.setattr(review, "PINNED_COHORT_SHA", cohort_digest)
    monkeypatch.setattr(review, "PINNED_CANDIDATES", 3)
    monkeypatch.setattr(review, "PINNED_SEGMENTS", 4)
    monkeypatch.setattr(review, "PINNED_STATUS_COUNTS", {
        "CANDIDATE_SINGLE_SOURCE_VERIFIED": 2,
        "CANDIDATE_MULTI_SOURCE_VERIFIED": 1,
    })
    return manifest, receipt, v


def test_candidates_are_unreviewed_and_no_blocked_row_is_promoted(monkeypatch):
    args = fixture(monkeypatch)
    before = copy.deepcopy(args)
    detail, summary = review.project_candidates(*args)
    assert args == before
    assert summary["candidate_count"] == 3
    assert summary["segment_count"] == 4
    assert summary["status_counts"] == {
        "CANDIDATE_SINGLE_SOURCE_VERIFIED": 2,
        "CANDIDATE_MULTI_SOURCE_VERIFIED": 1,
    }
    assert [p["legacy_inspection_id"] for p in detail["entries"]] == [1, 2, 3]
    assert all(p["review_state"] == "UNREVIEWED"
               and p["reviewer_conclusion"] is None
               and p["reviewer_evidence_reference"] is None
               and p["approval_granted"] is False
               and p["auto_resolved"] is False
               and p["migration_decision"] == "PENDING_HUMAN_APPROVAL"
               for p in detail["entries"])
    assert len(detail["entries"][2]["source_visits"]) == 2
    assert detail["entries"][2]["source_visits"][0]["ended_on"] < (
        detail["entries"][2]["source_visits"][1]["started_on"])
    assert summary["approved_count"] == 0
    assert summary["business_approval_verified"] is False
    assert summary["migration_authorized"] is False
    assert summary["database_mutated"] is False
    assert summary["private_review_sha256"] == _hash(detail)
    assert "case-1" not in json.dumps(summary)
    assert "2020-01" not in json.dumps(summary)


@pytest.mark.parametrize("change,gate", [
    ("verified", "DOSSIER"),
    ("hash", "DOSSIER"),
    ("manifest_pinned", "PINNED"),
    ("cohort_hash", "PINNED"),
    ("approved", "UNAUTHORIZED"),
    ("write_flag", "UNAUTHORIZED"),
    ("candidate_count", "UNAUTHORIZED"),
    ("missing_record", "POPULATION"),
    ("cohort_changed", "CANDIDATE_COHORT"),
    ("duplicate_owner", "OWNER_IDENTITY"),
    ("duplicate_outcome", "OWNER_IDENTITY"),
    ("missing_case", "OWNER_IDENTITY"),
    ("promotion", "CANDIDATE_COHORT"),
    ("current_visit", "CANDIDATE_COHORT"),
    ("ordinal", "CANDIDATE_COHORT"),
    ("invalid_date", "CANDIDATE_COHORT"),
    ("visit_overlap", "CANDIDATE_COHORT"),
])
def test_candidate_projection_denies_mutations_and_invalid_lineage(monkeypatch,change,gate):
    manifest, receipt, verified = fixture(monkeypatch)
    rows = manifest["records"]
    if change == "verified":
        verified["private_dossier_integrity"] = "NO"
    elif change == "hash":
        receipt["private_manifest_canonical_sha256"] = "a" * 64
    elif change == "manifest_pinned":
        receipt["private_manifest_canonical_sha256"] = "b" * 64
        monkeypatch.setattr(review, "PINNED_MANIFEST_SHA", "a" * 64)
    elif change == "cohort_hash":
        receipt["candidate_cohort_sha256"] = "b" * 64
    elif change == "approved":
        manifest["approval_state"] = "APPROVED"
    elif change == "write_flag":
        manifest["write_authorized"] = True
    elif change == "candidate_count":
        manifest["candidate_count"] = 4
    elif change == "missing_record":
        rows.pop()
    elif change == "cohort_changed":
        rows[0]["observed_scalar_start"] = "2020-01-10"
    elif change == "duplicate_owner":
        rows[1]["case_id"] = rows[0]["case_id"]
    elif change == "duplicate_outcome":
        rows[1]["outcome_id"] = rows[0]["outcome_id"]
    elif change == "missing_case":
        rows[0]["case_id"] = None
    elif change == "promotion":
        rows[0]["decision"] = "APPROVED"
    elif change == "current_visit":
        rows[0]["current_visits"].append({"ordinal": 1})
    elif change == "ordinal":
        rows[0]["source_visits"][0]["ordinal"] = 2
    elif change == "invalid_date":
        rows[0]["source_visits"][0]["started_on"] = "2020-99-99"
    elif change == "visit_overlap":
        rows[2]["source_visits"][1]["started_on"] = "2020-01-11"
    if change not in {"hash","manifest_pinned"}:
        receipt["private_manifest_canonical_sha256"] = _hash(manifest)
    with pytest.raises(DossierIntegrityError):
        review.project_candidates(manifest,receipt,verified)


def test_reject_public_or_existing_outputs(monkeypatch,tmp_path):
    fixture(monkeypatch)
    shared = tmp_path/"shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    with pytest.raises(DossierIntegrityError,match="PRIVATE_OUTPUT"):
        review.create_candidate_review(
            tmp_path/"m",tmp_path/"r",tmp_path/"b",
            shared/"detail.json",shared/"summary.json")


def test_existing_output_cannot_be_replaced(monkeypatch,tmp_path):
    fixture(monkeypatch)
    tmp_path.chmod(0o700)
    output = tmp_path/"detail.json"
    output.write_text("immutable")
    output.chmod(0o600)
    with pytest.raises(DossierIntegrityError,match="PRIVATE_OUTPUT"):
        review.create_candidate_review(
            tmp_path/"m",tmp_path/"r",tmp_path/"b",
            output,tmp_path/"summary.json")
    assert output.read_text() == "immutable"


def test_cli_suppresses_private_exceptions(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(review,"create_candidate_review",
        lambda *a: (_ for _ in ()).throw(RuntimeError("PRIVATE_CASE_AND_DATE")))
    monkeypatch.setattr(sys,"argv",[
        "candidates","--private-manifest","m","--receipt","r",
        "--baseline","b","--private-output","p","--summary-output","s"])
    with pytest.raises(SystemExit) as stopped:
        review.main()
    assert stopped.value.code == 2
    assert "PRIVATE_CASE_AND_DATE" not in capsys.readouterr().err


def test_no_sql_or_network_write_code():
    import inspect
    s = inspect.getsource(review)
    for token in ("subprocess.run(", "create_engine(", "Session(", "gcloud",
                  "INSERT INTO", "DELETE FROM", "UPDATE inspection"):
        assert token not in s


@pytest.mark.parametrize("change,gate", [
    ("duplicate_owner","OWNER_IDENTITY"),
    ("duplicate_outcome","OWNER_IDENTITY"),
    ("missing_case","OWNER_IDENTITY"),
    ("promotion","CANDIDATE_STATE"),
    ("current_visit","CANDIDATE_STATE"),
    ("ordinal","ORDINAL"),
    ("invalid_date","DATE"),
    ("visit_overlap","VISIT_OVERLAP"),
])
def test_independent_row_constraints_even_if_untrusted_digests_are_resigned(
        monkeypatch, change, gate):
    manifest,receipt,verified = fixture(monkeypatch)
    rows=manifest["records"]
    if change=="duplicate_owner":
        rows[1]["case_id"]=rows[0]["case_id"]
    elif change=="duplicate_outcome":
        rows[1]["outcome_id"]=rows[0]["outcome_id"]
    elif change=="missing_case":
        rows[0]["case_id"]=None
    elif change=="promotion":
        rows[0]["decision"]="APPROVED"
    elif change=="current_visit":
        rows[0]["current_visits"]=[{"ordinal":1}]
    elif change=="ordinal":
        rows[0]["source_visits"][0]["ordinal"]=2
    elif change=="invalid_date":
        rows[0]["source_visits"][0]["started_on"]="2020-99-99"
    elif change=="visit_overlap":
        rows[2]["source_visits"][1]["started_on"]="2020-01-11"
    # This models an attacker replacing ALL self-reported local digests,
    # to show the per-record owner gates are independent of fingerprints.
    candidate=[r for r in rows if r["planner_status"] in review.STATUSES]
    manifest_sha=_hash(manifest)
    cohort_sha=_hash(candidate)
    receipt["private_manifest_canonical_sha256"]=manifest_sha
    receipt["candidate_cohort_sha256"]=cohort_sha
    monkeypatch.setattr(review,"PINNED_MANIFEST_SHA",manifest_sha)
    monkeypatch.setattr(review,"PINNED_COHORT_SHA",cohort_sha)
    with pytest.raises(DossierIntegrityError, match=gate):
        review.project_candidates(manifest,receipt,verified)


def test_candidate_review_is_never_a_migration_or_database_module():
    from inspect import getsource
    source=getsource(review)
    for forbidden in ("--apply","--approve","subprocess.run(",
                      "create_engine(", "Session(", "gcloud",
                      "INSERT INTO","UPDATE inspection","DELETE FROM"):
        assert forbidden not in source


def test_private_outputs_created_once_with_0600_and_preserve_inputs(
        monkeypatch, tmp_path):
    manifest, receipt, verification = fixture(monkeypatch)
    tmp_path.chmod(0o700)
    manifest_path = tmp_path/"manifest.json"
    receipt_path = tmp_path/"receipt.json"
    baseline_path = tmp_path/"baseline.json"
    output_path = tmp_path/"candidate-private.json"
    summary_path = tmp_path/"candidate-aggregate.json"
    for path,value in ((manifest_path,manifest),
                       (receipt_path,receipt),
                       (baseline_path,{"readonly":True})):
        path.write_text(json.dumps(value))
        path.chmod(0o600)
    original = (manifest_path.read_bytes(),receipt_path.read_bytes())
    monkeypatch.setattr(review,"verify_private_dossier",
                        lambda *args: verification)
    aggregate = review.create_candidate_review(
        manifest_path,receipt_path,baseline_path,output_path,summary_path)
    assert aggregate["candidate_count"] == 3
    assert aggregate["approved_count"] == 0
    assert aggregate["migration_authorized"] is False
    assert stat.S_IMODE(output_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(summary_path.stat().st_mode) == 0o600
    assert (manifest_path.read_bytes(),receipt_path.read_bytes()) == original
    assert _hash(json.loads(output_path.read_text())) == (
        aggregate["private_review_sha256"])
    with pytest.raises(DossierIntegrityError,match="PRIVATE_OUTPUT"):
        review.create_candidate_review(
            manifest_path,receipt_path,baseline_path,output_path,summary_path)
