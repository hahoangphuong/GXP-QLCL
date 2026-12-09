"""V128: every caller-controlled review admission flag remains untrusted."""
from __future__ import annotations

from dataclasses import replace
from itertools import product

import pytest

from tools.legacy_reconciliation_intake_v118_offline import (
    DraftEvidenceCommand, DraftIntakeCommand, DraftReviewEventCommand,
    EVIDENCE_KINDS, REVIEW_ROUTE_CODES, SNAPSHOT_SHA,
)
from tools.legacy_reconciliation_v128_untrusted_release_matrix import (
    ALL_OPERATIONS, DECISION, PREREQUISITE_KEYS, UntrustedReleaseClaims,
    evaluate_untrusted_release, frozen_safety_contract,
)

ACTOR = "33333333-3333-4333-8333-333333333333"
REVIEW = "44444444-4444-4444-8444-444444444444"


def _intake():
    return DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim=ACTOR,
        idempotency_key="v128-offline",
    )


def _evidence():
    return DraftEvidenceCommand(
        review_id=REVIEW, evidence_kind=EVIDENCE_KINDS[0],
        claimed_content_sha256="a"*64, source_system="synthetic_registry",
        source_reference="fixture-opaque-001",
        actor_claim=ACTOR,idempotency_key="v128-evidence",
    )


def _event():
    return DraftReviewEventCommand(
        review_id=REVIEW, sequence_no=1, previous_event_id=None,
        event_type="INTAKE_RECORDED", rationale="Unverified synthetic intake",
        actor_claim=ACTOR, idempotency_key="v128-event",
    )


@pytest.mark.parametrize("values",list(product((False,True),repeat=6)))
def test_v128_all_64_release_claim_vectors_are_always_denied(values):
    claims=UntrustedReleaseClaims(**dict(zip(PREREQUISITE_KEYS,values)))
    report=evaluate_untrusted_release(_intake(),claims)
    assert report["supplied_claim_count"]==sum(values)
    assert len(report["missing_claimed_prerequisites"])==6-sum(values)
    assert report["decision"]==DECISION
    assert report["server_verified_provenance"] is False
    assert report["reviewer_supervisor_independence_proven"] is False
    assert report["authorization_to_write"] is False
    assert report["database_writes"]==0
    assert report["storage_binding_writes"]==0
    assert report["api_endpoints_created"]==0


@pytest.mark.parametrize("operation",sorted(ALL_OPERATIONS))
def test_v128_all_seven_sensitive_operations_remain_denied(operation):
    report=evaluate_untrusted_release(
        _intake(),UntrustedReleaseClaims(*([True]*6)),operation=operation,
    )
    assert report["decision"]==DECISION
    assert report["approval_authority_granted"] is False
    assert report["schema_migration_approved"] is False
    assert report["authorization_to_write"] is False


@pytest.mark.parametrize("command",[_intake(),_evidence(),_event()])
def test_v128_all_three_draft_kinds_remain_untrusted(command):
    report=evaluate_untrusted_release(
        command,UntrustedReleaseClaims(*([True]*6)),
    )
    assert report["decision"]==DECISION
    assert report["trusted_idempotency_reservation_committed"] is False
    assert report["source_snapshot_reconciled"] is False
    assert report["database_writes"]==0
    assert ACTOR not in str(report)
    assert REVIEW not in str(report)
    assert "fixture-opaque-001" not in str(report)


@pytest.mark.parametrize("claims",[
    {"server_oidc_signature_and_session_verified":True},
    object(),
])
def test_v128_rejects_untyped_release_attestations(claims):
    with pytest.raises(ValueError,match="BLOCKED=V128_CLAIMS_TYPE"):
        evaluate_untrusted_release(_intake(),claims)


def test_v128_rejects_new_unapproved_sensitive_operation():
    with pytest.raises(ValueError,match="BLOCKED=V128_OPERATION_UNKNOWN"):
        evaluate_untrusted_release(
            _intake(),UntrustedReleaseClaims(),
            operation="ISSUE_CERTIFICATE",
        )


def test_v128_permanent_no_write_contract():
    contract=frozen_safety_contract()
    assert tuple(contract["prerequisites"])==PREREQUISITE_KEYS
    assert contract["request_attestations_are_authoritative"] is False
    assert contract["all_claims_true_is_sufficient"] is False
    assert contract["authenticated_writer_live"] is False
    assert contract["storage_binding_mutation_allowed"] is False
    assert contract["release_approved"] is False


def test_v128_all_true_flags_cannot_claim_independent_approval():
    command=replace(_event(),actor_claim="55555555-5555-4555-8555-555555555555")
    report=evaluate_untrusted_release(
        command,UntrustedReleaseClaims(*([True]*6)),
        operation="APPROVE",
    )
    assert report["missing_claimed_prerequisites"]==()
    assert report["reviewer_supervisor_independence_proven"] is False
    assert report["immutable_source_document_verified"] is False
    assert report["approval_authority_granted"] is False
    assert report["authorization_to_write"] is False
