"""Review-only triage has no database I/O or historical repair semantics."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

def _report():
    rows = [{
        "legacy_inspection_id": 800,
        "legacy_site_id": 2,
        "case_id": "case-800",
        "outcome_id": "outcome-800",
        "source_visits": [
            {"ordinal": 1, "started_on": "2015-09-03", "ended_on": "2015-09-03"},
            {"ordinal": 2, "started_on": "2013-12-13", "ended_on": "2013-12-13"},
        ],
        "persisted_visits": [],
        "scalar_before": {"inspected_on": "2013-12-13", "inspected_to_on": None,
                          "inspection_period_state": None},
        "source_minutes_target_relation": "EXACT_SOURCE_MINUTES_MATCH",
        "source_minutes_inspected_alias": "TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES",
        "minutes_chronology_review": "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW",
        "admission_review_status": "SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED",
        "source_status": "MISSING_ALL_SOURCE_VISITS",
        "lifecycle_freshness": "LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED",
        "lifecycle_signals": ["MINUTES_RECORDED"],
        "source_visit_stratum": "MULTIVISIT_REQUIRES_SEQUENCE_REVIEW",
        "historical_write_authorized": False,
    }]
    digest = sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False,
                                separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {
        "schema": EXPECTED_SCHEMA, "source_sha256": EXPECTED_SOURCE_SHA256,
        "database": "gxp_legacy_rehearsal", "revision": "20261125_0034",
        "database_writes": 0, "source_workbook_compared": False,
        "legacy_case_segment_rows_read": 0,
        "comparison": {
            "historical_corrections_authorized": 0,
            "read_only_preflight": {"historical_writes_authorized": 0},
            "reconciliation_policy": {"any_update_authorized": False},
            "source_visit_restore_preview": {
                "writes_authorized": 0, "source_approval": "NOT_APPROVED_FROZEN_V1",
                "transactional_writer_implemented": False,
                "rollback_writer_implemented": False,
                "status_counts": {"SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED": 1},
                "expected_segment_counts_by_status": {
                    "SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED": 2,
                },
            },
            "source_visit_sequence_inventory": {
                "historical_writes_authorized": 0,
                "status_counts": {"2_VISITS:MISSING_ALL_SOURCE_VISITS": 1},
            },
            "persisted_period_segment_evidence": {
                "verification_mode": "READ_ONLY_PERSISTED_SEGMENT_QUERY",
            },
            "lifecycle_provenance_risk": {
                "independent_context_freshness": {
                    "counts": {"LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED": 1},
                },
                "visit_context_strata": {"MULTIVISIT_REQUIRES_SEQUENCE_REVIEW": 1},
            },
            "independent_source_minutes_lineage": {
                "minutes_source_target_counts": {"EXACT_SOURCE_MINUTES_MATCH": 1},
                "target_inspected_vs_source_minutes": {
                    "TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES": 1,
                },
            },
            "independent_minutes_chronology": {
                "status_counts": {"MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW": 1},
            },
            "source_visit_case_review_ledger": {
                "records": rows, "record_count": 1, "expected_segment_count": 2,
                "source": "FROZEN_V1_NOT_CURRENT_WORKBOOK",
                "historical_writes_authorized": 0,
                "case_level_review_only": True,
                "requires_current_source_or_specific_historical_authorization": True,
                "canonical_digest_sha256": digest,
            },
        },
    }


from tools.triage_legacy_period_review_ledger import build_triage
from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256


def _update_packet(report):
    packet = report["comparison"]["source_visit_case_review_ledger"]
    records = packet["records"]
    packet["record_count"] = len(records)
    packet["expected_segment_count"] = sum(len(r["source_visits"]) for r in records)
    packet["canonical_digest_sha256"] = sha256(json.dumps(
        records, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    comp = report["comparison"]
    from collections import Counter
    groups = Counter(r["admission_review_status"] for r in records)
    comp["source_visit_restore_preview"]["status_counts"] = dict(groups)
    comp["source_visit_restore_preview"]["expected_segment_counts_by_status"] = dict(
        Counter({key: sum(len(r["source_visits"]) for r in records
                          if r["admission_review_status"] == key)
                 for key in groups}))
    comp["source_visit_sequence_inventory"]["status_counts"] = dict(
        Counter(f'{len(r["source_visits"])}_VISITS:{r["source_status"]}' for r in records))
    comp["lifecycle_provenance_risk"]["independent_context_freshness"]["counts"] = dict(
        Counter(r["lifecycle_freshness"] for r in records))
    comp["lifecycle_provenance_risk"]["visit_context_strata"] = dict(
        Counter(r["source_visit_stratum"] for r in records))
    comp["independent_source_minutes_lineage"]["minutes_source_target_counts"] = dict(
        Counter(r["source_minutes_target_relation"] for r in records))
    comp["independent_source_minutes_lineage"]["target_inspected_vs_source_minutes"] = dict(
        Counter(r["source_minutes_inspected_alias"] for r in records
                if r["source_minutes_inspected_alias"] != "SOURCE_MINUTES_NOT_SINGLE_DATE"))
    comp["independent_minutes_chronology"]["status_counts"] = dict(
        Counter(r["minutes_chronology_review"] for r in records))


def test_triage_source_order_not_rewritten_and_no_sensitive_data_printed():
    report = _report()
    result = build_triage(report, expected_cases=1, expected_segments=2)
    assert result["groups"]["REVIEW_MULTIVISIT_SEQUENCE"]["case_count"] == 1
    assert result["historical_writes_authorized"] == 0
    assert result["database_mutated"] is False
    assert "case-800" not in json.dumps(result)
    assert "2013-12-13" not in json.dumps(result)


def test_triage_all_three_groups_have_exclusive_counts():
    report = _report()
    source = report["comparison"]["source_visit_case_review_ledger"]["records"][0]
    exact = deepcopy(source)
    exact.update(legacy_inspection_id=801, case_id="case-801", outcome_id="outcome-801",
                 source_visits=[source["source_visits"][0]],
                 source_visit_stratum="SCALAR_PERIOD_EXACT_SEGMENT_MISSING")
    diff = deepcopy(exact)
    diff.update(legacy_inspection_id=802, case_id="case-802", outcome_id="outcome-802",
                source_visit_stratum="STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING")
    report["comparison"]["source_visit_case_review_ledger"]["records"] += [exact, diff]
    _update_packet(report)
    result = build_triage(report, expected_cases=3, expected_segments=4)
    assert [result["groups"][key]["case_count"] for key in (
        "REVIEW_MULTIVISIT_SEQUENCE",
        "REVIEW_SCALAR_AND_SEGMENTS",
        "REVIEW_SEGMENTS_ONLY",
    )] == [1, 1, 1]
    assert sum(group["source_segment_count"] for group in result["groups"].values()) == 4


@pytest.mark.parametrize("field,value", [
    ("source_visit_stratum", "UNKNOWN"),
    ("historical_write_authorized", True),
    ("lifecycle_freshness", "CHANGED"),
    ("admission_review_status", "APPROVED"),
])
def test_triage_rejects_unknown_or_unsafe_review_states(field, value):
    report = _report()
    report["comparison"]["source_visit_case_review_ledger"]["records"][0][field] = value
    _update_packet(report)
    with pytest.raises(ValueError, match="BLOCKED="):
        build_triage(report, expected_cases=1, expected_segments=2)
