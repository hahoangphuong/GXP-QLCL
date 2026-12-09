"""V131 in-memory canonical four-actor + RBAC inspection, never authorizes writes.

TEST-ONLY: accepts UNTRUSTED candidates, does NOT authenticate OIDC or assert
human independence. The in-memory SQLite-only guard prevents invoking this
probe on rehearsal/production. No ledger/StorageBinding modifications.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRolePermission,
)
from tools.legacy_reconciliation_v129_untrusted_separation import (
    UntrustedDuties, ROLES, assess_untrusted_separation,
)

SCHEMA = "gxp-legacy-v131-memory-only-four-actor-db-probe/v1"
REQUIRED_PERMISSIONS = (
    "legacy_reconciliation.intake_submit",
    "legacy_reconciliation.evidence_review",
    "legacy_reconciliation.supervisory_approval",
    "legacy_reconciliation.source_verify",
)


def inspect_untrusted_four_actor_db(
    session: Session, *, duties: UntrustedDuties,
) -> dict:
    """Compare syntactic claims to synthetic canonical rows and *current* grants.

    The candidate identities, attributes and role assignments are all supplied
    by a caller. Matching SQL rows/grants still cannot verify the caller's JWT,
    independent personhood, supervisory authority or documentary evidence.
    """
    if type(session) is not Session:
        raise ValueError("BLOCKED=V131_SESSION_TYPE")
    if session.new or session.dirty or session.deleted:
        raise ValueError("BLOCKED=V131_PENDING_SESSION_CHANGES")
    engine = session.get_bind()
    if (
        engine.dialect.name != "sqlite"
        or getattr(engine.url, "database", None) != ":memory:"
    ):
        raise PermissionError("BLOCKED=V131_MEMORY_DATABASE_ONLY")

    structural = assess_untrusted_separation(duties)
    mapped = []
    grants = []
    with session.no_autoflush:
        for role, required in zip(ROLES, REQUIRED_PERMISSIONS):
            candidate = getattr(duties, role)
            users = session.scalars(
                select(AppUser).where(
                    AppUser.external_subject == candidate.external_subject.strip(),
                    AppUser.is_active.is_(True),
                ).execution_options(populate_existing=True)
            ).all()
            matched = (
                len(users) == 1
                and users[0].id == candidate.actor_user_id
                and isinstance(users[0].external_email, str)
                and users[0].external_email.strip().casefold()
                    == candidate.email.strip().casefold()
            )
            mapped.append(matched)
            if not matched:
                grants.append(False)
                continue
            actual = session.scalars(
                select(RbacPermission.permission_code)
                .join(
                    RbacRolePermission,
                    RbacRolePermission.rbac_permission_id == RbacPermission.id,
                )
                .join(
                    AppUserRole,
                    AppUserRole.rbac_role_id == RbacRolePermission.rbac_role_id,
                )
                .where(
                    AppUserRole.app_user_id == users[0].id,
                    RbacPermission.permission_code == required,
                )
            ).all()
            grants.append(bool(actual))
    return {
        "schema": SCHEMA,
        "syntactically_distinct_claimed_actors": structural[
            "syntactically_distinct_actors"
        ],
        "matched_canonical_actor_rows": sum(mapped),
        "observed_exact_role_grants": sum(grants),
        "all_four_actor_rows_match": all(mapped),
        "all_four_requested_grants_exist": all(grants),
        "source_document_verified": False,
        "trusted_oidc_request_verified": False,
        "actual_human_independence_verified": False,
        "independent_supervisory_approval_verified": False,
        "case_site_lineage_verified": False,
        "authorized_ledger_writes": 0,
        "authorized_storage_binding_writes": 0,
        "allow_write": False,
    }
