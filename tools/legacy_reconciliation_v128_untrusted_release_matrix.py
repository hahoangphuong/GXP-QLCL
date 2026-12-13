"""V128 offline release-admission matrix for legacy evidence review.

No application service uses this object, no OIDC verifier is implemented, and
all provided facts are caller-asserted. The result is *always* deny, including
when every claimed prerequisite is True. A real, independent verifier chain
must never be replaced by caller-attested success flags.

No SQL/HTTP/NAS, no database grants, no StorageBinding writes, no approval.
"""
from __future__ import annotations

from dataclasses import dataclass

from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, DraftEvidenceCommand, DraftReviewEventCommand,
    fingerprint_draft, validate_draft,
)

SCHEMA = "gxp-legacy-v128-untrusted-release-admission-matrix/v1"
DECISION = "DENY_NO_SERVER_VERIFIED_INDEPENDENT_RELEASE_CHAIN"
PREREQUISITE_KEYS = (
    "server_oidc_signature_and_session_verified",
    "canonical_subject_and_explicit_current_grant_verified",
    "original_document_bytes_and_source_provenance_verified",
    "case_site_lineage_verified_against_frozen_snapshot",
    "independent_supervisor_and_conflict_of_interest_verified",
    "durable_actor_scoped_idempotency_and_ledger_sequence_verified",
)
ALL_OPERATIONS = frozenset((
    "INSERT_REVIEW", "INSERT_EVIDENCE", "INSERT_REVIEW_EVENT",
    "APPROVE", "MIGRATE", "CREATE_STORAGE_BINDING", "ALTER_OWNER",
))


@dataclass(frozen=True, slots=True)
class UntrustedReleaseClaims:
    """Claims supplied by the same side as the request, NOT verifications."""
    server_oidc_signature_and_session_verified: bool = False
    canonical_subject_and_explicit_current_grant_verified: bool = False
    original_document_bytes_and_source_provenance_verified: bool = False
    case_site_lineage_verified_against_frozen_snapshot: bool = False
    independent_supervisor_and_conflict_of_interest_verified: bool = False
    durable_actor_scoped_idempotency_and_ledger_sequence_verified: bool = False


def evaluate_untrusted_release(
    command: DraftIntakeCommand | DraftEvidenceCommand | DraftReviewEventCommand,
    claims: UntrustedReleaseClaims,
    *,
    operation: str = "INSERT_REVIEW_EVENT",
) -> dict:
    """Render a redacted diagnostic of missing *claims*, not an authorization.

    Valid syntax and even an all-True claim vector do not convey server-side
    authentication or a trusted supervisor. The output contains no raw user
    identity, token, case/site, source path, or evidence content.
    """
    validated = validate_draft(command)
    if type(claims) is not UntrustedReleaseClaims:
        raise ValueError("BLOCKED=V128_CLAIMS_TYPE")
    if type(operation) is not str or operation not in ALL_OPERATIONS:
        raise ValueError("BLOCKED=V128_OPERATION_UNKNOWN")

    missing = tuple(
        name for name in PREREQUISITE_KEYS if getattr(claims, name) is not True
    )
    # Never forward the untrusted digest as an authenticated content hash;
    # only the fact that the caller supplied syntactically valid input.
    return {
        "schema": SCHEMA,
        "command_kind": validated["command_kind"],
        "operation_class_known": True,
        "supplied_claim_count": len(PREREQUISITE_KEYS) - len(missing),
        "missing_claimed_prerequisites": missing,
        "server_verified_provenance": False,
        "reviewer_supervisor_independence_proven": False,
        "immutable_source_document_verified": False,
        "business_case_site_owner_verified": False,
        "trusted_idempotency_reservation_committed": False,
        "source_snapshot_reconciled": False,
        "approval_authority_granted": False,
        "schema_migration_approved": False,
        "authorization_to_write": False,
        "database_writes": 0,
        "storage_binding_writes": 0,
        "api_endpoints_created": 0,
        "decision": DECISION,
    }


def frozen_safety_contract() -> dict:
    """A no-write contract for future designs, not a readiness certificate."""
    return {
        "schema": SCHEMA,
        "prerequisites": PREREQUISITE_KEYS,
        "request_attestations_are_authoritative": False,
        "all_claims_true_is_sufficient": False,
        "independent_supervisor_service_live": False,
        "trusted_source_verifier_live": False,
        "authenticated_writer_live": False,
        "storage_binding_mutation_allowed": False,
        "release_approved": False,
    }
