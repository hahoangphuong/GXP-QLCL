"""V134: 100 offline alleged-source receipt scenarios all remain deny-only."""
from __future__ import annotations

from dataclasses import replace
from itertools import combinations, product

import pytest

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor,UntrustedDuties,
)
from tools.legacy_reconciliation_v133_account_link_graph import (
    ClaimedAccountLink,
)
from tools.legacy_reconciliation_v134_untrusted_directory_receipt import (
    UntrustedDirectoryReceipt,DENIAL,inspect_untrusted_directory_receipt,
)

IDS=(
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
)
PAIRS=tuple(combinations(range(4),2))


def duties():
    return UntrustedDuties(*(ClaimedActor(
        actor_user_id=IDS[i],external_subject=f"fake-directory-{i}",
        email=f"account-{i}@example.invalid",verified_claim=True,
    ) for i in range(4)),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


def receipt():
    return UntrustedDirectoryReceipt(
        issuer_claim="directory.example.invalid",
        audience_claim="legacy-review",
        signing_key_id_claim="key-claimed",
        payload_sha256_claim="a"*64,
        signature_claim="b"*80,
        issued_at_epoch_claim=1700000000,
        expires_at_epoch_claim=1800000000,
        signature_checked_claim=True,
        issuer_checked_claim=True,
        key_not_revoked_claim=True,
        same_person_link_checked_claim=True,
    )


def links(mask):
    return tuple(ClaimedAccountLink(
        left_actor_user_id=IDS[i],
        right_actor_user_id=IDS[j],
        source_kind="DIRECTORY_IMPORT_HINT",
        claimed_verified=True,
    ) for bit,(i,j) in enumerate(PAIRS) if mask & (1<<bit))


def denied(report):
    assert report["decision"]==DENIAL
    for field in (
        "directory_key_trusted",
        "signature_cryptographically_verified",
        "issuer_audience_verified",
        "revocation_verified",
        "time_verified_against_trusted_clock",
        "payload_digest_verified_against_source_bytes",
        "same_person_relationship_verified",
        "independent_human_approver_verified",
        "allow_write",
        "allow_approval",
        "allow_storage_binding_write",
    ):
        assert report[field] is False
    assert report["database_writes"]==0
    assert report["authorized_storage_binding_writes"]==0
    assert all(user not in str(report) for user in IDS)
    assert "example.invalid" not in str(report)


@pytest.mark.parametrize("mask",range(64))
def test_v134_all_64_graph_forms_with_forged_signed_receipt_denied(mask):
    report=inspect_untrusted_directory_receipt(duties(),links(mask),receipt())
    assert report["claim_format_valid"] is True
    assert report["claimed_time_window_ordered"] is True
    assert report["caller_asserted_checks"]==4
    assert report["claimed_possible_same_person_pairs"]<=6
    denied(report)


@pytest.mark.parametrize("flags",list(product((False,True),repeat=4)))
def test_v134_all_16_claimed_verifier_flag_combinations_denied(flags):
    fields=("signature_checked_claim","issuer_checked_claim",
            "key_not_revoked_claim","same_person_link_checked_claim")
    fake=replace(receipt(),**dict(zip(fields,flags)))
    report=inspect_untrusted_directory_receipt(duties(),links(0),fake)
    assert report["caller_asserted_checks"]==sum(flags)
    denied(report)


@pytest.mark.parametrize("field,value,error",[
    ("issuer_claim","","SOURCE_IDENTIFIER_SHAPE"),
    ("issuer_claim","bad issuer","SOURCE_IDENTIFIER_SHAPE"),
    ("issuer_claim",None,"SOURCE_IDENTIFIER_SHAPE"),
    ("audience_claim","","SOURCE_IDENTIFIER_SHAPE"),
    ("audience_claim","x"*129,"SOURCE_IDENTIFIER_SHAPE"),
    ("signing_key_id_claim",123,"SOURCE_IDENTIFIER_SHAPE"),
    ("payload_sha256_claim","A"*64,"UNVERIFIED_SIGNATURE_SHAPE"),
    ("payload_sha256_claim","bad","UNVERIFIED_SIGNATURE_SHAPE"),
    ("signature_claim","","UNVERIFIED_SIGNATURE_SHAPE"),
    ("signature_claim","e"*31,"UNVERIFIED_SIGNATURE_SHAPE"),
    ("issued_at_epoch_claim",True,"TIME_FIELD_TYPE"),
    ("signature_checked_claim","true","UNTRUSTED_FLAG_TYPE"),
])
def test_v134_twelve_malformed_receipts_fail_closed(field,value,error):
    fake=replace(receipt(),**{field:value})
    with pytest.raises(ValueError,match="BLOCKED=V134_"+error):
        inspect_untrusted_directory_receipt(duties(),links(0),fake)


@pytest.mark.parametrize("issued,expires",[
    (0,0),(0,1800000000),(-1,10),(100,100),
    (101,100),(1800000000,1700000000),(1,2),(1700000000,1800000000),
])
def test_v134_eight_claimed_time_windows_are_not_a_trusted_clock(issued,expires):
    fake=replace(receipt(),
        issued_at_epoch_claim=issued,expires_at_epoch_claim=expires)
    report=inspect_untrusted_directory_receipt(duties(),links(0),fake)
    assert report["claimed_time_window_ordered"] is (0<issued<expires)
    denied(report)
