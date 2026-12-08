"""V36 review packet tests are offline, source-pinned and fail-closed."""
from copy import deepcopy
from hashlib import sha256
import json
import os
import pytest

from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256
from tools.build_legacy_period_private_review_queue import (
    review_queue, write_private_exclusive, canonical_bytes,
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


from tools.triage_legacy_period_review_ledger import build_triage
from tools.qualify_legacy_period_review_ledger import EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256


def test_v36_private_queue_pins_owner_and_source_without_auto_approval():
    source = _report()
    before = deepcopy(source)
    queue, summary = review_queue(source, expected_cases=1, expected_segments=2)
    assert source == before
    assert summary["case_count"] == 1
    assert summary["source_segment_count"] == 2
    assert summary["human_reviews_completed"] == 0
    row = queue["records"][0]
    assert row["review_group"] == "REVIEW_MULTIVISIT_SEQUENCE"
    assert [v["started_on"] for v in row["source_visits"]] == [
        "2015-09-03", "2013-12-13",
    ]
    assert row["outcome_id"] == "outcome-800"
    assert row["migration_decision"] == "DO_NOT_MIGRATE"
    assert row["historical_write_authorized"] is False
    assert row["source_document_verified"] is False
    assert queue["source_authorized"] is False
    assert summary["queue_sha256"] == sha256(canonical_bytes(queue)).hexdigest()
    assert "outcome-800" not in json.dumps(summary)
    assert "2013-12-13" not in json.dumps(summary)


@pytest.mark.parametrize("field,value", [
    ("historical_write_authorized", True),
    ("case_id", None),
    ("outcome_id", ""),
    ("outcome_updated_at", None),
    ("persisted_visits", [{"ordinal": 1,
                           "started_on": "2015-09-03", "ended_on": "2015-09-03"}]),
])
def test_v36_owner_and_write_guards_block_modified_records(field, value):
    report = _report()
    report["comparison"]["source_visit_case_review_ledger"]["records"][0][field] = value
    with pytest.raises(ValueError, match="BLOCKED="):
        review_queue(report, expected_cases=1, expected_segments=2)


def test_v36_private_file_is_exclusive_and_mode_0600(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    path = directory / "review.json"
    write_private_exclusive(path, {"secret": "private"})
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        write_private_exclusive(path, {"secret": "not overwritten"})
    assert json.loads(path.read_text()) == {"secret": "private"}


def test_v36_private_writer_rejects_world_readable_directory(tmp_path):
    directory = tmp_path / "unsafe"
    directory.mkdir(mode=0o755)
    os.chmod(directory, 0o755)
    with pytest.raises(ValueError, match="PRIVATE_OUTPUT_DIRECTORY_PERMISSIONS"):
        write_private_exclusive(directory / "review.json", {"secret": "private"})
