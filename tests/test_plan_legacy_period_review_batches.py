"""V40 whole-cohort batch planner checks completeness and no duplicates."""
from copy import deepcopy
from hashlib import sha256
import json
import pytest
from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256
from tools.build_legacy_period_private_review_queue import review_queue
from tools.plan_legacy_period_review_batches import plan_all_batches
def _report():
    rows = [{
        "legacy_inspection_id": 800,
        "legacy_site_id": 2,
        "case_id": "case-800",
        "outcome_id": "outcome-800",
        "outcome_updated_at": "2026-01-01T00:00:00",
        "case_updated_at": "2026-01-01T00:00:00",
        "source_minutes_before": "2013-12-13",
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



def test_v40_complete_coverage_one_multivisit_case():
    report = _report()
    queue, _ = review_queue(report, expected_cases=1, expected_segments=2)
    before = deepcopy(queue)
    plan = plan_all_batches(report, queue, expected_cases=1, expected_segments=2)
    assert queue == before
    assert plan["planned_case_count"] == 1
    assert plan["planned_segment_count"] == 2
    assert plan["planned_batch_count"] == 1
    assert plan["group_counts"]["REVIEW_MULTIVISIT_SEQUENCE"] == 1
    assert plan["batch_windows"][0]["batch_template_sha256"]
    assert len(plan["batch_windows"][0]["batch_template_sha256"]) == 64
    assert plan["historical_writes_authorized"] == 0
    assert plan["human_reviews_completed"] == 0
    assert "case-800" not in json.dumps(plan)


def test_v40_two_batches_do_not_overlap():
    report = _report()
    first = report["comparison"]["source_visit_case_review_ledger"]["records"][0]
    second = deepcopy(first)
    second.update(legacy_inspection_id=801, case_id="case-801", outcome_id="outcome-801")
    report["comparison"]["source_visit_case_review_ledger"]["records"].append(second)
    rows = report["comparison"]["source_visit_case_review_ledger"]["records"]
    report["comparison"]["source_visit_case_review_ledger"].update(
        record_count=2, expected_segment_count=4,
        canonical_digest_sha256=sha256(json.dumps(
            rows, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode()).hexdigest())
    comp = report["comparison"]
    key="SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED"
    comp["source_visit_restore_preview"]["status_counts"][key] = 2
    comp["source_visit_restore_preview"]["expected_segment_counts_by_status"][key] = 4
    comp["source_visit_sequence_inventory"]["status_counts"]["2_VISITS:MISSING_ALL_SOURCE_VISITS"]=2
    comp["lifecycle_provenance_risk"]["independent_context_freshness"]["counts"]["LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED"]=2
    comp["lifecycle_provenance_risk"]["visit_context_strata"]["MULTIVISIT_REQUIRES_SEQUENCE_REVIEW"]=2
    comp["independent_source_minutes_lineage"]["minutes_source_target_counts"]["EXACT_SOURCE_MINUTES_MATCH"]=2
    comp["independent_source_minutes_lineage"]["target_inspected_vs_source_minutes"]["TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES"]=2
    comp["independent_minutes_chronology"]["status_counts"]["MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW"]=2
    queue, _ = review_queue(report, expected_cases=2, expected_segments=4)
    plan = plan_all_batches(report, queue, limit=1, expected_cases=2, expected_segments=4)
    assert plan["planned_batch_count"] == 2
    assert [b["offset"] for b in plan["batch_windows"]] == [0,1]
    assert sum(b["selected_count"] for b in plan["batch_windows"]) == 2


@pytest.mark.parametrize("limit", [0,61,-1,True,2.5])
def test_v40_plan_rejects_invalid_size(limit):
    report = _report()
    queue, _ = review_queue(report, expected_cases=1, expected_segments=2)
    with pytest.raises(ValueError, match="BATCH_PLAN_INVALID_LIMIT"):
        plan_all_batches(report, queue, limit=limit,
                         expected_cases=1, expected_segments=2)
