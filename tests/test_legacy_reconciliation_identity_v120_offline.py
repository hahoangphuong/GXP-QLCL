"""V120 caller OIDC claims cannot authorize reconciliation writes."""
from __future__ import annotations
from dataclasses import replace

import pytest

from tools.legacy_reconciliation_identity_v120_offline import (
    CandidateBinding, ClaimedOidcContext, DENIAL,
    evaluate_claimed_principal, required_trusted_inputs,
    PERMISSION_EVIDENCE_REVIEW, PERMISSION_SUPERVISORY,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, REVIEW_ROUTE_CODES, SNAPSHOT_SHA,
)

ACTOR="33333333-3333-4333-8333-333333333333"


def command():
    return DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim=ACTOR,
        idempotency_key="synthetic-v120-only",
    )


def claimed():
    return ClaimedOidcContext(
        issuer="https://accounts.google.com", subject="spoofed-subject",
        audience="fake-client-id", token="forged-header.payload.signature",
        email="forged@example.invalid", claimed_role="admin",
        claimed_permission=PERMISSION_SUPERVISORY,
    )


@pytest.mark.parametrize("role",[
    "", "reviewer", "supervisor", "manager", "admin", "owner", "migration",
])
@pytest.mark.parametrize("permission",[
    "", PERMISSION_EVIDENCE_REVIEW, PERMISSION_SUPERVISORY,
])
def test_v120_roles_and_permissions_from_request_remain_untrusted(role,permission):
    context=replace(claimed(),claimed_role=role,claimed_permission=permission)
    r=evaluate_claimed_principal(command(),context)
    assert r["decision"]==DENIAL
    assert r["allow_ledger_write"] is False
    assert r["allow_storage_binding_write"] is False
    assert r["sql_writes"]==0
    assert r["server_permission_looked_up"] is False
    assert "spoofed-subject" not in str(r)
    assert "forged@example.invalid" not in str(r)


@pytest.mark.parametrize("operation",[
    "INSERT_REVIEW","INSERT_EVIDENCE","INSERT_REVIEW_EVENT",
    "APPROVE","MIGRATE","CREATE_STORAGE_BINDING",
    "ALTER_OWNER","GRANT","DELETE","TRUNCATE",
])
def test_v120_no_operation_accepted_without_actual_verifier(operation):
    r=evaluate_claimed_principal(command(),claimed(),requested_operation=operation)
    assert r["decision"]==DENIAL
    assert r["api_routes_created"]==0
    assert r["permission_grants_created"]==0


@pytest.mark.parametrize("attested",[False,True])
def test_v120_self_asserted_verifier_attestation_not_trusted(attested):
    b=CandidateBinding(
        subject="spoofed-subject",actor_user_id=ACTOR,
        permission=PERMISSION_EVIDENCE_REVIEW,verifier_label="trusted",
        session_id="invented-session",trust_anchor_attested=attested,
    )
    r=evaluate_claimed_principal(command(),claimed(),binding=b)
    assert r["actor_bound_to_trusted_user"] is False
    assert r["issuer_signature_verified"] is False
    assert r["token_expiry_verified"] is False
    assert r["nonce_session_verified"] is False
    assert r["allow_ledger_write"] is False


@pytest.mark.parametrize("wrong",[
    object(),None,{"issuer":"https://accounts.google.com"},True,
])
def test_v120_rejects_untyped_oidc_context(wrong):
    with pytest.raises(ValueError,match="BLOCKED=V120_CONTEXT_SHAPE"):
        evaluate_claimed_principal(command(),wrong)


def test_v120_explicit_trusted_prerequisites_not_implemented():
    todo=required_trusted_inputs()
    assert len(todo)==9
    assert any("signature" in entry for entry in todo)
    assert any("separately authenticated supervisory approval" in entry for entry in todo)
    assert not evaluate_claimed_principal(command(),claimed())["server_permission_looked_up"]
