"""V43 campaign coverage, immutable successor and duplicate protections."""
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
from tools.manage_legacy_period_review_campaign import (
    new_campaign, verify_campaign, next_campaign, verify_campaign_transition,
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


def _loader(objects):
    def load(name, digest):
        obj = objects[name]
        assert sha256(canonical_bytes(obj)).hexdigest() == digest
        return deepcopy(obj)
    return load


def _files(batch, reg):
    return {
        "packet.json": batch,
        "register-0.json": reg,
    }


def _advance(src, queue, state, files, register="register-0.json"):
    return next_campaign(
        src, queue, state, _loader(files), batch_filename="packet.json",
        batch_file_sha256=sha256(canonical_bytes(files["packet.json"])).hexdigest(),
        register_filename=register,
        register_file_sha256=sha256(canonical_bytes(files[register])).hexdigest(),
        expected_cases=1, expected_segments=2)


def test_v43_empty_and_attach_covers_exact_cases_without_approval():
    src, queue, batch = _context()
    files = _files(batch, new_register(batch))
    start = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    initial = verify_campaign(src, queue, start, _loader(files),
                              expected_cases=1, expected_segments=2)
    assert initial["registered_case_count"] == 0
    assert initial["remaining_unregistered_case_count"] == 1
    after, receipt = _advance(src, queue, start, files)
    assert start["batch_entries"] == []
    assert receipt["registered_batch_count"] == 1
    assert receipt["registered_case_count"] == 1
    assert receipt["reviewed_case_count"] == 0
    assert receipt["historical_writes_authorized"] == 0
    assert receipt["predecessor_unchanged"] is True
    assert "case-800" not in json.dumps(receipt)
    with pytest.raises(ValueError, match="CAMPAIGN_WINDOW_DUPLICATE_OR_UNKNOWN"):
        bad = deepcopy(after)
        bad["batch_entries"].append(deepcopy(bad["batch_entries"][0]))
        verify_campaign(src, queue, bad, _loader(files),
                        expected_cases=1, expected_segments=2)


def test_v43_register_advance_preserves_existing_and_counts_progress():
    src, queue, batch = _context()
    reg = new_register(batch)
    files = _files(batch, reg)
    start = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    after, _ = _advance(src, queue, start, files)
    reviewed, _ = append_successor(
        src, queue, batch, reg, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    files["register-1.json"] = reviewed
    latest, receipt = _advance(src, queue, after, files, "register-1.json")
    assert receipt["existing_window_advanced"] is True
    assert receipt["reviewed_case_count"] == 1
    assert latest["previous_campaign_sha256"] == sha256(canonical_bytes(after)).hexdigest()
    assert after["batch_entries"][0]["register_filename"] == "register-0.json"
    assert latest["migration_authorized"] is False
    assert receipt["database_mutated"] is False


def test_v43_rejects_duplicate_attachment_and_regression():
    src, queue, batch = _context()
    reg = new_register(batch)
    files = _files(batch, reg)
    initial = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(src, queue, initial, files)
    with pytest.raises(ValueError, match="SUCCESSOR_NO_NEW_REVIEW"):
        _advance(src, queue, attached, files)


@pytest.mark.parametrize("key,value", [
    ("source_queue_sha256", "0" * 64),
    ("migration_authorized", True),
    ("historical_writes_authorized", 1),
])
def test_v43_rejects_campaign_tampering(key, value):
    src, queue, batch = _context()
    obj = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    obj[key] = value
    with pytest.raises(ValueError, match="CAMPAIGN_SCHEMA_OR_SOURCE_DRIFT"):
        verify_campaign(src, queue, obj, _loader({}),
                        expected_cases=1, expected_segments=2)


def test_v43_rejects_bad_batch_source_hash():
    src, queue, batch = _context()
    files = _files(batch, new_register(batch))
    state = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    after, _ = _advance(src, queue, state, files)
    after["batch_entries"][0]["batch_file_sha256"] = "0" * 64
    with pytest.raises(AssertionError):
        verify_campaign(src, queue, after, _loader(files),
                        expected_cases=1, expected_segments=2)


def test_v44_transition_accepts_one_batch_and_one_register_successor():
    src, queue, batch = _context()
    reg = new_register(batch)
    files = _files(batch, reg)
    initial = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(src, queue, initial, files)
    first = verify_campaign_transition(src, queue, initial, attached,
                                       _loader(files), expected_cases=1,
                                       expected_segments=2)
    assert first["transition_kind"] == "BATCH_REGISTERED"
    assert first["historical_writes_authorized"] == 0
    reviewed, _ = append_successor(
        src, queue, batch, reg, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    files["register-1.json"] = reviewed
    updated, _ = _advance(src, queue, attached, files, "register-1.json")
    second = verify_campaign_transition(src, queue, attached, updated,
                                        _loader(files), expected_cases=1,
                                        expected_segments=2)
    assert second["transition_kind"] == "REGISTER_ADVANCED"
    assert second["reviewed_case_count"] == 1
    assert second["database_mutated"] is False


def test_v44_transition_rejects_forged_predecessor_and_no_change():
    src, queue, batch = _context()
    files = _files(batch, new_register(batch))
    initial = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(src, queue, initial, files)
    forged = deepcopy(attached)
    forged["previous_campaign_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="CAMPAIGN_PREDECESSOR_MISMATCH"):
        verify_campaign_transition(src, queue, initial, forged, _loader(files),
                                   expected_cases=1, expected_segments=2)
    unchanged = deepcopy(attached)
    unchanged["previous_campaign_sha256"] = sha256(canonical_bytes(attached)).hexdigest()
    with pytest.raises(ValueError, match="CAMPAIGN_TRANSITION_NOT_SINGLE_WINDOW"):
        verify_campaign_transition(src, queue, attached, unchanged,
                                   _loader(files), expected_cases=1,
                                   expected_segments=2)


def test_v44_transition_rejects_removed_window():
    src, queue, batch = _context()
    files = _files(batch, new_register(batch))
    initial = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(src, queue, initial, files)
    removed = deepcopy(initial)
    removed["previous_campaign_sha256"] = sha256(canonical_bytes(attached)).hexdigest()
    with pytest.raises(ValueError, match="CAMPAIGN_WINDOW_REMOVED"):
        verify_campaign_transition(src, queue, attached, removed,
                                   _loader(files), expected_cases=1,
                                   expected_segments=2)


def test_v44_transition_rejects_register_history_rewind():
    src, queue, batch = _context()
    reg = new_register(batch)
    files = _files(batch, reg)
    initial = new_campaign(src, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(src, queue, initial, files)
    reviewed, _ = append_successor(
        src, queue, batch, reg, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    files["register-1.json"] = reviewed
    updated, _ = _advance(src, queue, attached, files, "register-1.json")
    stale = deepcopy(updated)
    stale["previous_campaign_sha256"] = sha256(canonical_bytes(updated)).hexdigest()
    stale["batch_entries"][0]["register_filename"] = "register-0.json"
    stale["batch_entries"][0]["register_file_sha256"] = sha256(
        canonical_bytes(reg)).hexdigest()
    with pytest.raises(ValueError, match="SUCCESSOR_PRIOR_REVIEW_CHANGED"):
        verify_campaign_transition(src, queue, updated, stale, _loader(files),
                                   expected_cases=1, expected_segments=2)
