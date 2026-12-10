"""V129 offline separation-of-duties *diagnostic*, never an authorization.

All principals and purported verifications supplied to this module are caller
claims. No token, database, source document or approval is inspected. Even
four syntactically distinct users remain DENIED without trusted independent
evidence. No API / SQL / NAS / StorageBinding or migration is available here.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

SCHEMA = "gxp-legacy-v129-untrusted-separation-of-duties/v1"
DENIAL = "DENY_UNTRUSTED_REVIEWER_SUPERVISOR_SOURCE_PROVENANCE"
ROLES = ("submitter", "reviewer", "supervisor", "source_verifier")


@dataclass(frozen=True, slots=True)
class ClaimedActor:
    actor_user_id: str
    external_subject: str
    email: str
    verified_claim: bool = False


@dataclass(frozen=True, slots=True)
class UntrustedDuties:
    submitter: ClaimedActor
    reviewer: ClaimedActor
    supervisor: ClaimedActor
    source_verifier: ClaimedActor
    original_document_verified_claim: bool = False
    case_site_lineage_verified_claim: bool = False
    independent_rbac_verified_claim: bool = False


def _uuid(value: str) -> bool:
    if type(value) is not str:
        return False
    try:
        return str(UUID(value)) == value and UUID(value).version == 4
    except (ValueError, AttributeError):
        return False


def _canonical(actor: ClaimedActor) -> tuple[str, str, str]:
    if type(actor) is not ClaimedActor:
        raise ValueError("BLOCKED=V129_ACTOR_NOT_CANONICAL")
    if (
        not _uuid(actor.actor_user_id)
        or type(actor.external_subject) is not str
        or not actor.external_subject.strip()
        or len(actor.external_subject) > 255
        or type(actor.email) is not str
        or not actor.email.strip()
        or len(actor.email) > 255
        or "@" not in actor.email
        or type(actor.verified_claim) is not bool
    ):
        raise ValueError("BLOCKED=V129_ACTOR_SHAPE")
    return (
        actor.actor_user_id,
        actor.external_subject.strip(),
        actor.email.strip().casefold(),
    )


def assess_untrusted_separation(duties: UntrustedDuties) -> dict:
    """Expose structural collisions only; report contains no actor PII.

    Subject equality is exact because the subject is a stable opaque identity,
    email equality is casefolded. Differing subjects with a shared user ID OR
    email are also suspicious. Absence of collisions never proves independence
    because all four identities could have been forged by one request.
    """
    if type(duties) is not UntrustedDuties:
        raise ValueError("BLOCKED=V129_DUTIES_TYPE")
    if any(
        type(getattr(duties, key)) is not bool for key in (
            "original_document_verified_claim",
            "case_site_lineage_verified_claim",
            "independent_rbac_verified_claim",
        )
    ):
        raise ValueError("BLOCKED=V129_TRUST_FLAGS_TYPE")
    actors = tuple(_canonical(getattr(duties, key)) for key in ROLES)
    id_collision = len({actor[0] for actor in actors}) < 4
    subject_collision = len({actor[1] for actor in actors}) < 4
    email_collision = len({actor[2] for actor in actors}) < 4
    structural_unique = not (id_collision or subject_collision or email_collision)
    return {
        "schema": SCHEMA,
        "role_count": 4,
        "claimed_user_id_collision": id_collision,
        "claimed_subject_collision": subject_collision,
        "claimed_email_collision": email_collision,
        "claimed_distinct_actor_count": len({actor[1] for actor in actors}),
        "syntactically_distinct_actors": structural_unique,
        "authenticated_principal_binding_verified": False,
        "current_rbac_verified": False,
        "source_custody_verified": False,
        "case_site_lineage_verified": False,
        "supervisor_independence_verified": False,
        "independent_source_verifier_verified": False,
        "oidc_token_verified": False,
        "allow_ledger_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "database_writes": 0,
        "reason": DENIAL,
    }
