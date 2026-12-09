"""V134 offline source-attestation receipt SHAPE, never source verification.

Issuer, key ID, digest, signature, time, checks and linked account IDs are
caller-controlled claims. There is no trusted key store, signature verifier,
revocation source, directory connector, clock or application writer here.
No DB / API / filesystem / NAS / StorageBinding operations.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from tools.legacy_reconciliation_v129_untrusted_separation import (
    UntrustedDuties,
)
from tools.legacy_reconciliation_v133_account_link_graph import (
    ClaimedAccountLink, inspect_untrusted_account_links,
)

SCHEMA = "gxp-legacy-v134-untrusted-source-attestation-receipt/v1"
DENIAL = "DENY_NO_TRUSTED_DIRECTORY_SIGNATURE_AND_PERSONHOOD_PROOF"
HEX_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
SAFE_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
SAFE_SIGNATURE_LABEL = re.compile(r"[A-Za-z0-9_-]{32,2048}\Z")


@dataclass(frozen=True, slots=True)
class UntrustedDirectoryReceipt:
    issuer_claim: str
    audience_claim: str
    signing_key_id_claim: str
    payload_sha256_claim: str
    signature_claim: str
    issued_at_epoch_claim: int
    expires_at_epoch_claim: int
    signature_checked_claim: bool = False
    issuer_checked_claim: bool = False
    key_not_revoked_claim: bool = False
    same_person_link_checked_claim: bool = False


def inspect_untrusted_directory_receipt(
    duties: UntrustedDuties,
    links: tuple[ClaimedAccountLink, ...],
    receipt: UntrustedDirectoryReceipt,
) -> dict:
    """Inspect syntax and link graph only; no true signature or identity check.

    Even a structurally complete 'signed' record with every flag true is
    not trusted evidence. This function must never be used for positive
    acceptance or release admission.
    """
    if type(receipt) is not UntrustedDirectoryReceipt:
        raise ValueError("BLOCKED=V134_RECEIPT_TYPE")
    for field in ("issuer_claim","audience_claim","signing_key_id_claim"):
        value=getattr(receipt,field)
        if type(value) is not str or SAFE_LABEL.fullmatch(value) is None:
            raise ValueError("BLOCKED=V134_SOURCE_IDENTIFIER_SHAPE")
    if (
        type(receipt.payload_sha256_claim) is not str
        or HEX_SHA256.fullmatch(receipt.payload_sha256_claim) is None
        or type(receipt.signature_claim) is not str
        or SAFE_SIGNATURE_LABEL.fullmatch(receipt.signature_claim) is None
    ):
        raise ValueError("BLOCKED=V134_UNVERIFIED_SIGNATURE_SHAPE")
    if (
        type(receipt.issued_at_epoch_claim) is not int
        or type(receipt.expires_at_epoch_claim) is not int
    ):
        raise ValueError("BLOCKED=V134_TIME_FIELD_TYPE")
    for field in (
        "signature_checked_claim","issuer_checked_claim",
        "key_not_revoked_claim","same_person_link_checked_claim",
    ):
        if type(getattr(receipt,field)) is not bool:
            raise ValueError("BLOCKED=V134_UNTRUSTED_FLAG_TYPE")
    graph=inspect_untrusted_account_links(duties,links)
    return {
        "schema": SCHEMA,
        "claim_format_valid": True,
        "claimed_time_window_ordered": (
            0 < receipt.issued_at_epoch_claim < receipt.expires_at_epoch_claim
        ),
        "caller_asserted_checks": sum((
            receipt.signature_checked_claim,receipt.issuer_checked_claim,
            receipt.key_not_revoked_claim,receipt.same_person_link_checked_claim,
        )),
        "claimed_possible_same_person_pairs": graph[
            "possible_same_person_role_pairs"
        ],
        "directory_key_trusted": False,
        "signature_cryptographically_verified": False,
        "issuer_audience_verified": False,
        "revocation_verified": False,
        "time_verified_against_trusted_clock": False,
        "payload_digest_verified_against_source_bytes": False,
        "same_person_relationship_verified": False,
        "independent_human_approver_verified": False,
        "allow_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "database_writes": 0,
        "authorized_storage_binding_writes": 0,
        "decision": DENIAL,
    }
