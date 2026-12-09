"""V135: 100 cryptographically real, synthetic test-only denial cases."""
from __future__ import annotations

from itertools import combinations, product
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties,
)
from tools.legacy_reconciliation_v135_synthetic_ed25519_fixture import (
    DENIAL, FIXTURE_AUDIENCE, FIXTURE_CLOCK_EPOCH, FIXTURE_ISSUER,
    FIXTURE_KEY_ID, verify_synthetic_fixture_receipt,
)

SEED = bytes(range(32))  # PUBLIC synthetic fixture seed: NEVER use in real signing
KEY = Ed25519PrivateKey.from_private_bytes(SEED)
IDS = (
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
)
PAIRS = tuple(combinations(IDS, 2))


def duties():
    return UntrustedDuties(*(ClaimedActor(
        actor_user_id=IDS[i], external_subject=f"v135-subject-{i}",
        email=f"v135-{i}@example.invalid", verified_claim=True,
    ) for i in range(4)),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


def payload(mask=0):
    return dict(
        iss=FIXTURE_ISSUER, aud=FIXTURE_AUDIENCE, kid=FIXTURE_KEY_ID,
        iat=FIXTURE_CLOCK_EPOCH-100, exp=FIXTURE_CLOCK_EPOCH+100,
        links=[list(pair) for i,pair in enumerate(PAIRS) if mask & (1<<i)],
    )


def sign(data):
    raw=json.dumps(
        data, ensure_ascii=True,sort_keys=True,separators=(",",":"),
    ).encode("utf-8")
    return raw, KEY.sign(raw)


def evaluate(raw,signature):
    return verify_synthetic_fixture_receipt(
        duties(),signed_bytes=raw,signature=signature,
    )


def deny(r):
    assert r["decision"]==DENIAL
    assert r["valid_signature_under_public_test_fixture_key"] is True
    for key in (
        "real_directory_key_trusted","trusted_issuer_established",
        "real_directory_revocation_verified","real_time_freshness_verified",
        "natural_person_independence_verified","oidc_request_authenticated",
        "current_canonical_rbac_verified","source_document_custody_verified",
        "allow_write","allow_approval","allow_storage_binding_write",
    ):
        assert r[key] is False
    assert r["database_writes"]==0
    assert "example.invalid" not in str(r)
    assert all(id_ not in str(r) for id_ in IDS)


@pytest.mark.parametrize("mask",range(64))
def test_v135_all_64_signed_link_graphs_are_only_fixture_verified(mask):
    raw, sig = sign(payload(mask))
    result=evaluate(raw,sig)
    assert result["link_count_in_signed_fixture"]==mask.bit_count()
    deny(result)


@pytest.mark.parametrize("field",("iss","aud","kid","iat","exp","links"))
@pytest.mark.parametrize("mutate",("signed","stale"))
def test_v135_12_tampered_fields_never_authorize(field,mutate):
    original=payload()
    raw, sig=sign(original)
    changed=dict(original)
    if field=="links":
        changed[field]=[list(PAIRS[0])]
    elif field in ("iat","exp"):
        changed[field]=original[field]+(1 if mutate=="signed" else 2)
    else:
        changed[field]=original[field]+"-forged"
    changed_raw=json.dumps(
        changed,sort_keys=True,separators=(",",":"),
    ).encode("utf-8")
    with pytest.raises((PermissionError,ValueError)):
        evaluate(changed_raw,sig)


@pytest.mark.parametrize("mod",list(range(8)))
def test_v135_eight_signature_byte_corruptions_rejected(mod):
    raw,sig=sign(payload())
    modified=bytearray(sig)
    modified[mod]^=0x80
    with pytest.raises(PermissionError,match="BLOCKED=V135_FIXTURE_SIGNATURE_INVALID"):
        evaluate(raw,bytes(modified))


@pytest.mark.parametrize("issued,expires",(
    (0,0),(0,FIXTURE_CLOCK_EPOCH+1),
    (FIXTURE_CLOCK_EPOCH+1,FIXTURE_CLOCK_EPOCH+2),
    (FIXTURE_CLOCK_EPOCH-1,FIXTURE_CLOCK_EPOCH),
    (FIXTURE_CLOCK_EPOCH,FIXTURE_CLOCK_EPOCH+1),
    (FIXTURE_CLOCK_EPOCH-86401,FIXTURE_CLOCK_EPOCH+1),
    (FIXTURE_CLOCK_EPOCH-100,FIXTURE_CLOCK_EPOCH+100),
    (FIXTURE_CLOCK_EPOCH-1,FIXTURE_CLOCK_EPOCH+1),
))
def test_v135_eight_signed_fixture_clock_window_cases(issued,expires):
    data=payload()
    data.update(iat=issued,exp=expires)
    raw,sig=sign(data)
    accepted=issued<=FIXTURE_CLOCK_EPOCH<expires and (expires-issued)<=86400
    if accepted:
        deny(evaluate(raw,sig))
    else:
        with pytest.raises(ValueError,match="BLOCKED=V135_FIXTURE_TIME_WINDOW"):
            evaluate(raw,sig)


@pytest.mark.parametrize("mutator",(
    lambda p: dict(p,links=[[IDS[1],IDS[0]]]),
    lambda p: dict(p,links=[[IDS[0],IDS[0]]]),
    lambda p: dict(p,links=[[IDS[0],"other-user"]]),
    lambda p: dict(p,links=[[IDS[0],IDS[1]],[IDS[0],IDS[1]]]),
    lambda p: dict(p,links=[[IDS[0],IDS[2]],[IDS[0],IDS[1]]]),
    lambda p: dict(p,links="not-a-list"),
    lambda p: dict(p,links=[[IDS[0],IDS[1],IDS[2]]]),
    lambda p: dict(p,links=[[]]),
))
def test_v135_eight_malformed_signed_links_rejected(mutator):
    raw,sig=sign(mutator(payload()))
    with pytest.raises(ValueError,match=r"BLOCKED=V135_(?:LINK|NON_CANONICAL_LINKS)"):
        evaluate(raw,sig)
