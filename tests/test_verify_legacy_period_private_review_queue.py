"""V37 detects private review queue modifications and refuses approval flags."""
from copy import deepcopy
from hashlib import sha256
import json
import pytest

from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256
from tools.build_legacy_period_private_review_queue import review_queue
from tools.verify_legacy_period_private_review_queue import verify_queue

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


from tools.triage_legacy_period_review_ledger import build_triage
from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256


def test_v37_integrity_keeps_source_order_and_never_proves_approval():
    source = _report()
    queue, _ = review_queue(source, expected_cases=1, expected_segments=2)
    verified = verify_queue(source, queue, expected_cases=1, expected_segments=2)
    assert verified["status"] == "V37_PRIVATE_REVIEW_QUEUE_VERIFIED_NO_WRITE"
    assert verified["case_count"] == 1
    assert verified["source_segment_count"] == 2
    assert verified["historical_writes_authorized"] == 0
    assert verified["review_approval_inferred"] is False
    assert "case-800" not in json.dumps(verified)


@pytest.mark.parametrize("field,value", [
    ("migration_decision", "APPROVED"),
    ("review_state", "VERIFIED"),
    ("reviewer_conclusion", "ACCEPT"),
    ("source_document_verified", True),
    ("historical_writer_attributed", True),
    ("historical_write_authorized", True),
])
def test_v37_rejects_any_unpinned_review_change(field, value):
    source = _report()
    queue, _ = review_queue(source, expected_cases=1, expected_segments=2)
    tampered = deepcopy(queue)
    tampered["records"][0][field] = value
    with pytest.raises(ValueError, match="PRIVATE_QUEUE_CONTENT_DRIFT"):
        verify_queue(source, tampered, expected_cases=1, expected_segments=2)


def test_v37_rejects_swapped_case_owner_or_changed_visit():
    source = _report()
    queue, _ = review_queue(source, expected_cases=1, expected_segments=2)
    for field, value in [("case_id", "case-other"),
                         ("outcome_updated_at", "2030-01-01T00:00:00")]:
        tampered = deepcopy(queue)
        tampered["records"][0][field] = value
        with pytest.raises(ValueError, match="PRIVATE_QUEUE_CONTENT_DRIFT"):
            verify_queue(source, tampered, expected_cases=1, expected_segments=2)
    tampered = deepcopy(queue)
    tampered["records"][0]["source_visits"][1]["ended_on"] = "2013-12-14"
    with pytest.raises(ValueError, match="PRIVATE_QUEUE_CONTENT_DRIFT"):
        verify_queue(source, tampered, expected_cases=1, expected_segments=2)
