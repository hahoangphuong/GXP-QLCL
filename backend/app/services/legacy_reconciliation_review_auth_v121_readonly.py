"""V121 non-routed, READ-ONLY candidate identity/permission assessment.

This module cannot authenticate Google OIDC: AuthenticatedUser is constructible
by application code. It MUST NOT be used to authorize any ledger write, grant,
migration, evidence verification, or StorageBinding mutation.
No API router references this module.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth import AuthenticatedUser
from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRolePermission,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, DraftEvidenceCommand, DraftReviewEventCommand,
    validate_draft,
)

SCHEMA = "gxp-legacy-v121-readonly-subject-permission-assessment/v1"
REVIEW_PERMISSION = "legacy_reconciliation.evidence_review"
SUPERVISOR_PERMISSION = "legacy_reconciliation.supervisory_approval"


def assess_candidate_review_identity(
    session: Session,
    *,
    candidate: AuthenticatedUser,
    command: DraftIntakeCommand | DraftEvidenceCommand | DraftReviewEventCommand,
) -> dict:
    """Inspect canonical AppUser subject and explicit DB grant with zero writes.

    This is a read-only design probe; even a successful database lookup is not
    token verification and never returns allow_write=True. No permission is
    inferred from role codes, user-supplied payloads or inherited defaults.
    """
    if session.new or session.dirty or session.deleted:
        raise ValueError("BLOCKED=V121_SESSION_HAS_PENDING_MUTATIONS")
    summary = validate_draft(command)
    if (
        type(candidate) is not AuthenticatedUser
        or candidate.auth_mode != "google_oidc"
        or not isinstance(candidate.subject, str)
        or not candidate.subject.strip()
        or not isinstance(candidate.email, str)
        or not candidate.email.strip()
    ):
        raise PermissionError("BLOCKED=V121_OIDC_CONTEXT_NOT_TRUSTED")
    subject = candidate.subject.strip()
    email = candidate.email.strip().lower()
    if len(subject) > 255 or len(email) > 255:
        raise PermissionError("BLOCKED=V121_IDENTITY_TOO_LONG")

    # Exact stable subject matching, never fallback to email.
    with session.no_autoflush:
        users = session.scalars(
            select(AppUser)
            .where(AppUser.external_subject == subject,
                   AppUser.is_active.is_(True))
            .execution_options(populate_existing=True)
        ).all()
        if len(users) != 1:
            raise PermissionError("BLOCKED=V121_SUBJECT_NOT_UNIQUE_ACTIVE")
        user = users[0]
        if (
            not isinstance(user.external_email, str)
            or user.external_email.strip().lower() != email
        ):
            raise PermissionError("BLOCKED=V121_SUBJECT_EMAIL_MISMATCH")

        # Only explicit canonical DB role/permission joins count as candidate
        # grants; request AuthenticatedUser.permissions and role_codes ignored.
        grants = set(session.scalars(
            select(RbacPermission.permission_code)
            .join(RbacRolePermission,
                  RbacRolePermission.rbac_permission_id == RbacPermission.id)
            .join(AppUserRole,
                  AppUserRole.rbac_role_id == RbacRolePermission.rbac_role_id)
            .where(
                AppUserRole.app_user_id == user.id,
                RbacPermission.permission_code.in_(
                    (REVIEW_PERMISSION, SUPERVISOR_PERMISSION)
                ),
            )
        ).all())

    return {
        "schema": SCHEMA,
        "draft_command_kind": summary["command_kind"],
        "canonical_subject_matched": True,
        "email_bound_to_subject": True,
        "explicit_review_grant_present": REVIEW_PERMISSION in grants,
        "explicit_supervisor_grant_present": SUPERVISOR_PERMISSION in grants,
        "oidc_token_verified_by_this_service": False,
        "trusted_session_provenance_attested": False,
        "independent_supervisory_approval_verified": False,
        "document_source_authenticated": False,
        "case_site_lineage_verified": False,
        "idempotency_transaction_committed": False,
        "authorized_ledger_writes": 0,
        "authorized_storage_binding_writes": 0,
        "allow_write": False,
    }
