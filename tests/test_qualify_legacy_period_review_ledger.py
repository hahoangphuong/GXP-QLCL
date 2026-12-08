"""Pure no-DB qualification regression of private case review receipt."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from tools.qualify_legacy_period_review_ledger import (
    EXPECTED_SCHEMA, EXPECTED_SOURCE_SHA256, qualify,
)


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


def test_qualifies_nonchronological_source_ordinal_without_reordering():
    report = _report()
    qualified = qualify(report, expected_cases=1, expected_segments=2)
    assert qualified["case_review_count"] == 1
    assert qualified["expected_source_segments"] == 2
    assert qualified["historical_writes_authorized"] == 0
    assert len(qualified["ledger_sha256"]) == 64
    assert "case-800" not in json.dumps(qualified)


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(database="gxp_qlcl"),
    lambda r: r.update(database_writes=1),
    lambda r: r.update(legacy_case_segment_rows_read=1),
    lambda r: r["comparison"]["source_visit_restore_preview"].update(writes_authorized=1),
    lambda r: r["comparison"]["source_visit_restore_preview"].update(source_approval="APPROVED"),
    lambda r: r["comparison"]["source_visit_case_review_ledger"].update(historical_writes_authorized=1),
    lambda r: r["comparison"]["source_visit_case_review_ledger"]["records"][0].update(
        historical_write_authorized=True),
    lambda r: r["comparison"]["source_visit_case_review_ledger"]["records"][0][
        "source_visits"][0].update(ordinal=2),
    lambda r: r["comparison"]["source_visit_case_review_ledger"]["records"][0][
        "source_visits"][1].update(started_on="2013-12-14", ended_on="2013-12-13"),
    lambda r: r["comparison"]["source_visit_restore_preview"]["status_counts"].update(
        SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED=2),
    lambda r: r["comparison"]["source_visit_case_review_ledger"].update(
        canonical_digest_sha256="0"*64),
    lambda r: r["comparison"]["independent_source_minutes_lineage"][
        "target_inspected_vs_source_minutes"].update(
        TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES=2),
    lambda r: r["comparison"]["independent_minutes_chronology"][
        "status_counts"].update(MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW=2),
])
def test_private_ledger_fail_closed_on_drift(mutation):
    report = _report()
    mutation(report)
    with pytest.raises((ValueError, KeyError)):
        qualify(report, expected_cases=1, expected_segments=2)


def test_private_ledger_rejects_duplicate_source_identity():
    report = _report()
    packet = report["comparison"]["source_visit_case_review_ledger"]
    packet["records"] = [packet["records"][0], deepcopy(packet["records"][0])]
    packet["record_count"] = 2
    packet["expected_segment_count"] = 4
    packet["canonical_digest_sha256"] = sha256(json.dumps(
        packet["records"], sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    with pytest.raises(ValueError, match="DUPLICATE_LEGACY_ID"):
        qualify(report, expected_cases=2, expected_segments=4)
