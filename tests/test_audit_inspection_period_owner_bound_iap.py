"""Contract tests for read-only IAP owner reconciliation."""
from types import SimpleNamespace

import pytest

from tools import audit_inspection_period_owner_bound_iap as audit


def _source(legacy_id, dates):
    return {"__source_ktra": {"ID": str(legacy_id), "Ngày K.tra": dates}}


def _owner(legacy_id=41, state=None, start="2011-10-20", end=None):
    return {
        "cases": [{"id": "case-41", "legacy_inspection_id": legacy_id}],
        "mappings": [{
            "entity_type": "CASE", "legacy_id": str(legacy_id),
            "target_table": "case", "target_entity_id": "case-41",
        }],
        "outcomes": [{
            "id": "outcome-41", "case_id": "case-41",
            "inspected_on": start, "inspected_to_on": end,
            "inspection_period_state": state,
        }],
        "segments": [],
    }


def test_owner_bound_known_period_from_legacy_map_and_scalar():
    payload = _owner()
    payload["cases"][0]["legacy_inspection_id"] = None
    report = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    assert report["statuses"] == {"CANDIDATE_SINGLE_SOURCE_VERIFIED": 1}
    assert report["candidate_single_id_sample"] == [41]
    assert report["candidate_single_count"] == 1
    assert report["single_candidate_scalar_evidence"] == {"START_ONLY": 1}
    assert report["candidate_source_segment_count"] == 1
    assert report["candidate_multi_id_sample"] == []
    assert report["write_authorized"] is False
    assert report["database_mutated"] is False


def test_identity_conflict_fail_closed_when_legacy_map_points_elsewhere():
    payload = _owner()
    payload["cases"].append({"id": "case-other", "legacy_inspection_id": None})
    payload["mappings"][0]["target_entity_id"] = "case-other"
    report = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    assert report["statuses"] == {"BLOCKED_CASE_IDENTITY": 1}
    assert report["candidate_single_id_sample"] == []


def test_scalar_end_as_start_is_blocked_and_not_approved():
    payload = _owner(start="2011-10-21")
    result = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    assert result["statuses"] == {"CONFLICT_SCALAR_DATE": 1}
    assert result["candidate_single_id_sample"] == []
    assert result["candidate_single_count"] == 0
    assert result["write_authorized"] is False


def test_missing_source_known_blocks_and_unknown_source_blocks():
    result = audit.candidate_summary(
        [_source(41, "20-21/10/2011"), _source(42, "")],
        _owner(legacy_id=41),
    )
    assert result["statuses"] == {
        "CANDIDATE_SINGLE_SOURCE_VERIFIED": 1,
        "BLOCKED_SOURCE_UNRESOLVED": 1,
    }


@pytest.mark.parametrize("malformed", [
    {"cases": [], "mappings": [], "outcomes": []},
    {"cases": {}, "mappings": [], "outcomes": [], "segments": []},
])
def test_projection_shape_fail_closed(malformed):
    with pytest.raises(ValueError):
        audit.owner_projection(malformed)


def test_orphan_mapping_and_orphan_outcome_fail_closed():
    payload = _owner()
    payload["mappings"][0]["target_entity_id"] = "missing-case"
    with pytest.raises(ValueError, match="orphan"):
        audit.owner_projection(payload)

    payload = _owner()
    payload["outcomes"][0]["case_id"] = "missing-case"
    with pytest.raises(ValueError, match="orphan"):
        audit.owner_projection(payload)


def test_read_only_iap_command_contract_and_fail_closed(monkeypatch):
    calls = []
    payload = _owner()

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=0, stderr="",
            stdout="READ_ONLY_CONFIRMED\n" + __import__("json").dumps(payload) + "\n")

    monkeypatch.setattr(audit.subprocess, "run", fake_run)
    assert audit.fetch_owner_tables_via_iap() == payload
    assert len(calls) == 1
    assert "--tunnel-through-iap" in calls[0][0]
    assert "BEGIN TRANSACTION READ ONLY" in calls[0][1]["input"]

    def bad_run(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stderr="", stdout="BLOCKED\n{}\n")

    monkeypatch.setattr(audit.subprocess, "run", bad_run)
    with pytest.raises(RuntimeError, match="READ ONLY"):
        audit.fetch_owner_tables_via_iap()


def test_owner_bound_multiple_visits_with_null_scalars_remain_separate():
    payload = _owner(start=None, end=None)
    result = audit.candidate_summary(
        [_source(41, "20/10/2011; 23-24/10/2011")], payload)
    assert result["statuses"] == {"CANDIDATE_MULTI_SOURCE_VERIFIED": 1}
    assert result["candidate_multi_count"] == 1
    assert result["candidate_source_segment_count"] == 2
    assert result["single_candidate_scalar_evidence"] == {}
    assert result["candidate_multi_id_sample"] == [41]
    assert result["candidate_single_count"] == 0
    assert result["write_authorized"] is False


def test_owner_bound_conflicting_state_and_outcome_cardinality_are_blocked():
    payload = _owner(state="PENDING_INPUT")
    result = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    assert result["statuses"] == {"BLOCKED_SOURCE_OWNED_STATE": 1}
    assert result["candidate_single_count"] == 0

    payload = _owner()
    payload["outcomes"].append({
        **payload["outcomes"][0], "id": "second-outcome-41",
    })
    result = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    assert result["statuses"] == {"BLOCKED_OUTCOME_CARDINALITY": 1}
    assert result["candidate_single_count"] == 0


def test_single_owner_candidate_scalar_evidence_three_shapes():
    from datetime import date
    cases = []
    outcomes = []
    sources = []
    for ident, start, end in (
        (41, "2011-10-20", "2011-10-21"),
        (42, "2011-10-20", None),
        (43, None, None),
    ):
        case = "case-" + str(ident)
        cases.append({"id": case, "legacy_inspection_id": ident})
        outcomes.append({
            "id": "outcome-" + str(ident), "case_id": case,
            "inspected_on": start, "inspected_to_on": end,
            "inspection_period_state": None,
        })
        sources.append(_source(ident, "20-21/10/2011"))
    payload = {
        "cases": cases, "mappings": [],
        "outcomes": outcomes, "segments": [],
    }
    report = audit.candidate_summary(sources, payload)
    assert report["candidate_single_count"] == 3
    assert report["candidate_source_segment_count"] == 3
    assert report["single_candidate_scalar_evidence"] == {
        "BOTH_NULL": 1, "EXACT": 1, "START_ONLY": 1,
    }
    assert report["write_authorized"] is False


def test_candidate_fingerprint_is_stable_across_projection_order():
    payload = _owner()
    base = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    second = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    assert base["candidate_evidence_sha256"] == second["candidate_evidence_sha256"]
    assert len(base["candidate_evidence_sha256"]) == 64
    assert base["candidate_evidence_schema"] == "gxp-period-candidate-evidence/v1"
    assert base["write_authorized"] is False


def test_candidate_fingerprint_detects_same_count_scalar_changes():
    original = _owner(start=None, end=None)
    changed = _owner(start="2011-10-20", end=None)
    before = audit.candidate_summary([_source(41, "20-21/10/2011")], original)
    after = audit.candidate_summary([_source(41, "20-21/10/2011")], changed)
    assert before["candidate_single_count"] == after["candidate_single_count"] == 1
    assert before["statuses"] == after["statuses"]
    assert before["candidate_evidence_sha256"] != after["candidate_evidence_sha256"]


def test_candidate_fingerprint_detects_source_visit_change_without_count_change():
    payload = _owner(start=None, end=None)
    before = audit.candidate_summary([_source(41, "20-21/10/2011")], payload)
    after = audit.candidate_summary([_source(41, "20-22/10/2011")], payload)
    assert before["candidate_single_count"] == after["candidate_single_count"] == 1
    assert before["candidate_evidence_sha256"] != after["candidate_evidence_sha256"]


def test_candidate_fingerprint_detects_owner_id_change():
    source = [_source(41, "20-21/10/2011")]
    before = audit.candidate_summary(source, _owner())
    changed = _owner()
    changed["outcomes"][0]["id"] = "replacement-outcome-41"
    after = audit.candidate_summary(source, changed)
    assert before["candidate_single_count"] == after["candidate_single_count"] == 1
    assert before["candidate_evidence_sha256"] != after["candidate_evidence_sha256"]


def test_complete_evidence_detects_blocked_scalar_change_without_candidate_drift():
    base = _owner(start="2011-10-21")
    changed = _owner(start="2011-11-10")
    source = [_source(41, "20-21/10/2011")]
    first = audit.candidate_summary(source, base)
    second = audit.candidate_summary(source, changed)
    assert first["statuses"] == second["statuses"] == {"CONFLICT_SCALAR_DATE": 1}
    assert first["candidate_evidence_sha256"] == second["candidate_evidence_sha256"]
    assert first["owner_evidence_sha256"] != second["owner_evidence_sha256"]
    assert first["all_plan_evidence_sha256"] != second["all_plan_evidence_sha256"]
    assert first["write_authorized"] is False


def test_complete_evidence_detects_map_retarget_without_candidate_count_drift():
    base = _owner()
    after = _owner()
    after["mappings"][0]["legacy_id"] = "different-legacy-key"
    first = audit.candidate_summary([_source(41, "20-21/10/2011")], base)
    second = audit.candidate_summary([_source(41, "20-21/10/2011")], after)
    assert first["candidate_single_count"] == second["candidate_single_count"] == 1
    assert first["candidate_evidence_sha256"] == second["candidate_evidence_sha256"]
    assert first["owner_evidence_sha256"] != second["owner_evidence_sha256"]


def test_complete_evidence_is_order_invariant_for_owner_tables():
    source = [_source(41, "20-21/10/2011"), _source(42, "20-21/10/2011")]
    cases = [_owner()["cases"][0], {"id": "case-42", "legacy_inspection_id": 42}]
    outcomes = [_owner()["outcomes"][0], {
        "id": "outcome-42", "case_id": "case-42",
        "inspected_on": "2011-10-20", "inspected_to_on": None,
        "inspection_period_state": None}]
    payload = {"cases": cases, "outcomes": outcomes, "mappings": [], "segments": []}
    reversed_payload = {**payload,
        "cases": list(reversed(cases)), "outcomes": list(reversed(outcomes))}
    first = audit.candidate_summary(source, payload)
    second = audit.candidate_summary(list(reversed(source)), reversed_payload)
    for name in ("candidate_evidence_sha256", "owner_evidence_sha256",
                 "all_plan_evidence_sha256"):
        assert first[name] == second[name]
    assert first["complete_evidence_schema"] == "gxp-period-complete-evidence/v1"


def test_expected_candidate_digest_fail_closed_for_drift_and_malformed_value():
    report = audit.candidate_summary([_source(41, "20-21/10/2011")], _owner())
    digest = report["candidate_evidence_sha256"]
    assert audit.verify_expected_candidate_digest(report, digest) is True
    assert audit.verify_expected_candidate_digest(report, digest.upper()) is True
    with pytest.raises(RuntimeError, match="CANDIDATE_EVIDENCE_DRIFT"):
        audit.verify_expected_candidate_digest(report, "0" * 64)
    for invalid in ("not-a-digest", "x" * 64, ""):
        with pytest.raises(ValueError, match="digest"):
            audit.verify_expected_candidate_digest(report, invalid)


def test_all_read_only_drift_gates_are_exact_and_independent():
    report = audit.candidate_summary([_source(41, "20-21/10/2011")], _owner())
    for field in ("candidate_evidence_sha256", "owner_evidence_sha256",
                  "all_plan_evidence_sha256"):
        assert audit.verify_expected_evidence_digest(
            report, report[field], field) is True
    with pytest.raises(RuntimeError, match="OWNER_EVIDENCE_DRIFT"):
        audit.verify_expected_evidence_digest(report, "0" * 64,
                                              "owner_evidence_sha256")
    with pytest.raises(RuntimeError, match="ALL_PLAN_EVIDENCE_DRIFT"):
        audit.verify_expected_evidence_digest(report, "0" * 64,
                                              "all_plan_evidence_sha256")
    with pytest.raises(ValueError, match="unsupported"):
        audit.verify_expected_evidence_digest(report, "0" * 64,
                                              "write_authorized")
    assert report["write_authorized"] is False


def test_pinned_rehearsal_baseline_matches_full_owner_plan_and_checks_counts():
    import json
    from pathlib import Path

    data = json.loads(
        Path("docs/inspection-period-rehearsal-baseline-20261206.json")
        .read_text(encoding="utf-8")
    )
    assert data["schema_version"] == "gxp-period-rehearsal-readonly-baseline/v1"
    assert data["write_authorized"] is False
    assert data["counts"]["source_rows"] == 1533
    assert data["counts"]["candidate_source_segment_count"] == 532
    assert data["statuses"]["CONFLICT_SCALAR_DATE"] == 892


def test_complete_baseline_verifier_fails_closed_per_digest_and_count():
    from copy import deepcopy
    from tools.backfill_inspection_outcome_periods import CANONICAL_SNAPSHOT_SHA256

    report = audit.candidate_summary([_source(41, "20-21/10/2011")], _owner())
    report["snapshot_sha256"] = CANONICAL_SNAPSHOT_SHA256
    fields = (
        "source_rows", "canonical_case_rows", "legacy_id_map_case_rows",
        "inspection_outcome_rows", "inspection_segment_rows",
        "candidate_single_count", "candidate_multi_count",
        "candidate_source_segment_count",
    )
    baseline = {
        "schema_version": "gxp-period-rehearsal-readonly-baseline/v1",
        "database_name": "gxp_legacy_rehearsal",
        "write_authorized": False,
        "source_snapshot_sha256": CANONICAL_SNAPSHOT_SHA256,
        "candidate_evidence_sha256": report["candidate_evidence_sha256"],
        "owner_evidence_sha256": report["owner_evidence_sha256"],
        "all_plan_evidence_sha256": report["all_plan_evidence_sha256"],
        "counts": {name: report[name] for name in fields},
        "statuses": report["statuses"],
        "single_candidate_scalar_evidence": report["single_candidate_scalar_evidence"],
    }
    assert audit.verify_rehearsal_baseline(report, baseline) is True
    for field in (
        "candidate_evidence_sha256", "owner_evidence_sha256",
        "all_plan_evidence_sha256",
    ):
        altered = deepcopy(baseline)
        altered[field] = "0" * 64
        with pytest.raises(RuntimeError, match="EVIDENCE_DRIFT"):
            audit.verify_rehearsal_baseline(report, altered)
    altered = deepcopy(baseline)
    altered["counts"]["candidate_source_segment_count"] += 1
    with pytest.raises(RuntimeError, match="BASELINE_COUNT_DRIFT"):
        audit.verify_rehearsal_baseline(report, altered)
    altered = deepcopy(baseline)
    del altered["counts"]["source_rows"]
    with pytest.raises(ValueError, match="count contract"):
        audit.verify_rehearsal_baseline(report, altered)
    altered = deepcopy(baseline)
    altered["statuses"]["CONFLICT_SCALAR_DATE"] = 999
    with pytest.raises(RuntimeError, match="BASELINE_STATUS_DRIFT"):
        audit.verify_rehearsal_baseline(report, altered)
    altered = deepcopy(baseline)
    altered["write_authorized"] = True
    with pytest.raises(ValueError, match="cannot authorize"):
        audit.verify_rehearsal_baseline(report, altered)


def test_complete_baseline_verifier_blocks_source_snapshot_drift():
    report = audit.candidate_summary([_source(41, "20-21/10/2011")], _owner())
    report["snapshot_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="SOURCE_SNAPSHOT_DRIFT"):
        audit.verify_rehearsal_baseline(report, {
            "schema_version": "gxp-period-rehearsal-readonly-baseline/v1",
            "database_name": "gxp_legacy_rehearsal", "write_authorized": False,
            "source_snapshot_sha256": (
                __import__("tools.backfill_inspection_outcome_periods",
                           fromlist=["CANONICAL_SNAPSHOT_SHA256"])
                .CANONICAL_SNAPSHOT_SHA256),
        })
