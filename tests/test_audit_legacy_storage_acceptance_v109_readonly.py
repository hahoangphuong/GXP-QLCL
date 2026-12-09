"""V109 read-only acceptance-policy gates: no evidence label grants writes."""
from __future__ import annotations

from pathlib import Path
import json
import runpy

import pytest

from tools.audit_legacy_storage_acceptance_v109_readonly import (
    SCHEMA,
    PROHIBITED_ACTIONS,
    REQUIRED_EVIDENCE_BY_ROUTE,
    acceptance_policy_report,
    disposition_for_request,
)
from tools.audit_legacy_storage_reconciliation_v108_readonly import (
    REVIEW_ROUTE, reconciliation_disposition,
)


def evidence_report():
    # Reuses the exact frozen 1,496/144 partition fixture from V108 without
    # importing a non-package tests namespace.
    path = Path(__file__).with_name(
        "test_audit_legacy_storage_reconciliation_v108_readonly.py"
    )
    v108_fixture = runpy.run_path(str(path))["baseline"]()
    return reconciliation_disposition(v108_fixture)


def test_v109_all_144_review_only_and_all_action_denials():
    result = acceptance_policy_report(evidence_report())
    assert result["schema"] == SCHEMA
    assert result["manual_review_queue_proposals_disjoint"] == (
        dict(sorted(REVIEW_ROUTE.items()))
    )
    assert result["manual_review_queue_proposals_total"] == 144
    assert result["manual_review_queue_entries_persisted"] == 0
    assert result["storage_binding_mutation_attempts"] == 0
    assert result["storage_binding_mutations_authorized"] == 0
    assert result["legacy_date_mutations_authorized"] == 0
    assert result["migration_approvals_issued"] == 0
    assert result["historical_case_reassignments_authorized"] == 0
    assert set(result["prohibited_action_denial_matrix"]) == PROHIBITED_ACTIONS
    assert all(n == 6 for n in result["prohibited_action_denial_matrix"].values())
    assert result["verifier_of_record_available"] is False
    assert result["rbac_operator_approval_verified"] is False
    assert result["document_authenticity_verified"] is False
    assert result["manual_review_plan_only"] is True
    assert result["additional_sql_queries_after_v108"] == 0
    assert result["additional_smb_calls_after_v108"] == 0
    assert result["additional_document_content_reads_after_v108"] == 0
    assert result["database_writes"] == result["storage_bindings_written"] == 0
    assert sum(result["manual_review_queue_proposals_disjoint"].values()) == 144
    raw = json.dumps(result)
    for sensitive in ("(ID-", "(KT-", "gxp-web-prod", "QD-31", "\\\\"):
        assert sensitive not in raw


@pytest.mark.parametrize("route", sorted(REVIEW_ROUTE))
@pytest.mark.parametrize("action", sorted(PROHIBITED_ACTIONS))
def test_v109_no_self_reported_evidence_can_authorize_mutation(route, action):
    labels = REQUIRED_EVIDENCE_BY_ROUTE[route]
    assert disposition_for_request(
        route=route, action=action, evidence_labels=labels,
    ) == "DENY_NO_INDEPENDENT_AUTHENTICATION_OR_APPROVAL"
    assert disposition_for_request(
        route=route, action=action, evidence_labels=tuple(labels) + ("APPROVED",),
    ) == "DENY_NO_INDEPENDENT_AUTHENTICATION_OR_APPROVAL"
    assert disposition_for_request(
        route=route, action=action, evidence_labels=(),
    ) == "DENY_NO_INDEPENDENT_AUTHENTICATION_OR_APPROVAL"


@pytest.mark.parametrize("route", sorted(REVIEW_ROUTE))
def test_v109_review_queue_never_persists(route):
    assert disposition_for_request(
        route=route, action="QUEUE_MANUAL_REVIEW"
    ) == "REVIEW_QUEUE_PROPOSAL_ONLY_NOT_PERSISTED"


@pytest.mark.parametrize("field,bad", [
    ("schema", "gxp-legacy-v107-cross-case-decision-evidence/v1"),
    ("source_cases", 1495),
    ("scoped_cases", 145),
    ("p3_not_probed", 747),
    ("document_candidate_folder_metadata_only", 113),
    ("cases_proven_reconciled", 1),
    ("cases_cleared_for_migration", 1),
    ("actionable_storage_bindings", 1),
    ("historical_scalar_date_corrections_authorized", 1),
    ("case_lineage_reassignments_authorized", 1),
    ("independent_document_proof_obtained", True),
    ("auto_mutation_authorized", True),
    ("database_writes", 1),
    ("storage_bindings_written", 1),
    ("document_binaries_opened", True),
    ("document_signatures_verified", True),
    ("case_to_folder_assignment_authorized", True),
    ("case_parent_child_lineage_proven", True),
    ("folder_identity_automatically_reconciled", True),
    ("additional_readonly_sql_queries_after_v107", 1),
    ("additional_smb_calls_after_v107", 1),
    ("additional_document_content_reads_after_v107", 1),
])
def test_v109_upstream_promotion_is_rejected(field, bad):
    base = evidence_report()
    base[field] = bad
    with pytest.raises(ValueError, match="BLOCKED=V102_V109_"):
        acceptance_policy_report(base)


def test_v109_unknown_source_route_and_action_fail_closed():
    with pytest.raises(ValueError, match="BLOCKED=V102_V109_UNKNOWN_ROUTE"):
        disposition_for_request(route="SURPRISE", action="CREATE_STORAGE_BINDING")
    with pytest.raises(ValueError, match="BLOCKED=V102_V109_UNKNOWN_ACTION"):
        disposition_for_request(route="SITE_ONLY_WITHOUT_KT", action="OVERRIDE")
    with pytest.raises(ValueError, match="BLOCKED=V102_V109_EVIDENCE_LABEL_SHAPE"):
        disposition_for_request(route="SITE_ONLY_WITHOUT_KT",
                                action="CREATE_STORAGE_BINDING",
                                evidence_labels={"approved": True})


def test_v109_one_route_changed_but_sum_stays_144_is_rejected():
    base = evidence_report()
    base["reconciliation_review_route_disjoint"]["EXACT_IDENTITY_FOLDER_METADATA_ONLY"] -= 1
    base["reconciliation_review_route_disjoint"]["NO_SITE_TOKEN_IN_APPROVED_YEARS"] += 1
    with pytest.raises(ValueError, match="BLOCKED=V102_V109_SIX_ROUTE_PARTITION"):
        acceptance_policy_report(base)


def test_v109_missing_evidence_labels_not_assumed():
    base = evidence_report()
    del base["required_next_evidence"]["SOURCE_YEAR_NOT_ACCESSIBLE"]
    with pytest.raises(ValueError, match="BLOCKED=V102_V109_EVIDENCE_KEYS"):
        acceptance_policy_report(base)
