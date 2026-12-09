"""V119 isolated idempotency semantics for a future authenticated ledger writer.

Pure status classification ONLY. Real event persistence, principal verification,
authorization, business APIs, and live DB integration remain prohibited.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, DraftEvidenceCommand, DraftReviewEventCommand,
    fingerprint_draft, validate_draft,
)

HEX64=re.compile(r"[0-9a-f]{64}\Z")
IDEMPOTENCY_OUTCOMES=frozenset({
    "NEW_RESERVATION_ONLY", "IDENTICAL_REPLAY_NO_WRITE",
    "CONFLICT_DIFFERENT_PAYLOAD_DENIED",
})
SCHEMA="gxp-legacy-v119-disposable-idempotency-contract/v1"


@dataclass(frozen=True, slots=True)
class SyntheticDatabasePrincipal:
    """DB session actor in an isolated CI schema, NOT an authenticated user."""

    session_role: str
    synthetic: bool = True


def classify_reservation(*, trusted_session_role: str, stored_digest: str | None,
                         proposed_digest: str, caller_actor_claim: str) -> str:
    """The principal is supplied by a separately verified database session.

    This pure function cannot verify its own principal. Never substitute the
    caller's claimed UUID for a DB-authenticated actor identity.
    """
    if not isinstance(trusted_session_role, str) or not re.fullmatch(
        r"v119_actor_[0-9a-f]{12}", trusted_session_role
    ):
        raise ValueError("BLOCKED=V119_NO_TRUSTED_DISPOSABLE_SESSION_ROLE")
    if not isinstance(caller_actor_claim, str) or not caller_actor_claim:
        raise ValueError("BLOCKED=V119_ACTOR_CLAIM_SHAPE")
    if not isinstance(proposed_digest, str) or not HEX64.fullmatch(proposed_digest):
        raise ValueError("BLOCKED=V119_DIGEST_SHAPE")
    if stored_digest is None:
        return "NEW_RESERVATION_ONLY"
    if not isinstance(stored_digest, str) or not HEX64.fullmatch(stored_digest):
        raise ValueError("BLOCKED=V119_STORED_DIGEST_SHAPE")
    return ("IDENTICAL_REPLAY_NO_WRITE" if stored_digest == proposed_digest
            else "CONFLICT_DIFFERENT_PAYLOAD_DENIED")


def prepare_disposable_reservation(command: object, principal: SyntheticDatabasePrincipal) -> dict:
    """Never authorizes an event write or accepts claimed actor as authority."""
    if type(command) not in (DraftIntakeCommand, DraftEvidenceCommand,
                             DraftReviewEventCommand):
        raise ValueError("BLOCKED=V119_UNKNOWN_COMMAND")
    validated = validate_draft(command)
    if type(principal) is not SyntheticDatabasePrincipal or principal.synthetic is not True:
        raise ValueError("BLOCKED=V119_PRINCIPAL_NOT_SYNTHETIC")
    # A real trusted DB session MUST be checked separately on the DB connection.
    if not re.fullmatch(r"v119_actor_[0-9a-f]{12}", principal.session_role):
        raise ValueError("BLOCKED=V119_NO_TRUSTED_DISPOSABLE_SESSION_ROLE")
    return {
        "schema": SCHEMA,
        "command_kind": validated["command_kind"],
        "untrusted_payload_digest": fingerprint_draft(command),
        "db_actor_identity_verified": False,
        "end_user_identity_verified": False,
        "actual_rbac_verified": False,
        "approval_verified": False,
        "idempotency_lease_persisted": False,
        "authorization_to_write": False,
        "ledger_rows_written": 0,
        "storage_binding_rows_written": 0,
    }
