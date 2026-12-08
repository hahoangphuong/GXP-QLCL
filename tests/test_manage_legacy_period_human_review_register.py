"""V41 immutable human review register with explicit source/evidence gates."""
from copy import deepcopy
from hashlib import sha256
import json
import pytest

from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256
from tools.build_legacy_period_private_review_queue import review_queue
from tools.prepare_legacy_period_review_batch import build_batch
from tools.manage_legacy_period_human_review_register import (
    new_register, validate_register, append_successor, canonical_bytes,
)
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


def test_v41_empty_registry_not_approved_and_append_does_not_mutate_original():
    src, queue, batch = _context()
    base = new_register(batch)
    before = deepcopy(base)
    receipt = validate_register(src, queue, batch, base,
                                expected_cases=1, expected_segments=2)
    assert receipt["reviewed_case_count"] == 0
    assert receipt["migration_authorized"] is False
    succ, result = append_successor(src, queue, batch, base,
                                    _additions(batch, [_entry(batch)]),
                                    expected_cases=1, expected_segments=2)
    assert base == before
    assert succ["entries"][0]["conclusion"] == "INSUFFICIENT_EVIDENCE"
    assert result["reviewed_case_count"] == 1
    assert result["newly_recorded_count"] == 1
    assert result["predecessor_unmodified"] is True
    assert result["historical_writes_authorized"] == 0
    assert "case-800" not in json.dumps(result)


@pytest.mark.parametrize("field,value", [
    ("case_id", "other-case"),
    ("outcome_id", "other-outcome"),
    ("outcome_updated_at", "2030-01-01T00:00:00"),
    ("frozen_queue_row_sha256", "0" * 64),
    ("migration_decision", "MIGRATE"),
    ("historical_write_authorized", True),
    ("conclusion", "APPROVED_FOR_IMPORT"),
    ("reviewed_on", "2026-02-30"),
    ("reviewer_reference", " "),
    ("rationale", "short"),
])
def test_v41_rejects_unsafe_entry(field, value):
    src, queue, batch = _context()
    reg = new_register(batch)
    entry = _entry(batch)
    entry[field] = value
    with pytest.raises(ValueError, match="BLOCKED="):
        append_successor(src, queue, batch, reg, _additions(batch, [entry]),
                         expected_cases=1, expected_segments=2)


def test_v41_duplicate_entry_rejected_across_successors():
    src, queue, batch = _context()
    reg = new_register(batch)
    reg1, _ = append_successor(src, queue, batch, reg,
                               _additions(batch, [_entry(batch)]),
                               expected_cases=1, expected_segments=2)
    with pytest.raises(ValueError, match="REGISTER_ENTRY_SCOPE_OR_DUPLICATE"):
        append_successor(src, queue, batch, reg1,
                         _additions(batch, [_entry(batch)]),
                         expected_cases=1, expected_segments=2)


def test_v41_supported_conclusion_requires_independent_primary_evidence():
    src, queue, batch = _context()
    reg = new_register(batch)
    entry = _entry(batch)
    entry["conclusion"] = "SOURCE_VISITS_SUPPORTED"
    with pytest.raises(ValueError, match="REGISTER_INDEPENDENT_PRIMARY_EVIDENCE"):
        append_successor(src, queue, batch, reg, _additions(batch, [entry]),
                         expected_cases=1, expected_segments=2)
    entry["evidence"].append({
        "type": "VISIT_RECORD", "reference": "VISIT-001",
        "location": "Luu tru ho so 002", "observed_on": "2015-09-03"})
    successor, receipt = append_successor(
        src, queue, batch, reg, _additions(batch, [entry]),
        expected_cases=1, expected_segments=2)
    assert successor["entries"][0]["conclusion"] == "SOURCE_VISITS_SUPPORTED"
    assert receipt["migration_authorized"] is False
    assert receipt["source_requalification_required_before_any_repair"] is True


@pytest.mark.parametrize("field,value", [
    ("source_batch_sha256", "0" * 64),
    ("migration_authorized", True),
    ("historical_writes_authorized", True),
    ("historical_writes_authorized", 1),
])
def test_v41_register_guards_reject_tampering(field, value):
    src, queue, batch = _context()
    reg = new_register(batch)
    reg[field] = value
    with pytest.raises(ValueError, match="REGISTER_SCHEMA_OR_SOURCE_DRIFT"):
        validate_register(src, queue, batch, reg,
                          expected_cases=1, expected_segments=2)
