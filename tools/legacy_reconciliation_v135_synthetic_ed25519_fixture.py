"""V135 isolated synthetic Ed25519 receipt verifier, NO operational trust.

An embedded PUBLIC test key only validates test fixture bytes. Its private
seed is public in test sources. Never use this verifier with a real directory,
for user authentication, approvals, ledger, migrations, or StorageBinding.
"""
from __future__ import annotations

import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ROLES, UntrustedDuties, assess_untrusted_separation,
)

SCHEMA = "gxp-legacy-v135-synthetic-ed25519-fixture-validation/v1"
DENIAL = "DENY_FIXTURE_SIGNATURE_NOT_REAL_DIRECTORY_AUTHORITY"
# Generated from the PUBLIC fixture seed 00..1f in tests; NOT an operational key.
FIXTURE_PUBLIC_KEY_HEX = "03a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8"
FIXTURE_ISSUER = "v135.fixture.invalid"
FIXTURE_AUDIENCE = "legacy-review-fixture-only"
FIXTURE_KEY_ID = "synthetic-ed25519-v135"
FIXTURE_CLOCK_EPOCH = 1750000000
REQUIRED_FIELDS = frozenset(("iss", "aud", "kid", "iat", "exp", "links"))


def _reject_duplicates(pairs: list[tuple[str, object]]) -> dict:
    output: dict = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("BLOCKED=V135_DUPLICATE_JSON_KEY")
        output[key] = value
    return output


def verify_synthetic_fixture_receipt(
    duties: UntrustedDuties, *, signed_bytes: bytes, signature: bytes,
) -> dict:
    """Check real Ed25519 signature and canonical bytes against TEST key only.

    No caller-supplied issuer, key material, clock, or validator is accepted.
    The pinned public key is a *publicly reproducible fixture*, so passing this
    function does NOT establish a trusted issuer or independent personhood.
    """
    structural = assess_untrusted_separation(duties)
    if (
        type(signed_bytes) is not bytes or len(signed_bytes) > 4096
        or not signed_bytes or type(signature) is not bytes or len(signature) != 64
    ):
        raise ValueError("BLOCKED=V135_BYTES_SHAPE")
    try:
        payload = json.loads(
            signed_bytes.decode("utf-8"),
            object_pairs_hook=_reject_duplicates,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("BLOCKED=V135_INVALID_JSON") from exc
    if type(payload) is not dict or set(payload) != REQUIRED_FIELDS:
        raise ValueError("BLOCKED=V135_FIELD_SET")
    if (
        payload["iss"] != FIXTURE_ISSUER
        or payload["aud"] != FIXTURE_AUDIENCE
        or payload["kid"] != FIXTURE_KEY_ID
    ):
        raise ValueError("BLOCKED=V135_PINNED_FIXTURE_CONTEXT")
    if (
        type(payload["iat"]) is not int or type(payload["exp"]) is not int
        or not payload["iat"] <= FIXTURE_CLOCK_EPOCH < payload["exp"]
        or payload["exp"] - payload["iat"] > 86400
    ):
        raise ValueError("BLOCKED=V135_FIXTURE_TIME_WINDOW")
    ids = {getattr(duties, r).actor_user_id for r in ROLES}
    edges = payload["links"]
    if type(edges) is not list or len(edges) > 6:
        raise ValueError("BLOCKED=V135_LINKS_SHAPE")
    seen: set[tuple[str, str]] = set()
    for edge in edges:
        if (
            type(edge) is not list or len(edge) != 2
            or type(edge[0]) is not str or type(edge[1]) is not str
            or edge[0] not in ids or edge[1] not in ids or edge[0] >= edge[1]
        ):
            raise ValueError("BLOCKED=V135_LINK_ENDPOINT")
        seen.add((edge[0], edge[1]))
    if len(seen) != len(edges) or edges != sorted(edges):
        raise ValueError("BLOCKED=V135_NON_CANONICAL_LINKS")
    canonical = json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    if canonical != signed_bytes:
        raise ValueError("BLOCKED=V135_NON_CANONICAL_BYTES")
    try:
        Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(FIXTURE_PUBLIC_KEY_HEX)
        ).verify(signature, signed_bytes)
    except InvalidSignature as exc:
        raise PermissionError("BLOCKED=V135_FIXTURE_SIGNATURE_INVALID") from exc
    return {
        "schema": SCHEMA,
        "valid_signature_under_public_test_fixture_key": True,
        "fixture_bytes_canonical": True,
        "fixture_clock_window_valid": True,
        "link_count_in_signed_fixture": len(edges),
        "four_actor_claims_structurally_distinct": structural[
            "syntactically_distinct_actors"
        ],
        "real_directory_key_trusted": False,
        "trusted_issuer_established": False,
        "real_directory_revocation_verified": False,
        "real_time_freshness_verified": False,
        "natural_person_independence_verified": False,
        "oidc_request_authenticated": False,
        "current_canonical_rbac_verified": False,
        "source_document_custody_verified": False,
        "allow_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "database_writes": 0,
        "decision": DENIAL,
    }
