"""V119 offline status classification is always zero-authority."""
from __future__ import annotations
from dataclasses import replace

import pytest

from tools.legacy_reconciliation_v119_disposable_idempotency import (
    SyntheticDatabasePrincipal, SCHEMA, classify_reservation,
    prepare_disposable_reservation,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, SNAPSHOT_SHA, REVIEW_ROUTE_CODES,
)

ROLE="v119_actor_123456789abc"
ACTOR="33333333-3333-4333-8333-333333333333"


def _command():
    return DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim=ACTOR,
        idempotency_key="synthetic-v119",
    )


def test_v119_synthetic_principal_is_not_identity_verification():
    report=prepare_disposable_reservation(
        _command(),SyntheticDatabasePrincipal(ROLE),
    )
    assert report["schema"]==SCHEMA
    assert report["command_kind"]=="INTAKE"
    assert report["db_actor_identity_verified"] is False
    assert report["end_user_identity_verified"] is False
    assert report["actual_rbac_verified"] is False
    assert report["approval_verified"] is False
    assert report["idempotency_lease_persisted"] is False
    assert report["authorization_to_write"] is False
    assert report["ledger_rows_written"]==0
    assert report["storage_binding_rows_written"]==0
    assert ACTOR not in str(report)


def test_v119_synthetic_replay_classification():
    kwargs=dict(trusted_session_role=ROLE,proposed_digest="a"*64,
                caller_actor_claim=ACTOR)
    assert classify_reservation(stored_digest=None,**kwargs)=="NEW_RESERVATION_ONLY"
    assert classify_reservation(stored_digest="a"*64,**kwargs)=="IDENTICAL_REPLAY_NO_WRITE"
    assert classify_reservation(stored_digest="b"*64,**kwargs)=="CONFLICT_DIFFERENT_PAYLOAD_DENIED"


@pytest.mark.parametrize("role",["postgres","gxp_app","admin","v119_actor_invalid","","v119_actor_123"])
def test_v119_untrusted_session_role_denied(role):
    with pytest.raises(ValueError,match="BLOCKED=V119_NO_TRUSTED_DISPOSABLE_SESSION_ROLE"):
        classify_reservation(trusted_session_role=role,stored_digest=None,
                             proposed_digest="a"*64,caller_actor_claim=ACTOR)


@pytest.mark.parametrize("digest",["A"*64,"a"*63,"z"*64,None,11])
def test_v119_bad_proposed_hash_denied(digest):
    with pytest.raises(ValueError,match="BLOCKED=V119_DIGEST_SHAPE"):
        classify_reservation(trusted_session_role=ROLE,stored_digest=None,
                             proposed_digest=digest,caller_actor_claim=ACTOR)


def test_v119_bad_stored_hash_denied():
    with pytest.raises(ValueError,match="BLOCKED=V119_STORED_DIGEST_SHAPE"):
        classify_reservation(trusted_session_role=ROLE,stored_digest="invalid",
                             proposed_digest="a"*64,caller_actor_claim=ACTOR)


@pytest.mark.parametrize("role,synthetic",[
    ("gxp_app",True),("postgres",True),(ROLE,False),
])
def test_v119_principal_gate_is_closed(role,synthetic):
    with pytest.raises(ValueError,match="BLOCKED=V119_"):
        prepare_disposable_reservation(
            _command(),SyntheticDatabasePrincipal(role,synthetic),
        )


def test_v119_claimed_actor_change_never_promotes_authorization():
    candidate=replace(_command(),actor_claim="44444444-4444-4444-8444-444444444444")
    r=prepare_disposable_reservation(candidate,SyntheticDatabasePrincipal(ROLE))
    assert r["authorization_to_write"] is False
    assert r["db_actor_identity_verified"] is False
