"""V42 checks immutable human conclusions across register generations."""
from copy import deepcopy
from hashlib import sha256
import json
import pytest
from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256
from tools.build_legacy_period_private_review_queue import review_queue, canonical_bytes
from tools.prepare_legacy_period_review_batch import build_batch
from tools.manage_legacy_period_human_review_register import (
    new_register, append_successor,
)
from tools.verify_legacy_period_human_review_successor import verify_successor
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



def _context():
    source = _report()
    queue, _ = review_queue(source, expected_cases=1, expected_segments=2)
    batch, _ = build_batch(source, queue, group="REVIEW_MULTIVISIT_SEQUENCE",
                           limit=60, expected_cases=1, expected_segments=2)
    return source, queue, batch


def _entry(batch):
    c = batch["candidates"][0]
    return {
        "legacy_inspection_id": c["legacy_inspection_id"],
        "case_id": c["case_id"], "outcome_id": c["outcome_id"],
        "case_updated_at": c["case_updated_at"],
        "outcome_updated_at": c["outcome_updated_at"],
        "frozen_queue_row_sha256": c["frozen_queue_row_sha256"],
        "reviewer_reference": "Reviewer QLCL 001",
        "reviewed_on": "2026-12-08",
        "conclusion": "INSUFFICIENT_EVIDENCE",
        "rationale": "Chưa có tài liệu nguồn độc lập xác minh ngày kiểm tra tại cơ sở.",
        "evidence": [{"type": "INSPECTION_DECISION",
                      "reference": "QD-001", "location": "Luu tru ho so 001",
                      "observed_on": "2015-09-03"}],
        "migration_decision": "DO_NOT_MIGRATE",
        "historical_write_authorized": False,
    }


def _additions(batch, entries):
    return {"schema": "gxp-private-historical-period-review-additions/v1",
            "source_batch_sha256": sha256(canonical_bytes(batch)).hexdigest(),
            "entries": entries}


def test_v42_verifies_append_and_never_grants_authorization():
    src, queue, batch = _context()
    previous = new_register(batch)
    successor, _ = append_successor(
        src, queue, batch, previous, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    receipt = verify_successor(src, queue, batch, previous, successor,
                               expected_cases=1, expected_segments=2)
    assert receipt["previous_reviewed_case_count"] == 0
    assert receipt["newly_recorded_count"] == 1
    assert receipt["successor_reviewed_case_count"] == 1
    assert receipt["historical_writes_authorized"] == 0
    assert receipt["migration_authorized"] is False
    assert "case-800" not in json.dumps(receipt)


def test_v42_rejects_missing_new_conclusions():
    src, queue, batch = _context()
    reg = new_register(batch)
    with pytest.raises(ValueError, match="SUCCESSOR_NO_NEW_REVIEW"):
        verify_successor(src, queue, batch, reg, deepcopy(reg),
                         expected_cases=1, expected_segments=2)


def test_v42_rejects_mutation_of_existing_conclusion():
    src, queue, batch = _context()
    empty = new_register(batch)
    reviewed, _ = append_successor(
        src, queue, batch, empty, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    tampered = deepcopy(reviewed)
    tampered["entries"][0]["rationale"] = (
        "Da sua noi dung giai trinh ma khong luu vet qua trinh review."
    )
    with pytest.raises(ValueError, match="SUCCESSOR_PRIOR_REVIEW_CHANGED"):
        verify_successor(src, queue, batch, reviewed, tampered,
                         expected_cases=1, expected_segments=2)


def test_v42_rejects_dropped_earlier_conclusion():
    src, queue, batch = _context()
    empty = new_register(batch)
    reviewed, _ = append_successor(
        src, queue, batch, empty, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    with pytest.raises(ValueError, match="SUCCESSOR_PRIOR_REVIEW_CHANGED"):
        verify_successor(src, queue, batch, reviewed, empty,
                         expected_cases=1, expected_segments=2)
