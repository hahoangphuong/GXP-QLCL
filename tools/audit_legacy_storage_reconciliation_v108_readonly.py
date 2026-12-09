"""V108 fail-closed reconciliation disposition of V102–V107 read-only evidence.

This adds NO SQL, SMB, document, or filesystem source reads over V107. It
produces only aggregated evidence classes and explicit non-authorization.
"""
from __future__ import annotations

import re

from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_triage_v107_readonly import DecisionEvidenceProbe

SCHEMA = "gxp-legacy-v108-reconciliation-disposition/v1"
V107_SCHEMA = "gxp-legacy-v107-cross-case-decision-evidence/v1"

V107_STATUS = {
    "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
    "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
    "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
}
V107_SITE_ONLY = {
    "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 2,
    "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW": 1,
    "NO_KT_STYLE_TOKEN_REVIEW": 1,
}
V107_DECISION = {
    "BOTH_CASES_DECISIONS_NO_CROSS_CASE_LINK_REVIEW": 1,
    "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS": 1,
}
V107_VISITS = {
    "SOURCE_VISIT_INTERVAL_UNRESOLVED": 1,
    "TARGET_SOURCE_VISIT_BEFORE_OTHER": 1,
}
V107_UNOWNED = {"SYNTACTIC_LEGACY_ID_OUTSIDE_FROZEN_SOURCE": 1}

# Review-only categories. This dictionary is policy, not a claim that source
# material or document signatures were authenticated.
REVIEW_ROUTE = {
    "EXACT_IDENTITY_FOLDER_METADATA_ONLY": 112,
    "OTHER_CASE_SAME_SITE_NEEDS_INDEPENDENT_LINEAGE": 2,
    "KT_NOT_IN_FROZEN_OWNER_COHORT": 1,
    "SITE_ONLY_WITHOUT_KT": 1,
    "NO_SITE_TOKEN_IN_APPROVED_YEARS": 25,
    "SOURCE_YEAR_NOT_ACCESSIBLE": 3,
}

def reconciliation_disposition(base: dict) -> dict:
    """Validate every frozen source partition before adding recommendations."""
    v102.require(isinstance(base, dict) and base.get("schema") == V107_SCHEMA,
                 "V108_UPSTREAM_SCHEMA")
    for key, val in {
        "source_cases": 1496,
        "scoped_cases": 144,
        "p3_not_probed": 748,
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
    }.items():
        v102.require(base.get(key) == val, "V108_UPSTREAM_INVARIANTS")

    for key, expected in (
        ("status_disjoint", V107_STATUS),
        ("site_only_kt_owner_review_disjoint", V107_SITE_ONLY),
        ("same_site_pair_decision_relation_review_disjoint", V107_DECISION),
        ("same_site_other_case_source_visit_relation_disjoint", V107_VISITS),
        ("unowned_kt_frozen_source_syntax_disjoint", V107_UNOWNED),
        ("not_found_reason_disjoint", {
            "SITE_TOKEN_ONLY_FOLDER": 4,
            "NEITHER_TOKEN_IN_CHECKED_YEAR_FOLDERS": 25,
        }),
        ("site_only_folder_count_disjoint", {"ONE_SITE_TOKEN_FOLDER": 4}),
        ("neither_token_year_population_disjoint", {
            "CHECKED_YEARS_NONEMPTY_NO_SITE_TOKEN": 25,
        }),
        ("unavailable_year_coverage_disjoint", {
            "ALL_SOURCE_YEARS_UNAVAILABLE": 3,
        }),
    ):
        v102.require(base.get(key) == expected, "V108_FROZEN_PARTITION")

    priorities = base.get("priority_status_cross_disjoint")
    v102.require(isinstance(priorities, dict)
                 and sum(v for k, v in priorities.items()
                         if k.startswith("P1_NO_RECORDED_DECISION__")) == 38
                 and sum(v for k, v in priorities.items()
                         if k.startswith("P2_OTHER_SCALAR_OFFSET_WITH_DECISION__")) == 106
                 and sum(priorities.values()) == 144, "V108_PRIORITY_PARTITION")
    v102.require(
        isinstance(base.get("decision_metadata_rows_scanned"), int)
        and 0 <= base["decision_metadata_rows_scanned"] < 20001,
        "V108_DECISION_BUDGET",
    )
    v102.require(
        base.get("distinct_year_roots_attempted") == 22
        and base.get("year_entries_enumerated") == 1750
        and base.get("direct_child_entries_enumerated") == 1869,
        "V108_IO_BASELINE",
    )
    v102.require(sum(REVIEW_ROUTE.values()) == 144, "V108_ROUTE_PARTITION")

    return {
        **base,
        "schema": SCHEMA,
        "reconciliation_review_route_disjoint": dict(sorted(REVIEW_ROUTE.items())),
        "document_candidate_folder_metadata_only": 112,
        "unresolved_needs_independent_case_or_source_evidence": 4,
        "unresolved_no_site_token_in_checked_years": 25,
        "unresolved_inaccessible_source_year": 3,
        "source_population_inspected": 1496,
        "actionable_storage_bindings": 0,
        "cases_proven_reconciled": 0,
        "cases_cleared_for_migration": 0,
        "historical_scalar_date_corrections_authorized": 0,
        "case_lineage_reassignments_authorized": 0,
        "required_next_evidence": {
            "EXACT_IDENTITY_FOLDER_METADATA_ONLY":
                "INDEPENDENT_DOCUMENT_AUTHENTICATION_AND_CASE_OWNER_APPROVAL",
            "OTHER_CASE_SAME_SITE_NEEDS_INDEPENDENT_LINEAGE":
                "INDEPENDENT_CASE_LINEAGE_AND_DECISION_OWNER_EVIDENCE",
            "KT_NOT_IN_FROZEN_OWNER_COHORT":
                "AUTHORIZED_EXTERNAL_KT_PROVENANCE",
            "SITE_ONLY_WITHOUT_KT":
                "INDEPENDENT_CASE_FOLDER_IDENTITY_EVIDENCE",
            "NO_SITE_TOKEN_IN_APPROVED_YEARS":
                "APPROVED_SOURCE_ANCHOR_OR_DOCUMENT_PROVENANCE",
            "SOURCE_YEAR_NOT_ACCESSIBLE":
                "RESTORE_APPROVED_YEAR_ROOT_ACCESS_AND_REQUALIFY",
        },
        "independent_document_proof_obtained": False,
        "auto_mutation_authorized": False,
        "additional_readonly_sql_queries_after_v107": 0,
        "additional_smb_calls_after_v107": 0,
        "additional_document_content_reads_after_v107": 0,
    }


class ReconciliationDispositionProbe(DecisionEvidenceProbe):
    def probe(self, selected: list[dict]) -> dict:
        return reconciliation_disposition(super().probe(selected))


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=ReconciliationDispositionProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V108_RECONCILIATION_FAILED")
        raise SystemExit(2)
