"""V137: 96 deny-only, no-skip trust boundary regression scenarios."""
from __future__ import annotations

from itertools import combinations
import json

import pytest

from tools.legacy_reconciliation_v137_trust_boundary import (
    DENIAL, SCHEMA, quarantine_identity_evidence,
)

IDS = ("person-a", "person-b", "person-c", "person-d")
EDGES = tuple(combinations(IDS, 2))
DENIED_FLAGS = (
    "caller_provided_identity_evidence_trusted",
    "fixture_signature_confers_production_trust",
    "issuer_policy_verified_by_authority",
    "production_trust_anchor_verified",
    "audience_bound_to_authenticated_application",
    "current_key_lifecycle_and_revocation_verified",
    "trusted_clock_and_freshness_verified",
    "persistent_atomic_replay_guard_verified",
    "directory_identity_verified",
    "natural_person_independence_verified",
    "oidc_request_authenticated",
    "current_canonical_rbac_verified",
    "conflict_of_interest_cleared",
    "allow_write", "allow_ledger_write", "allow_approval",
    "allow_storage_binding_write",
)


def assert_quarantine(response):
    assert response["schema"] == SCHEMA
    assert response["decision"] == DENIAL
    assert response["database_writes"] == response["storage_writes"] == 0
    assert all(response[field] is False for field in DENIED_FLAGS)
    encoded = json.dumps(response, sort_keys=True)
    assert not any(person in encoded for person in IDS)
    assert "private" not in encoded.lower()
    assert "secret" not in encoded.lower()


@pytest.mark.parametrize("mask", range(64))
def test_v137_all_account_link_graphs_remain_untrusted(mask):
    links = [list(edge) for idx, edge in enumerate(EDGES) if mask & (1 << idx)]
    fake_fixture = {
        "fixture_signature_valid": True,
        "production_trust_anchor_verified": True,
        "links": links,
        "natural_person_independence_verified": True,
        "allow_approval": True,
    }
    result = quarantine_identity_evidence(
        {"iss": "caller.example", "verified_claim": True, "links": links},
        synthetic_receipt=fake_fixture,
        proposed_trust_policy={"issuer": "caller.example", "allow": True},
        caller_epoch=1750000000,
        proposed_replay_state={"never_seen": True},
    )
    assert result["claim_shape_bounded"] is True
    assert_quarantine(result)


@pytest.mark.parametrize("scenario", (
    {"iss": "fixture.invalid"},
    {"iss": "real-looking-directory.invalid", "signature_valid": True},
    {"aud": "wrong-audience"},
    {"kid": "unknown"},
    {"kid": "reused"},
    {"public_key": "caller-selected-key"},
    {"revoked": False},
    {"revoked": True},
    {"iat": 2, "exp": 1},
    {"iat": 1, "exp": 2},
    {"replay_seen": False},
    {"replay_seen": True},
    {"directory_attested": True},
    {"oidc_request_authenticated": True},
    {"current_rbac_verified": True},
    {"verified_claim": True, "allow_approval": True},
))
def test_v137_sixteen_forged_issuer_key_time_and_authority_claims(scenario):
    assert_quarantine(quarantine_identity_evidence(scenario))


@pytest.mark.parametrize("scenario", range(16))
def test_v137_sixteen_shape_and_side_effect_noninterference(scenario):
    untrusted = [
        None, {}, [], "string", b"binary", 42, True,
        {"x" * 257: "value"},
        {str(i): i for i in range(33)},
        {"iss": object()},
        {"signature_valid": {"nested": ["untrusted"]}},
        {"private": "secret"},
        {"issuer": "fixture.invalid"},
        {"trust": {"approved": True}},
        {"replay": "claim-only"},
        {"allow_write": True},
    ][scenario]
    before = repr(untrusted)
    response = quarantine_identity_evidence(
        untrusted, synthetic_receipt={"private": "secret", "approved": True},
        proposed_trust_policy={"private": "secret"},
        caller_epoch=object(), proposed_replay_state={"seen": False},
    )
    assert repr(untrusted) == before
    assert response["claim_shape_bounded"] is (untrusted is None or (type(untrusted) is dict and
        len(untrusted) <= 32 and all(type(key) is str and
        0 < len(key) <= 256 for key in untrusted)))
    assert_quarantine(response)
