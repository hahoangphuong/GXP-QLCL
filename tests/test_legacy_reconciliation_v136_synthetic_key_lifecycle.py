"""V136: 104 test-only rotation, early revocation and forged provenance cases."""
from __future__ import annotations

from itertools import combinations, product
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties,
)
from tools.legacy_reconciliation_v136_synthetic_key_lifecycle import (
    DENIAL, FIXTURE_AUDIENCE, FIXTURE_ISSUER, FIXTURE_SWITCH,
    inspect_synthetic_key_lifecycle,
)

IDS = (
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
)
EDGES = tuple(combinations(IDS, 2))
TEST_KEYS = {
    "v136-old": Ed25519PrivateKey.from_private_bytes(bytes(range(32, 64))),
    "v136-rotated": Ed25519PrivateKey.from_private_bytes(bytes(range(64, 96))),
}
NOW = FIXTURE_SWITCH + 100


def duties():
    return UntrustedDuties(*(ClaimedActor(
        actor_user_id=IDS[i], external_subject=f"fixture-v136-subject-{i}",
        email=f"fixture-v136-{i}@example.invalid", verified_claim=True,
    ) for i in range(4)),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


def payload(*, kid="v136-rotated", mask=0, now=NOW):
    return dict(
        iss=FIXTURE_ISSUER, aud=FIXTURE_AUDIENCE, kid=kid,
        iat=now-50, exp=now+50,
        links=[list(edge) for bit,edge in enumerate(EDGES) if mask & (1 << bit)],
    )


def sign(value, *, signer=None):
    encoded=json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
    ).encode("utf-8")
    key=TEST_KEYS[signer or value["kid"]]
    return encoded,key.sign(encoded)


def assess(value, *, signer=None, now=NOW):
    raw,sig=sign(value,signer=signer)
    return inspect_synthetic_key_lifecycle(
        duties(),payload_bytes=raw,signature=sig,fixture_epoch=now,
    )


def assert_deny(report):
    assert report["decision"]==DENIAL
    assert report["fixture_signature_valid"] is True
    for name in (
        "production_trust_anchor_verified",
        "trusted_revocation_registry_verified",
        "server_clock_attested",
        "production_directory_identity_verified",
        "natural_person_independence_verified",
        "oidc_request_authenticated",
        "live_rbac_and_supervisor_approval_verified",
        "allow_ledger_write", "allow_approval", "allow_storage_binding_write",
    ):
        assert report[name] is False
    assert report["database_writes"]==0
    assert "example.invalid" not in str(report)
    assert all(id_ not in str(report) for id_ in IDS)


@pytest.mark.parametrize("mask",range(64))
def test_v136_all_64_post_rotation_signed_link_graphs_still_deny(mask):
    result=assess(payload(mask=mask))
    assert result["verified_fixture_link_count"]==mask.bit_count()
    assert_deny(result)


@pytest.mark.parametrize("kid,epoch,ok",[
    ("v136-old",FIXTURE_SWITCH-7210,False),
    ("v136-old",FIXTURE_SWITCH-7200,True),
    ("v136-old",FIXTURE_SWITCH-3600,True),
    ("v136-old",FIXTURE_SWITCH-121,True),
    ("v136-old",FIXTURE_SWITCH-120,False),
    ("v136-old",FIXTURE_SWITCH-119,False),
    ("v136-old",FIXTURE_SWITCH-1,False),
    ("v136-old",FIXTURE_SWITCH+1,False),
    ("v136-rotated",FIXTURE_SWITCH-301,False),
    ("v136-rotated",FIXTURE_SWITCH-300,True),
    ("v136-rotated",FIXTURE_SWITCH-1,True),
    ("v136-rotated",FIXTURE_SWITCH,True),
    ("v136-rotated",FIXTURE_SWITCH+1,True),
    ("v136-rotated",FIXTURE_SWITCH+7199,True),
    ("v136-rotated",FIXTURE_SWITCH+7200,False),
    ("v136-rotated",FIXTURE_SWITCH+7201,False),
])
def test_v136_sixteen_key_lifecycle_transitions(kid,epoch,ok):
    value=payload(kid=kid,now=epoch)
    if ok:
        assert_deny(assess(value,now=epoch))
    else:
        with pytest.raises(PermissionError,
                           match="BLOCKED=V136_FIXTURE_KEY_RETIRED_OR_REVOKED"):
            assess(value,now=epoch)


@pytest.mark.parametrize("field,change",[
    ("iss","other-issuer"),
    ("aud","other-audience"),
    ("kid","v136-old"),
    ("iat",NOW+1),
    ("exp",NOW),
    ("links",[[IDS[0],IDS[2]]]),
    ("links",[[IDS[0],IDS[0]]]),
    ("links",[]),
])
def test_v136_eight_signed_payload_mutations_never_inherit_signature(field,change):
    original=payload(mask=1)
    raw,sig=sign(original)
    modified=dict(original,**{field:change})
    changed=json.dumps(
        modified,sort_keys=True,separators=(",",":"),
    ).encode("utf-8")
    with pytest.raises((ValueError,PermissionError)):
        inspect_synthetic_key_lifecycle(
            duties(),payload_bytes=changed,signature=sig,fixture_epoch=NOW,
        )


@pytest.mark.parametrize("issued,expires",[
    (NOW+1,NOW+2),
    (NOW-50,NOW),
    (NOW-3601,NOW+1),
    (NOW-5000,NOW-1),
    (NOW,NOW+1),
    (NOW-1,NOW+1),
    (NOW-3600,NOW),
    (NOW-3599,NOW+1),
])
def test_v136_eight_receipt_age_boundaries(issued,expires):
    p=payload()
    p["iat"]=issued
    p["exp"]=expires
    ok=issued<=NOW<expires and 0<expires-issued<=3600
    if ok:
        assert_deny(assess(p))
    else:
        with pytest.raises(PermissionError,match="BLOCKED=V136_FIXTURE_RECEIPT_STALE"):
            assess(p)


@pytest.mark.parametrize("case",range(8))
def test_v136_eight_wrong_key_or_signature_formats_fail_closed(case):
    p=payload()
    if case<4:
        raw,sig=sign(p,signer="v136-old")
        if case:
            sig=bytearray(sig)
            sig[case-1]^=0x40
            sig=bytes(sig)
        with pytest.raises(PermissionError,match="BLOCKED=V136_SIGNATURE_INVALID"):
            inspect_synthetic_key_lifecycle(
                duties(),payload_bytes=raw,signature=sig,fixture_epoch=NOW,
            )
    else:
        raw,sig=sign(p)
        bad=(b"",sig[:-1],"nonbytes",None)[case-4]
        with pytest.raises(ValueError,match="BLOCKED=V136_INPUT_SHAPE"):
            inspect_synthetic_key_lifecycle(
                duties(),payload_bytes=raw,signature=bad,fixture_epoch=NOW,
            )
