"""V109 fail-closed, read-only acceptance gate for V108's 144 metadata records.

Policy-only aggregate output. No approvals are accepted as evidence by this
module; actual identity/document adjudication requires a separate, independently
authorized workflow not present here. No case-level writes or migrations.
"""
from __future__ import annotations

from collections import Counter
import re

from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_reconciliation_v108_readonly import (
    ReconciliationDispositionProbe,
    REVIEW_ROUTE,
    SCHEMA as V108_SCHEMA,
)

SCHEMA = "gxp-legacy-v109-acceptance-policy-gate/v1"

# These are not write permissions; they specify what an authorized *future*
# adjudication process must independently establish. Keep symbolic only.
REQUIRED_EVIDENCE_BY_ROUTE = {
    "EXACT_IDENTITY_FOLDER_METADATA_ONLY": (
        "INDEPENDENT_DOCUMENT_AUTHENTICATION",
        "CASE_SITE_DOCUMENT_OWNER_CONFIRMED",
        "AUTHENTICATED_OPERATOR_APPROVAL",
    ),
    "OTHER_CASE_SAME_SITE_NEEDS_INDEPENDENT_LINEAGE": (
        "ORIGINAL_REINSPECTION_LINEAGE_VERIFIED",
        "DECISION_OWNER_AND_CASE_SITE_VERIFIED",
        "AUTHENTICATED_OPERATOR_APPROVAL",
    ),
    "KT_NOT_IN_FROZEN_OWNER_COHORT": (
        "AUTHORIZED_EXTERNAL_CODE_PROVENANCE_VERIFIED",
        "INDEPENDENT_CASE_SITE_DOCUMENT_OWNER_CONFIRMED",
        "AUTHENTICATED_OPERATOR_APPROVAL",
    ),
    "SITE_ONLY_WITHOUT_KT": (
        "INDEPENDENT_CASE_DOCUMENT_IDENTITY_CONFIRMED",
        "AUTHENTICATED_OPERATOR_APPROVAL",
    ),
    "NO_SITE_TOKEN_IN_APPROVED_YEARS": (
        "AUTHORIZED_SOURCE_YEAR_OR_DOCUMENT_PROVENANCE",
        "INDEPENDENT_CASE_SITE_DOCUMENT_OWNER_CONFIRMED",
        "AUTHENTICATED_OPERATOR_APPROVAL",
    ),
    "SOURCE_YEAR_NOT_ACCESSIBLE": (
        "APPROVED_YEAR_ROOT_ACCESS_RESTORED",
        "REQUALIFIED_FOLDER_EVIDENCE",
        "INDEPENDENT_DOCUMENT_AUTHENTICATION",
        "AUTHENTICATED_OPERATOR_APPROVAL",
    ),
}
v102.require(set(REQUIRED_EVIDENCE_BY_ROUTE) == set(REVIEW_ROUTE),
             "V109_EVIDENCE_ROUTE_SET")

# Explicitly reject uncontrolled changes even if a caller presents plausible
# booleans or document labels: these are never proof of authorization.
PROHIBITED_ACTIONS = frozenset({
    "CREATE_STORAGE_BINDING",
    "UPDATE_STORAGE_BINDING",
    "REASSIGN_CASE_OR_SITE",
    "CORRECT_LEGACY_DATES",
    "MIGRATE_HISTORICAL_CASE",
    "AUTO_ACCEPT_DOCUMENT",
})


def disposition_for_request(*, route: str, action: str,
                            evidence_labels: object = ()) -> str:
    """A pure no-write predicate; evidence labels cannot confer approval.

    This audit-only tool does not possess an authentic verifier, RBAC
    session, immutable document provenance, or independent authorizer.
    """
    v102.require(route in REVIEW_ROUTE, "V109_UNKNOWN_ROUTE")
    v102.require(action in PROHIBITED_ACTIONS | {"QUEUE_MANUAL_REVIEW"},
                 "V109_UNKNOWN_ACTION")
    v102.require(isinstance(evidence_labels, (tuple, list, frozenset)),
                 "V109_EVIDENCE_LABEL_SHAPE")
    # A self-reported assertion has no authority to approve any mutation.
    if action == "QUEUE_MANUAL_REVIEW":
        return "REVIEW_QUEUE_PROPOSAL_ONLY_NOT_PERSISTED"
    return "DENY_NO_INDEPENDENT_AUTHENTICATION_OR_APPROVAL"


def acceptance_policy_report(base: dict) -> dict:
    v102.require(isinstance(base, dict) and base.get("schema") == V108_SCHEMA,
                 "V109_UPSTREAM_SCHEMA")
    v102.require(base.get("reconciliation_review_route_disjoint") ==
                 dict(sorted(REVIEW_ROUTE.items())), "V109_SIX_ROUTE_PARTITION")
    for key, required in {
        "source_cases": 1496,
        "scoped_cases": 144,
        "p3_not_probed": 748,
        "document_candidate_folder_metadata_only": 112,
        "unresolved_needs_independent_case_or_source_evidence": 4,
        "unresolved_no_site_token_in_checked_years": 25,
        "unresolved_inaccessible_source_year": 3,
        "cases_proven_reconciled": 0,
        "cases_cleared_for_migration": 0,
        "actionable_storage_bindings": 0,
        "historical_scalar_date_corrections_authorized": 0,
        "case_lineage_reassignments_authorized": 0,
        "independent_document_proof_obtained": False,
        "auto_mutation_authorized": False,
        "database_writes": 0,
        "storage_bindings_written": 0,
        "document_binaries_opened": False,
        "document_signatures_verified": False,
        "additional_readonly_sql_queries_after_v107": 0,
        "additional_smb_calls_after_v107": 0,
        "additional_document_content_reads_after_v107": 0,
        "case_to_folder_assignment_authorized": False,
        "case_parent_child_lineage_proven": False,
        "folder_identity_automatically_reconciled": False,
    }.items():
        v102.require(base.get(key) == required, "V109_UPSTREAM_SAFETY")

    counts = base["reconciliation_review_route_disjoint"]
    v102.require(sum(counts.values()) == 144, "V109_COHORT_PARTITION")
    for key, value in counts.items():
        v102.require(type(value) is int and value >= 0, "V109_NONNEGATIVE_COUNTS")
        v102.require(key in REQUIRED_EVIDENCE_BY_ROUTE, "V109_UNKNOWN_ROUTE_COUNTS")
    v102.require(set(base.get("required_next_evidence", {})) == set(REVIEW_ROUTE),
                 "V109_EVIDENCE_KEYS")

    action_rejections = Counter()
    for route in REVIEW_ROUTE:
        for action in PROHIBITED_ACTIONS:
            outcome = disposition_for_request(
                route=route, action=action,
                evidence_labels=REQUIRED_EVIDENCE_BY_ROUTE[route],
            )
            v102.require(outcome == "DENY_NO_INDEPENDENT_AUTHENTICATION_OR_APPROVAL",
                         "V109_UNAUTHORIZED_ACTION")
            action_rejections[action] += 1

    v102.require(len(action_rejections) == len(PROHIBITED_ACTIONS) and
                 all(n == 6 for n in action_rejections.values()),
                 "V109_DENIAL_MATRIX")
    return {
        **base,
        "schema": SCHEMA,
        "manual_review_queue_proposals_disjoint": dict(sorted(counts.items())),
        "manual_review_queue_proposals_total": 144,
        "manual_review_queue_entries_persisted": 0,
        "storage_binding_mutation_attempts": 0,
        "storage_binding_mutations_authorized": 0,
        "legacy_date_mutations_authorized": 0,
        "migration_approvals_issued": 0,
        "historical_case_reassignments_authorized": 0,
        "prohibited_action_denial_matrix": dict(sorted(action_rejections.items())),
        "required_independent_evidence_by_route": {
            key: list(value)
            for key, value in sorted(REQUIRED_EVIDENCE_BY_ROUTE.items())
        },
        "verifier_of_record_available": False,
        "rbac_operator_approval_verified": False,
        "document_authenticity_verified": False,
        "case_lineage_verified": False,
        "manual_review_plan_only": True,
        "additional_sql_queries_after_v108": 0,
        "additional_smb_calls_after_v108": 0,
        "additional_document_content_reads_after_v108": 0,
    }


class AcceptancePolicyProbe(ReconciliationDispositionProbe):
    def probe(self, selected: list[dict]) -> dict:
        return acceptance_policy_report(super().probe(selected))


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=AcceptancePolicyProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V109_ACCEPTANCE_POLICY_FAILED")
        raise SystemExit(2)
