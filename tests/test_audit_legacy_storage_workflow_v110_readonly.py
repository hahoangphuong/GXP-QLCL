"""V110 offline evidence and RBAC spoofing regression; no document reads."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import json
import runpy

import pytest

from tools.audit_legacy_storage_workflow_v110_readonly import (
    SCHEMA, REVIEW_STATES, WRITABLE_STATES, PROPOSED_PERMISSIONS,
    ReviewEvidenceDescriptor, ReviewWorkflowProposal,
    review_transition, validate_descriptor_shape, workflow_design_report,
)
from tools.audit_legacy_storage_acceptance_v109_readonly import (
    PROHIBITED_ACTIONS, acceptance_policy_report,
)
from tools.audit_legacy_storage_reconciliation_v108_readonly import (
    REVIEW_ROUTE, reconciliation_disposition,
)


def upstream():
    raw = runpy.run_path(str(
        Path(__file__).with_name(
            "test_audit_legacy_storage_reconciliation_v108_readonly.py"
        )
    ))["baseline"]()
    return acceptance_policy_report(reconciliation_disposition(raw))


def sample_descriptor():
    return ReviewEvidenceDescriptor(
        evidence_kind="ISSUED_DECISION",
        content_sha256="a" * 64,
        source_system="source-system",
        bound_case_key="case-ref",
        bound_site_key="site-ref",
    )


def test_v110_144_review_proposals_zero_mutations():
    r = workflow_design_report(upstream())
    assert r["schema"] == SCHEMA
    assert r["review_workflow_intake_proposals_disjoint"] == dict(sorted(REVIEW_ROUTE.items()))
    assert r["review_workflow_proposals_total"] == 144
    assert r["review_workflow_records_persisted"] == 0
    assert r["review_state_transitions_persisted"] == 0
    assert r["writable_state_transitions_denied"] == 12
    assert r["writable_states_enabled"] is False
    assert r["manual_review_design_only"] is True
    assert r["trusted_evidence_verifier_implemented"] is False
    assert r["independent_supervisory_approval_implemented"] is False
    assert r["audit_event_log_implemented"] is False
    assert r["production_write_gate_implemented"] is False
    assert r["database_schema_migrated"] is False
    assert r["api_routes_created"] is False
    assert r["storage_binding_mutations_authorized"] == 0
    assert r["additional_sql_queries_after_v109"] == 0
    assert r["additional_smb_calls_after_v109"] == 0
    assert r["additional_document_content_reads_after_v109"] == 0
    assert set(r["proposed_distinct_permissions"]) == PROPOSED_PERMISSIONS
    assert len(r["required_independent_evidence_by_route"]) == 6
    raw = json.dumps(r)
    for secret in ("(ID-", "(KT-", "gxp-web-prod", "QD-31", "\\\\"):
        assert secret not in raw


@pytest.mark.parametrize("route", sorted(REVIEW_ROUTE))
@pytest.mark.parametrize("target", sorted(WRITABLE_STATES))
@pytest.mark.parametrize("spoof", ["none", "role", "approval", "both", "evidence"])
def test_v110_all_mutation_targets_denied_even_spoofed(route, target, spoof):
    proposal = ReviewWorkflowProposal(
        route=route,
        state="EVIDENCE_REVIEW_REQUIRED",
        evidence=(sample_descriptor(),) if spoof == "evidence" else (),
        claimed_reviewer_role="manager" if spoof in {"role", "both"} else None,
        claimed_approval=spoof in {"approval", "both"},
    )
    assert review_transition(proposal, target) == (
        "DENY_UNVERIFIED_DOCUMENT_RBAC_AND_APPROVAL"
    )


@pytest.mark.parametrize("route", sorted(REVIEW_ROUTE))
def test_v110_review_only_states_are_not_approval(route):
    p = ReviewWorkflowProposal(
        route=route, state="AWAITING_INDEPENDENT_EVIDENCE",
    )
    assert review_transition(p, "AWAITING_INDEPENDENT_EVIDENCE") == (
        "REVIEW_ONLY_PROPOSAL_NOT_PERSISTED"
    )
    assert review_transition(p, "REJECTED_IN_REVIEW") == (
        "REJECT_REVIEW_PROPOSAL_NOT_PERSISTED"
    )
    for target in ("EVIDENCE_REVIEW_REQUIRED", "SUPERVISORY_REVIEW_REQUIRED"):
        assert review_transition(p, target) == (
            "DENY_NO_TRUSTED_EVIDENCE_REVIEWER_OR_APPROVAL_LEDGER"
        )


@pytest.mark.parametrize("field,bad", [
    ("schema", "gxp-legacy-v108-reconciliation-disposition/v1"),
    ("source_cases", 1495),
    ("scoped_cases", 143),
    ("p3_not_probed", 747),
    ("manual_review_queue_proposals_total", 145),
    ("manual_review_queue_entries_persisted", 1),
    ("storage_binding_mutations_authorized", 1),
    ("migration_approvals_issued", 1),
    ("verifier_of_record_available", True),
    ("rbac_operator_approval_verified", True),
    ("document_authenticity_verified", True),
    ("manual_review_plan_only", False),
    ("database_writes", 1),
    ("storage_bindings_written", 1),
    ("document_binaries_opened", True),
    ("additional_sql_queries_after_v108", 1),
    ("additional_smb_calls_after_v108", 1),
    ("additional_document_content_reads_after_v108", 1),
])
def test_v110_upstream_promotion_rejected(field, bad):
    base = upstream()
    base[field] = bad
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_"):
        workflow_design_report(base)


def test_v110_mismatched_route_split_rejected_even_144_total():
    base = upstream()
    base["manual_review_queue_proposals_disjoint"]["EXACT_IDENTITY_FOLDER_METADATA_ONLY"] -= 1
    base["manual_review_queue_proposals_disjoint"]["SOURCE_YEAR_NOT_ACCESSIBLE"] += 1
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_ROUTE_BASELINE"):
        workflow_design_report(base)


def test_v110_malformed_policy_denial_matrix_rejected():
    base = upstream()
    base["prohibited_action_denial_matrix"]["CREATE_STORAGE_BINDING"] = 5
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_V109_ACTION_DENIAL_BASELINE"):
        workflow_design_report(base)


@pytest.mark.parametrize("changes", [
    {"content_sha256": "FAKE"},
    {"content_sha256": "A" * 64},
    {"evidence_kind": "UNKNOWN"},
    {"source_system": ""},
    {"bound_case_key": ""},
    {"bound_site_key": "x" * 129},
])
def test_v110_descriptor_rejects_weak_shape_without_authenticating(changes):
    descriptor = replace(sample_descriptor(), **changes)
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_"):
        validate_descriptor_shape(descriptor)


def test_v110_digest_shape_not_cryptographic_authentication():
    assert validate_descriptor_shape(sample_descriptor()) is True
    assert isinstance(sample_descriptor().content_sha256, str)
    assert not callable(getattr(sample_descriptor(), "verify_document", None))


def test_v110_reject_unknown_or_invalid_transitions():
    p = ReviewWorkflowProposal(route="SITE_ONLY_WITHOUT_KT",
                               state="AWAITING_INDEPENDENT_EVIDENCE")
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_UNKNOWN_TARGET"):
        review_transition(p, "SIGNED_AND_AUTHENTICATED")
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_ROUTE"):
        review_transition(replace(p, route="UNKNOWN"), "EVIDENCE_REVIEW_REQUIRED")
    with pytest.raises(ValueError, match="BLOCKED=V102_V110_STATE"):
        review_transition(replace(p, state="MIGRATED"), "EVIDENCE_REVIEW_REQUIRED")
