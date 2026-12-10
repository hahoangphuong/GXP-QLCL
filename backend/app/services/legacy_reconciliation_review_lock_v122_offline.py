"""V122 non-routed PostgreSQL-only locked *assessment* of candidate identity.

A forged AuthenticatedUser remains forgeable and can never authorize writes.
SELECT FOR UPDATE holds canonical subject, role-link and permission rows until
the *caller-owned* transaction commits/rolls back. No DML is issued here.
No API endpoint invokes this function and no role/permission is provisioned.
"""
from __future__ import annotations

import os

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.auth import AuthenticatedUser
from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRolePermission,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, DraftEvidenceCommand, DraftReviewEventCommand,
    validate_draft,
)

SCHEMA = "gxp-legacy-v122-pg-locking-assessment/v1"
REVIEW_PERMISSION = "legacy_reconciliation.evidence_review"
SUPERVISOR_PERMISSION = "legacy_reconciliation.supervisory_approval"


def inspect_locked_review_candidate(
    session: Session,
    *,
    candidate: AuthenticatedUser,
    command: DraftIntakeCommand | DraftEvidenceCommand | DraftReviewEventCommand,
) -> dict:
    """Read current DB grants while holding locks; ALWAYS deny business writes.

    This is not a trusted request dependency, OIDC token verifier or
    authorization check. No evidence lineage, real supervisor, or document
    authenticity is established by these reads.
    """
    if type(session) is not Session:
        raise ValueError("BLOCKED=V122_SESSION_TYPE")
    if session.new or session.dirty or session.deleted:
        raise ValueError("BLOCKED=V122_SESSION_HAS_PENDING_MUTATIONS")
    parsed = validate_draft(command)
    if (
        type(candidate) is not AuthenticatedUser
        or candidate.auth_mode != "google_oidc"
        or not isinstance(candidate.subject, str)
        or not candidate.subject.strip()
        or not isinstance(candidate.email, str)
        or not candidate.email.strip()
    ):
        raise PermissionError("BLOCKED=V122_UNVERIFIED_CONTEXT")
    if session.get_bind().dialect.name != "postgresql":
        raise ValueError("BLOCKED=V122_POSTGRES_REQUIRED")
    # This is a draft test-only locking probe. Do NOT run SELECT FOR UPDATE
    # against a rehearsal or live database, even if a caller imports this
    # module and supplies a syntactically plausible AuthenticatedUser.
    # Exact CI opt-in plus checked PostgreSQL database identity are mandatory.
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GXP_V122_DISPOSABLE_POSTGRES") != "1"
    ):
        raise PermissionError("BLOCKED=V126_DISPOSABLE_CI_ONLY")
    # Require a real externally owned transaction, rather than silently
    # auto-starting one that callers might close before using the assessment.
    if not session.in_transaction():
        raise ValueError("BLOCKED=V122_CALLER_TRANSACTION_REQUIRED")

    # current_database() is evaluated inside the already-owned transaction;
    # assert against the actual server, not a supplied SQLAlchemy URL string.
    if session.execute(text("SELECT current_database()")).scalar_one() != "gxp_qlcl_test":
        raise PermissionError("BLOCKED=V126_NOT_DISPOSABLE_DATABASE")

    subject = candidate.subject.strip()
    email = candidate.email.strip().lower()
    if len(subject) > 255 or len(email) > 255:
        raise PermissionError("BLOCKED=V122_IDENTITY_TOO_LONG")

    with session.no_autoflush:
        actor_rows = session.scalars(
            select(AppUser).where(
                AppUser.external_subject == subject,
                AppUser.is_active.is_(True),
            ).with_for_update(of=AppUser).execution_options(
                populate_existing=True
            )
        ).all()
        if len(actor_rows) != 1:
            raise PermissionError("BLOCKED=V122_SUBJECT_NOT_UNIQUE_ACTIVE")
        actor = actor_rows[0]
        if (
            not isinstance(actor.external_email, str)
            or actor.external_email.strip().lower() != email
        ):
            raise PermissionError("BLOCKED=V122_SUBJECT_EMAIL_MISMATCH")

        # Lock current actor role assignment rows. A revocation transaction
        # updating/deleting them must serialize with this assessment.
        memberships = session.scalars(
            select(AppUserRole.id).where(
                AppUserRole.app_user_id == actor.id
            ).with_for_update(of=AppUserRole)
        ).all()
        if not memberships:
            return _result(parsed["command_kind"], False, False, False, 0, 0)

        # Lock known permission catalog owners even when this actor has no
        # current grant. INSERT of a new role-permission FK referencing one of
        # these rows must then serialize with the assessment transaction.
        # Missing catalog rows cannot be locked; never infer authority from
        # that absence, and never claim serializability of arbitrary inserts.
        catalog_ids = session.scalars(
            select(RbacPermission.id).where(
                RbacPermission.permission_code.in_(
                    (REVIEW_PERMISSION, SUPERVISOR_PERMISSION)
                ),
            ).order_by(RbacPermission.id).with_for_update(of=RbacPermission)
        ).all()

        # Exact explicit grant tuples only; no request-side role/permission
        # strings, hardcoded admin defaults, or inherited role aliases.
        grant_rows = session.execute(
            select(
                RbacPermission.permission_code,
                RbacRolePermission.id,
                AppUserRole.id,
            )
            .join(
                RbacRolePermission,
                RbacRolePermission.rbac_permission_id == RbacPermission.id,
            )
            .join(
                AppUserRole,
                AppUserRole.rbac_role_id == RbacRolePermission.rbac_role_id,
            )
            .where(
                AppUserRole.app_user_id == actor.id,
                RbacPermission.permission_code.in_(
                    (REVIEW_PERMISSION, SUPERVISOR_PERMISSION)
                ),
            )
            .with_for_update(
                of=(AppUserRole, RbacRolePermission, RbacPermission)
            )
        ).all()
        grant_names = {row[0] for row in grant_rows}

    return _result(
        parsed["command_kind"],
        bool(memberships),
        REVIEW_PERMISSION in grant_names,
        SUPERVISOR_PERMISSION in grant_names,
        len(grant_rows),
        len(catalog_ids),
    )


def _result(kind: str, assigned_role: bool, review: bool, supervisor: bool,
            locked_grants: int, locked_catalog: int) -> dict:
    return {
        "schema": SCHEMA,
        "command_kind": kind,
        "candidate_active_subject_matched": True,
        "current_rbac_membership_present": assigned_role,
        "explicit_review_grant_observed": review,
        "explicit_supervisor_grant_observed": supervisor,
        "actor_row_locked_in_caller_transaction": True,
        "role_membership_rows_locked_in_caller_transaction": assigned_role,
        "permission_rows_locked_in_caller_transaction": locked_grants > 0,
        "explicit_grant_rows_observed": locked_grants,
        "known_permission_catalog_rows_locked": locked_catalog,
        "catalog_insertion_gap_still_possible": True,
        "jwt_signature_verified_by_this_service": False,
        "trusted_request_dependency_verified": False,
        "independent_approval_verified": False,
        "document_authenticity_verified": False,
        "case_site_lineage_verified": False,
        "authorized_ledger_writes": 0,
        "authorized_storage_binding_writes": 0,
        "allow_write": False,
    }
