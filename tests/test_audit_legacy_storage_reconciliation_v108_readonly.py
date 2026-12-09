"""V108 aggregate-only reconciliation contract and fail-closed regression."""
from __future__ import annotations

from copy import deepcopy
import json

import pytest

from tools.audit_legacy_storage_reconciliation_v108_readonly import (
    reconciliation_disposition, REVIEW_ROUTE, SCHEMA,
)


def baseline():
    return {
        "schema": "gxp-legacy-v107-cross-case-decision-evidence/v1",
        "source_cases": 1496,
        "scoped_cases": 144,
        "p3_not_probed": 748,
        "status_disjoint": {
            "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
            "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
            "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
        },
        "priority_status_cross_disjoint": {
            "P1_NO_RECORDED_DECISION__ONE_FOLDER_DIRECT_METADATA_OBSERVED": 29,
            "P1_NO_RECORDED_DECISION__NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 7,
            "P1_NO_RECORDED_DECISION__YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 2,
            "P2_OTHER_SCALAR_OFFSET_WITH_DECISION__ONE_FOLDER_DIRECT_METADATA_OBSERVED": 83,
            "P2_OTHER_SCALAR_OFFSET_WITH_DECISION__NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 22,
            "P2_OTHER_SCALAR_OFFSET_WITH_DECISION__YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 1,
        },
        "not_found_reason_disjoint": {
            "SITE_TOKEN_ONLY_FOLDER": 4,
            "NEITHER_TOKEN_IN_CHECKED_YEAR_FOLDERS": 25,
        },
        "site_only_kt_owner_review_disjoint": {
            "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 2,
            "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW": 1,
            "NO_KT_STYLE_TOKEN_REVIEW": 1,
        },
        "same_site_pair_decision_relation_review_disjoint": {
            "BOTH_CASES_DECISIONS_NO_CROSS_CASE_LINK_REVIEW": 1,
            "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS": 1,
        },
        "same_site_other_case_source_visit_relation_disjoint": {
            "SOURCE_VISIT_INTERVAL_UNRESOLVED": 1,
            "TARGET_SOURCE_VISIT_BEFORE_OTHER": 1,
        },
        "unowned_kt_frozen_source_syntax_disjoint": {
            "SYNTACTIC_LEGACY_ID_OUTSIDE_FROZEN_SOURCE": 1,
        },
        "site_only_folder_count_disjoint": {"ONE_SITE_TOKEN_FOLDER": 4},
        "neither_token_year_population_disjoint": {
            "CHECKED_YEARS_NONEMPTY_NO_SITE_TOKEN": 25,
        },
        "unavailable_year_coverage_disjoint": {
            "ALL_SOURCE_YEARS_UNAVAILABLE": 3,
        },
        "decision_metadata_rows_scanned": 1220,
        "distinct_year_roots_attempted": 22,
        "year_entries_enumerated": 1750,
        "direct_child_entries_enumerated": 1869,
        "database_writes": 0,
        "storage_bindings_written": 0,
        "document_binaries_opened": False,
        "document_signatures_verified": False,
        "not_found_proves_absence": False,
        "migration_authorized": False,
        "folder_paths_exported": 0,
        "case_ids_exported": 0,
        "file_names_exported": 0,
        "year_search_expanded_beyond_source": False,
        "nested_directories_opened": False,
        "read_only_owner_rows_indexed": 1496,
        "additional_readonly_decision_queries": 1,
        "decision_metadata_query_readonly": True,
        "additional_sql_queries_after_v102": 0,
        "additional_smb_calls_after_v106": 0,
        "site_only_folder_reassigned": False,
        "case_to_folder_assignment_authorized": False,
        "folder_identity_automatically_reconciled": False,
        "case_parent_child_lineage_proven": False,
        "direct_case_lineage_evidence_observed": False,
        "external_kt_provenance_verified": False,
        "decision_relationship_evidence_observed": False,
        "same_site_other_case_pairs_reviewed": 2,
        "site_only_folder_without_kt": 1,
    }


def test_v108_full_reconciliation_disposition_is_non_actionable():
    report = reconciliation_disposition(baseline())
    assert report["schema"] == SCHEMA
    assert report["reconciliation_review_route_disjoint"] == dict(sorted(REVIEW_ROUTE.items()))
    assert sum(report["reconciliation_review_route_disjoint"].values()) == 144
    assert report["document_candidate_folder_metadata_only"] == 112
    assert report["unresolved_needs_independent_case_or_source_evidence"] == 4
    assert report["unresolved_no_site_token_in_checked_years"] == 25
    assert report["unresolved_inaccessible_source_year"] == 3
    assert report["cases_proven_reconciled"] == 0
    assert report["cases_cleared_for_migration"] == 0
    assert report["actionable_storage_bindings"] == 0
    assert report["historical_scalar_date_corrections_authorized"] == 0
    assert report["case_lineage_reassignments_authorized"] == 0
    assert report["auto_mutation_authorized"] is False
    assert report["additional_readonly_sql_queries_after_v107"] == 0
    assert report["additional_smb_calls_after_v107"] == 0
    assert report["additional_document_content_reads_after_v107"] == 0
    assert len(report["required_next_evidence"]) == 6
    raw = json.dumps(report)
    for sensitive in ("(ID-", "(KT-", "gxp-web-prod", "\\\\", "QD-31"):
        assert sensitive not in raw


@pytest.mark.parametrize("field,bad", [
    ("schema", "gxp-legacy-v106-sibling-case-source-evidence/v1"),
    ("source_cases", 1495),
    ("scoped_cases", 145),
    ("p3_not_probed", 747),
    ("database_writes", 1),
    ("storage_bindings_written", 1),
    ("document_binaries_opened", True),
    ("document_signatures_verified", True),
    ("not_found_proves_absence", True),
    ("migration_authorized", True),
    ("case_ids_exported", 1),
    ("folder_paths_exported", 1),
    ("file_names_exported", 1),
    ("year_search_expanded_beyond_source", True),
    ("nested_directories_opened", True),
    ("read_only_owner_rows_indexed", 1495),
    ("additional_readonly_decision_queries", 2),
    ("decision_metadata_query_readonly", False),
    ("site_only_folder_reassigned", True),
    ("case_to_folder_assignment_authorized", True),
    ("folder_identity_automatically_reconciled", True),
    ("case_parent_child_lineage_proven", True),
    ("direct_case_lineage_evidence_observed", True),
    ("external_kt_provenance_verified", True),
    ("decision_relationship_evidence_observed", True),
    ("same_site_other_case_pairs_reviewed", 3),
    ("distinct_year_roots_attempted", 23),
    ("year_entries_enumerated", 1751),
    ("direct_child_entries_enumerated", 1870),
    ("decision_metadata_rows_scanned", 20001),
])
def test_v108_fail_closed_on_any_upstream_drift(field, bad):
    r = baseline()
    r[field] = bad
    with pytest.raises(ValueError, match="BLOCKED=V102_V108_"):
        reconciliation_disposition(r)


@pytest.mark.parametrize("field,bad", [
    ("status_disjoint", {"ONE_FOLDER_DIRECT_METADATA_OBSERVED": 113,
                         "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 28,
                         "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3}),
    ("site_only_kt_owner_review_disjoint", {"KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 3,
                                            "NO_KT_STYLE_TOKEN_REVIEW": 1}),
    ("same_site_pair_decision_relation_review_disjoint", {
        "CROSS_CASE_DECISION_LINK_RECORDED_REVIEW": 1,
        "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS": 1,
    }),
    ("unowned_kt_frozen_source_syntax_disjoint", {
        "SYNTACTIC_LEGACY_ID_IN_FROZEN_SOURCE": 1,
    }),
    ("not_found_reason_disjoint", {
        "SITE_TOKEN_ONLY_FOLDER": 5,
        "NEITHER_TOKEN_IN_CHECKED_YEAR_FOLDERS": 24,
    }),
    ("unavailable_year_coverage_disjoint", {
        "SOME_SOURCE_YEARS_AVAILABLE": 3,
    }),
])
def test_v108_rejects_unverified_evidence_promotions(field, bad):
    r = baseline()
    r[field] = bad
    with pytest.raises(ValueError, match="BLOCKED=V102_V108_FROZEN_PARTITION"):
        reconciliation_disposition(r)


def test_v108_priority_drift_without_changing_total_fails():
    r = baseline()
    r["priority_status_cross_disjoint"]["P1_NO_RECORDED_DECISION__ONE_FOLDER_DIRECT_METADATA_OBSERVED"] += 1
    r["priority_status_cross_disjoint"]["P2_OTHER_SCALAR_OFFSET_WITH_DECISION__ONE_FOLDER_DIRECT_METADATA_OBSERVED"] -= 1
    with pytest.raises(ValueError, match="BLOCKED=V102_V108_PRIORITY_PARTITION"):
        reconciliation_disposition(r)


def test_v108_missing_key_does_not_fall_back_to_guess():
    r = baseline()
    del r["same_site_pair_decision_relation_review_disjoint"]
    with pytest.raises(ValueError, match="BLOCKED=V102_V108_FROZEN_PARTITION"):
        reconciliation_disposition(r)
