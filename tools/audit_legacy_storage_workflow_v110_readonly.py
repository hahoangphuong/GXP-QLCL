"""V110 offline evidence-review workflow design; NO approval authority or writes.

Typed immutable review proposals, explicit evidence/authorization preconditions and
deny-all execution boundary. No persistence, identity provider, SQL or NAS hooks.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_acceptance_v109_readonly import (
    AcceptancePolicyProbe,
    PROHIBITED_ACTIONS,
    REQUIRED_EVIDENCE_BY_ROUTE,
    SCHEMA as V109_SCHEMA,
)
from tools.audit_legacy_storage_reconciliation_v108_readonly import REVIEW_ROUTE

SCHEMA = "gxp-legacy-v110-evidence-workflow-design/v1"
REVIEW_STATES = frozenset({
    "AWAITING_INDEPENDENT_EVIDENCE", "EVIDENCE_REVIEW_REQUIRED",
    "SUPERVISORY_REVIEW_REQUIRED", "REJECTED_IN_REVIEW",
})
WRITABLE_STATES = frozenset({"APPROVED_FOR_STORAGE_WRITE", "MIGRATED"})
REVIEWER_ROLE = "manager"  # a proposed role, NOT an approval granted by RBAC
PROPOSED_PERMISSIONS = frozenset({
    "legacy_reconciliation.evidence_review",
    "legacy_reconciliation.supervisory_approval",
})
# Existing role 'manager' does not have either proposed permission.
# Authentication and roles must be verified by a separate future service.


@dataclass(frozen=True, slots=True)
class ReviewEvidenceDescriptor:
    """Untrusted, caller-supplied description; not original document proof."""
    evidence_kind: str
    content_sha256: str
    source_system: str
    bound_case_key: str
    bound_site_key: str


@dataclass(frozen=True, slots=True)
class ReviewWorkflowProposal:
    route: str
    state: str
    evidence: tuple[ReviewEvidenceDescriptor, ...] = ()
    claimed_reviewer_role: str | None = None
    claimed_approval: bool = False


def review_transition(proposal: ReviewWorkflowProposal, requested_state: str) -> str:
    """Compute review-only disposition; never claim an authenticated approval."""
    v102.require(type(proposal) is ReviewWorkflowProposal, "V110_PROPOSAL_SHAPE")
    v102.require(proposal.route in REVIEW_ROUTE, "V110_ROUTE")
    v102.require(proposal.state in REVIEW_STATES, "V110_STATE")
    v102.require(isinstance(proposal.evidence, tuple), "V110_EVIDENCE_COLLECTION")
    v102.require(all(type(item) is ReviewEvidenceDescriptor
                     for item in proposal.evidence), "V110_EVIDENCE_SHAPE")
    v102.require(type(proposal.claimed_approval) is bool, "V110_APPROVAL_SHAPE")
    v102.require(proposal.claimed_reviewer_role is None or
                 isinstance(proposal.claimed_reviewer_role, str),
                 "V110_ROLE_SHAPE")
    v102.require(isinstance(requested_state, str), "V110_TARGET_SHAPE")
    if requested_state in WRITABLE_STATES:
        return "DENY_UNVERIFIED_DOCUMENT_RBAC_AND_APPROVAL"
    v102.require(requested_state in REVIEW_STATES, "V110_UNKNOWN_TARGET")
    if requested_state == "AWAITING_INDEPENDENT_EVIDENCE":
        return "REVIEW_ONLY_PROPOSAL_NOT_PERSISTED"
    if requested_state == "REJECTED_IN_REVIEW":
        return "REJECT_REVIEW_PROPOSAL_NOT_PERSISTED"
    # Self-asserted evidence, roles, signatures, approval booleans and hashes
    # must never promote a review state.
    return "DENY_NO_TRUSTED_EVIDENCE_REVIEWER_OR_APPROVAL_LEDGER"


def validate_descriptor_shape(descriptor: ReviewEvidenceDescriptor) -> bool:
    """Syntax-only, NOT document authentication (hash not recomputed)."""
    v102.require(type(descriptor) is ReviewEvidenceDescriptor,
                 "V110_DESCRIPTOR_TYPE")
    v102.require(isinstance(descriptor.evidence_kind, str)
                 and descriptor.evidence_kind in {
                     "ORIGINAL_DOCUMENT", "ISSUED_DECISION",
                     "SOURCE_LINEAGE", "SOURCE_REGISTRY",
                 }, "V110_EVIDENCE_KIND")
    v102.require(isinstance(descriptor.content_sha256, str) and
                 re.fullmatch(r"[a-f0-9]{64}", descriptor.content_sha256) is not None,
                 "V110_DIGEST_SHAPE")
    for value in (descriptor.source_system, descriptor.bound_case_key,
                  descriptor.bound_site_key):
        v102.require(type(value) is str and bool(value.strip()) and
                     len(value) <= 128, "V110_BINDING_SHAPE")
    return True


def workflow_design_report(base: dict) -> dict:
    v102.require(isinstance(base, dict) and base.get("schema") == V109_SCHEMA,
                 "V110_UPSTREAM_SCHEMA")
    v102.require(base.get("manual_review_queue_proposals_disjoint") ==
                 dict(sorted(REVIEW_ROUTE.items())), "V110_ROUTE_BASELINE")
    gates = {
        "source_cases": 1496, "scoped_cases": 144, "p3_not_probed": 748,
        "manual_review_queue_proposals_total": 144,
        "manual_review_queue_entries_persisted": 0,
        "storage_binding_mutations_authorized": 0,
        "migration_approvals_issued": 0,
        "verifier_of_record_available": False,
        "rbac_operator_approval_verified": False,
        "document_authenticity_verified": False,
        "manual_review_plan_only": True,
        "database_writes": 0,
        "storage_bindings_written": 0,
        "document_binaries_opened": False,
        "additional_sql_queries_after_v108": 0,
        "additional_smb_calls_after_v108": 0,
        "additional_document_content_reads_after_v108": 0,
    }
    for key, value in gates.items():
        v102.require(base.get(key) == value, "V110_UPSTREAM_SAFETY")
    v102.require(set(base.get("required_independent_evidence_by_route", {})) ==
                 set(REVIEW_ROUTE), "V110_EVIDENCE_REQUIREMENT_KEYS")
    v102.require(set(base.get("prohibited_action_denial_matrix", {})) ==
                 set(PROHIBITED_ACTIONS) and
                 all(n == 6 for n in base["prohibited_action_denial_matrix"].values()),
                 "V110_V109_ACTION_DENIAL_BASELINE")

    denied_transitions = 0
    for route in REVIEW_ROUTE:
        for requested_state in WRITABLE_STATES:
            proposal = ReviewWorkflowProposal(
                route=route, state="AWAITING_INDEPENDENT_EVIDENCE",
                claimed_reviewer_role=REVIEWER_ROLE, claimed_approval=True,
            )
            v102.require(review_transition(proposal, requested_state) ==
                         "DENY_UNVERIFIED_DOCUMENT_RBAC_AND_APPROVAL",
                         "V110_WRITABLE_STATE_GUARD")
            denied_transitions += 1
    v102.require(denied_transitions == 12, "V110_TRANSITION_PARTITION")
    return {
        **base,
        "schema": SCHEMA,
        "review_workflow_intake_proposals_disjoint": dict(sorted(REVIEW_ROUTE.items())),
        "review_workflow_proposals_total": 144,
        "review_workflow_records_persisted": 0,
        "review_state_transitions_persisted": 0,
        "writable_state_transitions_denied": denied_transitions,
        "untrusted_evidence_is_authentication": False,
        "claimed_reviewer_role_is_authorization": False,
        "claimed_approval_is_verified": False,
        "evidence_hash_recomputed_from_document": False,
        "trusted_evidence_verifier_implemented": False,
        "independent_supervisory_approval_implemented": False,
        "audit_event_log_implemented": False,
        "production_write_gate_implemented": False,
        "database_schema_migrated": False,
        "api_routes_created": False,
        "manual_review_design_only": True,
        "writable_states_enabled": False,
        "storage_binding_mutations_authorized": 0,
        "additional_sql_queries_after_v109": 0,
        "additional_smb_calls_after_v109": 0,
        "additional_document_content_reads_after_v109": 0,
        "proposed_distinct_permissions": sorted(PROPOSED_PERMISSIONS),
        "required_independent_evidence_by_route": {
            k: list(REQUIRED_EVIDENCE_BY_ROUTE[k]) for k in sorted(REVIEW_ROUTE)
        },
    }


class EvidenceWorkflowDesignProbe(AcceptancePolicyProbe):
    def probe(self, selected: list[dict]) -> dict:
        return workflow_design_report(super().probe(selected))


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=EvidenceWorkflowDesignProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V110_EVIDENCE_WORKFLOW_DESIGN_FAILED")
        raise SystemExit(2)
