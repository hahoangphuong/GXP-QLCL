"""V136 synthetic Ed25519 key rotation/revocation: NO operational trust.

Public fixture signing seeds are disclosed in tests. The pinned registry and
caller-selected synthetic epoch are NOT a trusted directory or server clock.
Only proves test signatures and fixture lifecycle; never authorizes operations.
No application route, HTTP, DB, filesystem or StorageBinding effects.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ROLES, UntrustedDuties, assess_untrusted_separation,
)
from tools.legacy_reconciliation_v135_synthetic_ed25519_fixture import (
    _reject_duplicates, REQUIRED_FIELDS,
)

SCHEMA = "gxp-legacy-v136-public-fixture-rotation-revocation/v1"
DENIAL = "DENY_FIXTURE_KEY_LIFECYCLE_NOT_TRUSTED_IDENTITY"
FIXTURE_SWITCH = 1750000000
FIXTURE_ISSUER = "v136.fixture.invalid"
FIXTURE_AUDIENCE = "directory-lifecycle-test-only"


@dataclass(frozen=True, slots=True)
class FixturePublicKey:
    kid: str
    pub_hex: str
    not_before: int
    not_after: int
    revoked_at: int | None


# Keys are made from PUBLIC seeds 32..63 and 64..95 in tests.
# The old key is revoked before its scheduled retirement (emergency scenario).
FIXTURE_KEYS = (
    FixturePublicKey(
        "v136-old",
        "29acbae141bccaf0b22e1a94d34d0bc7361e526d0bfe12c89794bc9322966dd7",
        FIXTURE_SWITCH - 7200, FIXTURE_SWITCH, FIXTURE_SWITCH - 120,
    ),
    FixturePublicKey(
        "v136-rotated",
        "2543b92ff1095511476adc8369db6ddc933665a11978dda1404ee1066ca9559d",
        FIXTURE_SWITCH - 300, FIXTURE_SWITCH + 7200, None,
    ),
)


def inspect_synthetic_key_lifecycle(
    duties: UntrustedDuties, *, payload_bytes: bytes,
    signature: bytes, fixture_epoch: int,
) -> dict:
    """Verify test-only Ed25519 and synthetic key-lifecycle gates.

    fixture_epoch is caller-supplied, NOT a secure server clock. The embedded
    registry is a publicly reproducible test registry, NOT an authentic source
    of production signing authority. Never accept this output for approval.
    """
    structural = assess_untrusted_separation(duties)
    if (
        type(payload_bytes) is not bytes or not 0 < len(payload_bytes) <= 4096
        or type(signature) is not bytes or len(signature) != 64
        or type(fixture_epoch) is not int
    ):
        raise ValueError("BLOCKED=V136_INPUT_SHAPE")
    try:
        value = json.loads(
            payload_bytes.decode("utf-8"),
            object_pairs_hook=_reject_duplicates,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("BLOCKED=V136_INVALID_JSON") from exc
    if type(value) is not dict or set(value) != REQUIRED_FIELDS:
        raise ValueError("BLOCKED=V136_PAYLOAD_FIELDS")
    if (
        value["iss"] != FIXTURE_ISSUER
        or value["aud"] != FIXTURE_AUDIENCE
        or type(value["kid"]) is not str
    ):
        raise ValueError("BLOCKED=V136_FIXTURE_ISSUER_AUDIENCE")
    matches = [item for item in FIXTURE_KEYS if item.kid == value["kid"]]
    if len(matches) != 1:
        raise PermissionError("BLOCKED=V136_UNKNOWN_FIXTURE_KEY")
    key = matches[0]
    if (
        not key.not_before <= fixture_epoch < key.not_after
        or (key.revoked_at is not None and fixture_epoch >= key.revoked_at)
    ):
        raise PermissionError("BLOCKED=V136_FIXTURE_KEY_RETIRED_OR_REVOKED")
    if (
        type(value["iat"]) is not int or type(value["exp"]) is not int
        or not value["iat"] <= fixture_epoch < value["exp"]
        or not 0 < value["exp"] - value["iat"] <= 3600
    ):
        raise PermissionError("BLOCKED=V136_FIXTURE_RECEIPT_STALE")
    ids = {getattr(duties, name).actor_user_id for name in ROLES}
    links = value["links"]
    if type(links) is not list or len(links) > 6:
        raise ValueError("BLOCKED=V136_LINK_SHAPE")
    seen: set[tuple[str, str]] = set()
    for link in links:
        if (
            type(link) is not list or len(link) != 2
            or type(link[0]) is not str or type(link[1]) is not str
            or link[0] not in ids or link[1] not in ids
            or link[0] >= link[1]
        ):
            raise ValueError("BLOCKED=V136_LINK_ENDPOINT")
        seen.add((link[0], link[1]))
    if len(seen) != len(links) or links != sorted(links):
        raise ValueError("BLOCKED=V136_NONCANONICAL_LINKS")
    if payload_bytes != json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
    ).encode("utf-8"):
        raise ValueError("BLOCKED=V136_NONCANONICAL_BYTES")
    try:
        Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(key.pub_hex)
        ).verify(signature, payload_bytes)
    except InvalidSignature as exc:
        raise PermissionError("BLOCKED=V136_SIGNATURE_INVALID") from exc
    return {
        "schema": SCHEMA,
        "fixture_signature_valid": True,
        "fixture_key_active_at_caller_epoch": True,
        "fixture_key_not_revoked_at_caller_epoch": True,
        "syntactic_actor_separation": structural["syntactically_distinct_actors"],
        "verified_fixture_link_count": len(links),
        "production_trust_anchor_verified": False,
        "trusted_revocation_registry_verified": False,
        "server_clock_attested": False,
        "production_directory_identity_verified": False,
        "natural_person_independence_verified": False,
        "oidc_request_authenticated": False,
        "live_rbac_and_supervisor_approval_verified": False,
        "allow_ledger_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "database_writes": 0,
        "decision": DENIAL,
    }
