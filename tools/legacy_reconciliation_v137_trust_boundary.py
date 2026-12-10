"""V137 offline trust-boundary admission quarantine.

This is NOT a trusted issuer verifier, identity provider, replay register, or
authorization service. There is intentionally NO allow path, network, DB, key
material, system clock, request context or filesystem IO. All caller-provided
claims are untrusted, including apparently valid V135/V136 fixture reports.
"""
from __future__ import annotations

from collections.abc import Mapping

SCHEMA = "gxp-legacy-v137-trust-boundary-quarantine/v1"
DENIAL = "DENY_NO_ESTABLISHED_TRUSTED_DIRECTORY_OR_OPERATIONAL_AUTHORITY"
MAX_CLAIM_FIELDS = 32
MAX_STRING = 256
UNTRUSTED_SIGNATURE_FIELDS = frozenset((
    "iss", "aud", "kid", "public_key", "signature_valid", "iat", "exp",
    "revoked", "replay_seen", "verified_claim", "directory_attested",
    "fixture_signature_valid", "production_trust_anchor_verified",
    "oidc_request_authenticated", "current_rbac_verified",
))


def quarantine_identity_evidence(
    claims: object = None, *, synthetic_receipt: object = None,
    proposed_trust_policy: object = None, caller_epoch: object = None,
    proposed_replay_state: object = None,
) -> dict[str, object]:
    """Return non-sensitive deny-only decision; never interpret claims as trust.

    An externally provided trust policy, epoch or replay state is not a
    trust-store, trusted time source or persistent replay guard. Even an Ed25519
    signature verified under a fixture key cannot establish an issuer, a
    natural-person identity, an OIDC session, live RBAC or approval authority.
    """
    shape_valid = (
        claims is None or (
            isinstance(claims, dict)
            and type(claims) is dict
            and len(claims) <= MAX_CLAIM_FIELDS
            and all(
                type(key) is str and 0 < len(key) <= MAX_STRING
                for key in claims
            )
        )
    )
    # Never traverse, serialize or echo untrusted values in result or logs.
    # Nothing supplied by a caller is treated as trusted key/issuer/clock/state.
    return {
        "schema": SCHEMA,
        "claim_shape_bounded": shape_valid,
        "caller_provided_identity_evidence_trusted": False,
        "fixture_signature_confers_production_trust": False,
        "issuer_policy_verified_by_authority": False,
        "production_trust_anchor_verified": False,
        "audience_bound_to_authenticated_application": False,
        "current_key_lifecycle_and_revocation_verified": False,
        "trusted_clock_and_freshness_verified": False,
        "persistent_atomic_replay_guard_verified": False,
        "directory_identity_verified": False,
        "natural_person_independence_verified": False,
        "oidc_request_authenticated": False,
        "current_canonical_rbac_verified": False,
        "conflict_of_interest_cleared": False,
        "allow_write": False,
        "allow_ledger_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "database_writes": 0,
        "storage_writes": 0,
        "decision": DENIAL,
    }
