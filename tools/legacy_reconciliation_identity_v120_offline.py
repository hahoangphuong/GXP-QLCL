"""V120 offline authenticated-principal boundary, NOT an authentication adapter.

No API, no OIDC verification, no RBAC grants, no database access. This module
documents precisely what a future independently authenticated service must
supply, and makes caller-supplied claims insufficient to authorize writes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, DraftEvidenceCommand, DraftReviewEventCommand,
    validate_draft,
)

SCHEMA: Final = "gxp-legacy-v120-identity-boundary-design/v1"
PERMISSION_EVIDENCE_REVIEW: Final = "legacy_reconciliation.evidence_review"
PERMISSION_SUPERVISORY: Final = "legacy_reconciliation.supervisory_approval"
DENIAL: Final = "DENY_NO_TRUSTED_AUTHENTICATION_AND_RBAC_BINDING"


@dataclass(frozen=True, slots=True)
class ClaimedOidcContext:
    """Entirely untrusted data; even strings matching real tokens are claims."""
    issuer: str
    subject: str
    audience: str
    token: str
    email: str = ""
    claimed_role: str = ""
    claimed_permission: str = ""


@dataclass(frozen=True, slots=True)
class CandidateBinding:
    """A design fixture, not trusted server-side verification output."""
    subject: str
    actor_user_id: str
    permission: str
    verifier_label: str
    session_id: str
    trust_anchor_attested: bool = False


def evaluate_claimed_principal(
    command: DraftIntakeCommand | DraftEvidenceCommand | DraftReviewEventCommand,
    oidc: ClaimedOidcContext,
    binding: CandidateBinding | None = None,
    requested_operation: str = "INSERT_REVIEW_EVENT",
) -> dict:
    """A positive authorization path intentionally does not exist.

    Real OIDC requires verifying signature, issuer, audience, expiry,
    nonce/session and key rotation with trusted keys; checking the issuer
    string supplied by the caller is *not* authentication.
    """
    validate_draft(command)
    if type(oidc) is not ClaimedOidcContext:
        raise ValueError("BLOCKED=V120_CONTEXT_SHAPE")
    if binding is not None and type(binding) is not CandidateBinding:
        raise ValueError("BLOCKED=V120_BINDING_SHAPE")
    if type(requested_operation) is not str or not requested_operation:
        raise ValueError("BLOCKED=V120_OPERATION_SHAPE")
    return {
        "schema": SCHEMA,
        "decision": DENIAL,
        "issuer_signature_verified": False,
        "audience_verified": False,
        "token_expiry_verified": False,
        "nonce_session_verified": False,
        "actor_bound_to_trusted_user": False,
        "server_permission_looked_up": False,
        "separate_supervisor_verified": False,
        "source_document_verified": False,
        "postgres_transaction_reserved": False,
        "allow_ledger_write": False,
        "allow_storage_binding_write": False,
        "sql_writes": 0,
        "api_routes_created": 0,
        "permission_grants_created": 0,
    }


def required_trusted_inputs() -> tuple[str, ...]:
    """Design checklist only; exposing none of these as an API."""
    return (
        "verifier-controlled issuer allowlist and public signing keys",
        "cryptographic JWT signature and algorithm verification",
        "expected audience and nonce/session binding",
        "server-clock expiry and not-before validation",
        "server-side subject-to-app_user mapping",
        "fresh permission lookup with separately created grants",
        "independent evidence provenance and Case/Site lineage checks",
        "durable transaction-scoped idempotency and event sequence",
        "separately authenticated supervisory approval",
    )
