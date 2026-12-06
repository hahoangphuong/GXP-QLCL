"""Batch XXX: worklist and non-overwriting merge for human-reviewed inspection dates."""
from __future__ import annotations

import copy
import json
import stat

import pytest

from tools import manage_inspection_period_review_batch as batch
from tools import verify_inspection_period_human_adjudications as audit
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixtures():
    cases = [
        {
            "legacy_inspection_id": i,
            "case_id": f"case-{i}", "outcome_id": f"outcome-{i}",
            "source_visit": {"ordinal": 1, "started_on": "2012-04-10",
                             "ended_on": "2012-04-11"},
            "observed_scalar_start": "2012-04-11",
            "observed_scalar_end": None,
            "bbkt_reference_parsed": "2012-04-11",
            "review_group": "OTHER_START" if i < 5 else "END_AS_START",
            "required_business_evidence": ["original minute", "reviewer signoff"],
            "migration_decision": "DO_NOT_MIGRATE",
            "auto_resolved": False,
            "review_state": "UNREVIEWED",
            "reviewer_decision": None,
            "reviewer_evidence_reference": None,
        } for i in range(1, 9)
    ]
    p = {"schema_version":
         "gxp-inspection-period-private-scalar-decision-packets/v1",
         "cases": cases, "conflict_count": len(cases),
         "migration_authorized": False}
    s = {"schema_version": "gxp-inspection-period-scalar-review-summary/v1",
         "private_packets_sha256": _hash(p),
         "conflict_count": len(cases),
         "migration_authorized": False, "database_mutated": False,
         "business_dates_adjudicated": False,
         "historical_import_execution_confirmed": False}
    r = {"schema_version":
         "gxp-inspection-period-private-human-adjudications/v1",
         "source_private_packets_sha256": _hash(p),
         "entries": []}
    return p, s, r


def one_entry(case):
    return {
        "legacy_inspection_id": case["legacy_inspection_id"],
        "case_id": case["case_id"],
        "outcome_id": case["outcome_id"],
        "decision": "SOURCE_PERIOD_SUPPORTED",
        "confirmed_started_on": case["source_visit"]["started_on"],
        "confirmed_ended_on": case["source_visit"]["ended_on"],
        "reviewer_reference": "QA-EXAMPLE-REVIEWER",
        "reviewed_on": "2026-12-06",
        "rationale": "Primary source evidence supports this bounded visit.",
        "evidence": [
            {"type": "INSPECTION_MINUTES",
             "reference": "MIN-01", "location": "page 1", "observed_on": None},
            {"type": "INSPECTION_DECISION",
             "reference": "DEC-01", "location": "page 2", "observed_on": None},
        ],
    }


def pinned(monkeypatch, p):
    monkeypatch.setattr(batch, "PINNED_PRIVATE_PACKETS_SHA256", _hash(p))
    monkeypatch.setattr(batch, "PINNED_CONFLICT_COUNT", len(p["cases"]))


def test_prepare_is_pure_bounded_and_does_not_invent_conclusions(monkeypatch):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    before = copy.deepcopy((p, s, r))
    work = batch.build_batch(p, r, "OTHER_START", 3)
    assert (p, s, r) == before
    assert work["selected_count"] == 3
    assert work["remaining_in_group_after_selection"] == 1
    assert [x["legacy_inspection_id"] for x in work["review_candidates"]] == [1, 2, 3]
    assert work["completed_entries"] == []
    assert work["migration_authorized"] is False
    assert work["auto_resolved"] is False
    assert "reviewer_reference" not in json.dumps(work)
    assert _hash(work) == _hash(batch.build_batch(p, r, "OTHER_START", 3))


def test_completed_batch_never_modifies_original_register(monkeypatch):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    initial = copy.deepcopy(r)
    work = batch.build_batch(p, r, "OTHER_START", 3)
    work["completed_entries"].append(one_entry(p["cases"][0]))
    result = batch.validate_batch_for_commit(work, p, r)
    assert r == initial
    audit_result = audit.validate_decisions(p, s, result)
    assert audit_result["submitted_review_count"] == 1
    assert audit_result["unreviewed_count"] == 7
    assert audit_result["migration_authorized"] is False
    assert audit_result["database_mutated"] is False
    # Next prepare excludes the recorded case, but never guesses any approvals.
    newer = batch.build_batch(p, result, "OTHER_START", 3)
    assert [x["legacy_inspection_id"] for x in newer["review_candidates"]] == [2, 3, 4]


@pytest.mark.parametrize("tamper,code", [
    ("extra_field", "BATCH_FIELDS"),
    ("flag", "BATCH_FLAGS"),
    ("selection", "BATCH_TAMPER_OR_STALE_REGISTER"),
    ("count", "BATCH_TAMPER_OR_STALE_REGISTER"),
    ("limit", "BATCH_LIMIT"),
    ("no_completed", "BATCH_COMPLETED_COUNT"),
    ("too_many_completed", "BATCH_COMPLETED_COUNT"),
    ("other_case", "BATCH_ENTRY_SCOPE"),
    ("duplicate", "BATCH_ENTRY_SCOPE"),
    ("wrong_register", "BATCH_TAMPER_OR_STALE_REGISTER"),
])
def test_commit_fails_closed_on_injected_or_stale_batch(monkeypatch, tamper, code):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    work = batch.build_batch(p, r, "OTHER_START", 3)
    work["completed_entries"] = [one_entry(p["cases"][0])]
    if tamper == "extra_field":
        work["secret_db_url"] = "forbidden"
    elif tamper == "flag":
        work["migration_authorized"] = True
    elif tamper == "selection":
        work["review_candidates"][0]["case_id"] = "spoofed"
    elif tamper == "count":
        work["selected_count"] = 4
    elif tamper == "limit":
        work["limit"] = 61
    elif tamper == "no_completed":
        work["completed_entries"] = []
    elif tamper == "too_many_completed":
        work["completed_entries"] *= 4
    elif tamper == "other_case":
        work["completed_entries"][0]["legacy_inspection_id"] = 8
    elif tamper == "duplicate":
        work["completed_entries"].append(copy.deepcopy(work["completed_entries"][0]))
    elif tamper == "wrong_register":
        r["entries"].append(one_entry(p["cases"][2]))
    with pytest.raises(DossierIntegrityError, match=code):
        batch.validate_batch_for_commit(work, p, r)


@pytest.mark.parametrize("mode", ["END_AS_START", "OTHER_START"])
def test_selection_respects_group_and_max_60(monkeypatch, mode):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    work = batch.build_batch(p, r, mode, 60)
    assert work["selected_count"] == 4
    assert all(x["review_group"] == mode for x in work["review_candidates"])


def test_wrong_scope_and_bounds_are_rejected(monkeypatch):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    for bad in [0, -1, 61, 3.5, "60", True]:
        with pytest.raises(DossierIntegrityError, match="BATCH_LIMIT"):
            batch.build_batch(p, r, "OTHER_START", bad)
    with pytest.raises(DossierIntegrityError, match="BATCH_GROUP"):
        batch.build_batch(p, r, "CANDIDATE", 3)


def test_replayed_prepared_batch_cannot_use_old_register(monkeypatch):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    work = batch.build_batch(p, r, "OTHER_START", 2)
    work["completed_entries"] = [one_entry(p["cases"][0])]
    successor = batch.validate_batch_for_commit(work, p, r)
    # A stale batch must not append the same evidence twice to the successor.
    with pytest.raises(DossierIntegrityError, match="BATCH_TAMPER_OR_STALE_REGISTER"):
        batch.validate_batch_for_commit(work, p, successor)


def test_private_prepare_and_commit_require_new_nonoverwriting_files(monkeypatch, tmp_path):
    p, s, r = fixtures()
    pinned(monkeypatch, p)
    # Source owner is pinned independently in the existing CLI; mock that
    # IO gate here only to keep synthetic fixtures small.
    monkeypatch.setattr(batch, "run", lambda *args: audit.validate_decisions(p,s,r))
    tmp_path.chmod(0o700)
    a,b,c,d,e = (tmp_path / name for name in
                  ["packets.json", "summary.json", "register.json",
                   "batch.json", "register-v2.json"])
    for path, obj in [(a,p),(b,s),(c,r)]:
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    receipt = batch.prepare(a,b,c,"OTHER_START",3,d)
    assert receipt["selected_count"] == 3
    assert stat.S_IMODE(d.stat().st_mode) == 0o600
    assert json.loads(c.read_text()) == r
    with pytest.raises(DossierIntegrityError, match="BATCH_OUTPUT"):
        batch.prepare(a,b,c,"OTHER_START",3,d)
    work = json.loads(d.read_text())
    work["completed_entries"] = [one_entry(p["cases"][0])]
    d.write_text(json.dumps(work))
    d.chmod(0o600)
    after = batch.commit(a,b,c,d,e)
    assert after["newly_recorded_count"] == 1
    assert after["submitted_review_count"] == 1
    assert after["migration_authorized"] is False
    assert stat.S_IMODE(e.stat().st_mode) == 0o600
    assert json.loads(c.read_text()) == r
    with pytest.raises(DossierIntegrityError, match="REGISTER_OUTPUT"):
        batch.commit(a,b,c,d,e)


def test_cli_suppresses_raw_private_errors(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(batch, "prepare",
        lambda *args: (_ for _ in ()).throw(RuntimeError("PRIVATE_DATA_PAYLOAD")))
    monkeypatch.setattr(sys,"argv",[
        "batch","--operation","prepare","--private-packets","p",
        "--packet-summary","s","--human-decisions","r",
        "--review-batch","b",
    ])
    with pytest.raises(SystemExit) as failure:
        batch.main()
    assert failure.value.code == 2
    assert "PRIVATE_DATA_PAYLOAD" not in capsys.readouterr().err


def test_paged_review_batch_is_disjoint_and_legacy_batch_is_unchanged(monkeypatch):
    p,s,r = fixtures()
    pinned(monkeypatch,p)
    first = batch.build_batch(p,r,"OTHER_START",2)
    second = batch.build_batch(p,r,"OTHER_START",2,offset=2)
    assert first["schema_version"].endswith("/v1")
    assert "offset" not in first
    assert second["schema_version"].endswith("/v2")
    assert second["offset"] == 2
    assert [x["legacy_inspection_id"] for x in first["review_candidates"]] == [1,2]
    assert [x["legacy_inspection_id"] for x in second["review_candidates"]] == [3,4]
    assert second["remaining_in_group_after_selection"] == 0
    second["completed_entries"] = [one_entry(p["cases"][2])]
    updated = batch.validate_batch_for_commit(second,p,r)
    assert [x["legacy_inspection_id"] for x in updated["entries"]] == [3]
    assert batch.build_batch(p,r,"OTHER_START",2) == first


@pytest.mark.parametrize("offset",[-1, True, 1.5, "60", 893])
def test_offset_rejects_unsafe_type_and_bounds(monkeypatch,offset):
    p,s,r = fixtures()
    pinned(monkeypatch,p)
    with pytest.raises(DossierIntegrityError,match="BATCH_OFFSET"):
        batch.build_batch(p,r,"OTHER_START",2,offset)


def test_offset_tampering_cannot_skip_or_inject_selected_case(monkeypatch):
    p,s,r = fixtures()
    pinned(monkeypatch,p)
    prepared = batch.build_batch(p,r,"OTHER_START",2,offset=2)
    prepared["completed_entries"] = [one_entry(p["cases"][2])]
    for change in ("offset","schema","selection","count"):
        modified = copy.deepcopy(prepared)
        if change == "offset":
            modified["offset"] = 1
        elif change == "schema":
            modified["schema_version"] = "gxp-inspection-period-private-batch/v1"
        elif change == "selection":
            modified["review_candidates"][0]["legacy_inspection_id"] = 1
        else:
            modified["remaining_in_group_after_selection"] = 55
        with pytest.raises(DossierIntegrityError):
            batch.validate_batch_for_commit(modified,p,r)


def test_old_batch_survives_extended_paging_implementation(monkeypatch):
    p,s,r = fixtures()
    pinned(monkeypatch,p)
    historical = batch.build_batch(p,r,"OTHER_START",3)
    assert set(historical) == {
        "schema_version", "source_private_packets_sha256",
        "base_register_sha256", "review_group","limit",
        "selected_count","remaining_in_group_after_selection",
        "review_candidates","completed_entries",
        "migration_authorized","auto_resolved"}
    historical["completed_entries"] = [one_entry(p["cases"][0])]
    out = batch.validate_batch_for_commit(historical,p,r)
    assert len(out["entries"]) == 1


def test_offset_inside_global_bound_but_outside_selected_group_is_blocked(monkeypatch):
    p,s,r = fixtures()
    pinned(monkeypatch,p)
    with pytest.raises(DossierIntegrityError,match="BATCH_OFFSET_OUT_OF_RANGE"):
        batch.build_batch(p,r,"OTHER_START",2,offset=4)
    with pytest.raises(DossierIntegrityError,match="BATCH_OFFSET_OUT_OF_RANGE"):
        batch.build_batch(p,r,"END_AS_START",2,offset=4)
