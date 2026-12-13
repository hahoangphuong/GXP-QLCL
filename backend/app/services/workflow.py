from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import String, and_, cast, delete, func, inspect, or_, select
from sqlalchemy.orm import Session

from backend.app.audit_payload import normalize_and_redact_audit_payload
from backend.app.auth import AuthenticatedUser, require_permissions
from backend.app.db.enums import AuditActorType, CaseState, ChangeRequestState, InspectionEventType
from backend.app.db.models.phase1 import (
    AppUser,
    AuditEvent,
    BusinessEligibilityCertificate,
    BusinessEligibilityCertificateLink,
    BusinessEligibilityVersion,
    CapaCycle,
    Case,
    CaseCertificateNonissuanceDecision,
    CaseEvaluationScope,
    CaseEvaluationScopeBlock,
    CaseEvaluationScopeSelection,
    CaseEvaluationScopeUnkeyedEntry,
    CaseApplication,
    CaseAssessment,
    Certificate,
    CertificateScope,
    CertificateVersion,
    ChangeApproval,
    ChangeRequest,
    ChangeRequestAffectedArtifact,
    ChangeRequestDetail,
    ChangeRequestIssuedArtifact,
    Company,
    InspectionEvent,
    InspectionTeam,
    InspectionTeamMember,
    InspectionTeamParticipantCatalog,
    InspectorProfile,
    InspectionOutcome,
    InspectionPeriodSegment,
    InspectionPlan,
    InspectionDecision,
    QdKtPreparation,
    QdKtPreparationMember,
    InspectionApprovalSubmission,
    InspectionApprovalDocumentLink,
    Document,
    Person,
    ProductionLine,
    Site,
    EvaluationScopeTaxonomyNode,
    EvaluationScopeTaxonomyVersion,
)
from backend.app.domain.inspection_contracts import (
    InspectionContractViolation,
    validate_structured_team_member,
    validate_runtime_team_member,
    validate_unique_team_sort_orders,
    validate_time_requires_date,
    validate_ct_parent,
    validate_approval_completion,
    validate_approval_stage,
    next_approval_round,
)


ALLOWED_CASE_TRANSITIONS: dict[CaseState, set[CaseState]] = {
    CaseState.DRAFT: {CaseState.APPLICATION_RECEIVED, CaseState.CANCELLED},
    CaseState.APPLICATION_RECEIVED: {CaseState.UNDER_ASSESSMENT, CaseState.CANCELLED},
    CaseState.UNDER_ASSESSMENT: {CaseState.PLANNED, CaseState.CANCELLED},
    CaseState.PLANNED: {CaseState.DECISION_ISSUED, CaseState.CANCELLED},
    CaseState.DECISION_ISSUED: {CaseState.INSPECTION_IN_PROGRESS, CaseState.CANCELLED},
    CaseState.INSPECTION_IN_PROGRESS: {CaseState.INSPECTION_COMPLETED, CaseState.CANCELLED},
    CaseState.INSPECTION_COMPLETED: {CaseState.AWAITING_CERTIFICATE_DECISION, CaseState.CANCELLED},
    CaseState.AWAITING_CERTIFICATE_DECISION: {CaseState.CERTIFIED, CaseState.CANCELLED},
    CaseState.CERTIFIED: {CaseState.CLOSED},
    CaseState.CLOSED: set(),
    CaseState.CANCELLED: set(),
}


CAPA_BLOCKING_STATUSES = {"requested", "submitted"}
CAPA_ACCEPTED_STATUS = "accepted"
CAPA_REJECTED_STATUS = "rejected"
BUSINESS_ELIGIBILITY_LINK_ROLES = frozenset({"source_certificate", "replacement_certificate"})
SUPPORTED_CASE_GXP_TYPES = frozenset({"GMP", "GLP", "GMPbb"})
OPEN_CASE_STATES = frozenset(
    {
        CaseState.DRAFT,
        CaseState.APPLICATION_RECEIVED,
        CaseState.UNDER_ASSESSMENT,
        CaseState.PLANNED,
        CaseState.DECISION_ISSUED,
        CaseState.INSPECTION_IN_PROGRESS,
        CaseState.INSPECTION_COMPLETED,
        CaseState.AWAITING_CERTIFICATE_DECISION,
    }
)
CREATE_INSPECTION_CASE_PERMISSION = "case.edit"
NONISSUANCE_DECISION_PERMISSION = "certificate.approve"
CERTIFICATE_ISSUE_PERMISSION = "certificate.issue"
CERTIFICATE_EDIT_PERMISSION = "certificate.edit"
CERTIFICATE_APPROVE_PERMISSION = "certificate.approve"
INSPECTION_EDIT_PERMISSION = "inspection.edit"
APPROVAL_DOCUMENT_BIND_PERMISSIONS = frozenset({"inspection.edit", "document.read"})
CHANGE_REQUEST_EDIT_PERMISSION = "change_request.edit"
CHANGE_REQUEST_APPROVE_PERMISSION = "change_request.approve"
CHANGE_REQUEST_EDITABLE_STATES = frozenset({ChangeRequestState.RECEIVED, ChangeRequestState.UNDER_REVIEW})
CHANGE_APPROVAL_EDITABLE_STATES = frozenset({ChangeRequestState.UNDER_REVIEW, ChangeRequestState.ACCEPTED})
ALLOWED_CHANGE_REQUEST_TRANSITIONS: dict[ChangeRequestState, set[ChangeRequestState]] = {
    ChangeRequestState.RECEIVED: {ChangeRequestState.UNDER_REVIEW},
    ChangeRequestState.UNDER_REVIEW: {ChangeRequestState.ACCEPTED, ChangeRequestState.REJECTED},
    ChangeRequestState.ACCEPTED: {ChangeRequestState.EFFECTIVE},
    ChangeRequestState.REJECTED: set(),
    ChangeRequestState.EFFECTIVE: set(),
    ChangeRequestState.SUPERSEDED: set(),
}
REASSESSMENT_INSPECTION_TYPE = "Tái"
TERMINAL_CASE_STATES = frozenset({CaseState.CLOSED, CaseState.CANCELLED})
# Final evaluation belongs to a completed inspection, never to dossier intake
# or a Case already certified. Historic values are left unchanged.
FINAL_EVALUATION_ELIGIBLE_CASE_STATES = frozenset({
    CaseState.INSPECTION_COMPLETED,
    CaseState.AWAITING_CERTIFICATE_DECISION,
})
BUSINESS_ELIGIBILITY_SUCCESSOR_COPY_FIELDS = (
    "certificate_number",
    "issued_on",
    "expires_on",
    "professional_responsible_person_name",
    "quality_assurance_person_name",
    "professional_qualification_text",
    "professional_license_number",
    "professional_license_issued_on",
    "professional_license_issuer",
    "responsible_license_issued_on",
    "responsible_license_issuer",
    "decision_reference",
    "issuance_sequence_text",
    "issuance_history_text",
    "business_activity_text",
    "handled_by_name",
    "application_dossier_reference",
    "notes",
)


def change_request_transition_permission(target_state: ChangeRequestState) -> str:
    return CHANGE_REQUEST_EDIT_PERMISSION if target_state == ChangeRequestState.UNDER_REVIEW else CHANGE_REQUEST_APPROVE_PERMISSION


def change_request_transition_eligibility_reason(
    *,
    current_state: ChangeRequestState,
    target_state: ChangeRequestState,
) -> str | None:
    if target_state == current_state:
        return "already_in_target_state"
    if target_state not in ALLOWED_CHANGE_REQUEST_TRANSITIONS.get(current_state, set()):
        return "transition_not_allowed"
    return None


def case_transition_eligibility_reason(
    *,
    current_state: CaseState,
    target_state: CaseState,
    latest_capa_status: str | None,
    nonissuance_decision_recorded: bool = False,
) -> str | None:
    """Own canonical transition admission for CAPA and certificate decision."""
    if target_state == current_state:
        return "already_in_target_state"
    if nonissuance_decision_recorded and current_state == CaseState.AWAITING_CERTIFICATE_DECISION:
        return "nonissuance_decision_recorded"
    if target_state not in ALLOWED_CASE_TRANSITIONS.get(current_state, set()):
        return "transition_not_allowed"
    if (
        (current_state == CaseState.INSPECTION_COMPLETED and target_state == CaseState.AWAITING_CERTIFICATE_DECISION)
        or (current_state == CaseState.AWAITING_CERTIFICATE_DECISION and target_state == CaseState.CERTIFIED)
    ) and latest_capa_status is not None and latest_capa_status != CAPA_ACCEPTED_STATUS:
        return "latest_capa_not_accepted"
    return None


def inspection_period_edit_readiness(*, outcome: InspectionOutcome | None, terminal_case: bool) -> dict[str, Any]:
    """A missing outcome is a new runtime aggregate; an existing NULL is legacy-unknown."""
    if terminal_case:
        return {"available": False, "reason_code": "terminal_case", "expected_version": None if outcome is None else outcome.row_version, "mode": None}
    if outcome is None:
        return {"available": True, "reason_code": None, "expected_version": None, "mode": "initialize"}
    if outcome.inspection_period_state != "KNOWN":
        return {"available": False, "reason_code": "legacy_period_state_unclassified" if outcome.inspection_period_state is None else "source_owned_period_state", "expected_version": outcome.row_version, "mode": None}
    return {"available": True, "reason_code": None, "expected_version": outcome.row_version, "mode": "replace"}


def inspection_team_edit_readiness(*, team: InspectionTeam | None, terminal_case: bool, round_trip_safe: bool, blocked_reason_code: str | None) -> dict[str, Any]:
    if terminal_case:
        return {"available": False, "reason_code": "terminal_case", "expected_version": None if team is None else team.row_version, "mode": None}
    if not round_trip_safe:
        return {"available": False, "reason_code": blocked_reason_code or "unresolved_member_identity", "expected_version": None if team is None else team.row_version, "mode": None}
    return {"available": True, "reason_code": None, "expected_version": None if team is None else team.row_version, "mode": "initialize" if team is None else "replace"}


def inspection_team_existing_identity_state(
    session: Session,
    *,
    members: list[InspectionTeamMember],
) -> dict[str, Any]:
    """Resolve persisted team identities for both readiness and runtime replacement."""
    if not members:
        return {
            "round_trip_safe": False,
            "blocked_reason_code": "unresolved_member_identity",
            "member_states": {},
        }

    profile_ids = {member.inspector_profile_id for member in members if member.inspector_profile_id}
    profiles_by_id = {
        profile.id: profile
        for profile in session.scalars(select(InspectorProfile).where(InspectorProfile.id.in_(profile_ids)))
    } if profile_ids else {}

    direct_person_ids = {member.person_id for member in members if member.person_id}
    person_ids = direct_person_ids | {profile.person_id for profile in profiles_by_id.values()}
    people_by_id = {
        person.id: person
        for person in session.scalars(select(Person).where(Person.id.in_(person_ids)))
    } if person_ids else {}
    inspector_owned_person_ids = set(
        session.scalars(
            select(InspectorProfile.person_id).where(InspectorProfile.person_id.in_(direct_person_ids))
        )
    ) if direct_person_ids else set()

    participant_ids = {member.participant_catalog_id for member in members if member.participant_catalog_id}
    participants_by_id = {
        participant.id: participant
        for participant in session.scalars(
            select(InspectionTeamParticipantCatalog).where(
                InspectionTeamParticipantCatalog.id.in_(participant_ids)
            )
        )
    } if participant_ids else {}

    member_states: dict[str, dict[str, Any]] = {}
    all_resolved = True
    contains_legacy_person = any(member.identity_kind == "LEGACY_PERSON" for member in members)

    for member in members:
        profile = profiles_by_id.get(member.inspector_profile_id) if member.inspector_profile_id else None
        person = (
            people_by_id.get(member.person_id)
            if member.person_id
            else (people_by_id.get(profile.person_id) if profile is not None else None)
        )
        participant = (
            participants_by_id.get(member.participant_catalog_id)
            if member.participant_catalog_id
            else None
        )

        identity_resolved = False
        canonical_display_name = None

        if member.identity_kind == "ORGANIZATION_REPRESENTATIVE":
            identity_resolved = bool(
                member.participant_catalog_id
                and member.inspector_profile_id is None
                and member.person_id is None
                and participant is not None
                and participant.is_active
                and participant.participant_kind == "ORGANIZATION_REPRESENTATIVE"
            )
            canonical_display_name = None if participant is None else participant.display_name
        elif member.identity_kind in {None, "INSPECTOR_PROFILE"}:
            profile_selected = member.inspector_profile_id is not None
            person_selected = member.person_id is not None
            valid_shape = (
                member.participant_catalog_id is None
                and profile_selected != person_selected
                and (
                    member.identity_kind is None
                    or (member.identity_kind == "INSPECTOR_PROFILE" and profile_selected)
                )
            )
            if profile_selected:
                identity_resolved = bool(
                    valid_shape
                    and profile is not None
                    and profile.is_active
                    and person is not None
                )
            else:
                identity_resolved = bool(
                    valid_shape
                    and person is not None
                    and member.person_id not in inspector_owned_person_ids
                )
            canonical_display_name = (
                None if person is None else (person.display_name or person.full_name)
            )

        if not identity_resolved:
            all_resolved = False
        member_states[member.id] = {
            "identity_status": "resolved" if identity_resolved else "unresolved",
            "display_name": canonical_display_name,
        }

    return {
        "round_trip_safe": all_resolved,
        "blocked_reason_code": (
            None
            if all_resolved
            else "contains_legacy_person"
            if contains_legacy_person
            else "unresolved_member_identity"
        ),
        "member_states": member_states,
    }


class CaseWorkflowService:
    @staticmethod
    def _provided_fields(fields_set: set[str] | None, defaults: set[str]) -> set[str]:
        """Keep direct service callers compatible while HTTP preserves omission."""
        return defaults if fields_set is None else fields_set

    @staticmethod
    def _assign_provided(row: Any, values: dict[str, Any], provided: set[str]) -> None:
        for field_name, value in values.items():
            if field_name in provided:
                setattr(row, field_name, value)

    @staticmethod
    def _normalize_line_code(value: str | None) -> str | None:
        normalized = str(value or "").strip()
        return normalized or None

    def _assert_expected_version(self, entity, expected_version: int | None, *, label: str) -> None:
        if expected_version is None:
            return
        current_version = getattr(entity, "row_version", None)
        if current_version is None:
            raise HTTPException(status_code=500, detail=f"{label} does not expose row_version.")
        if current_version != expected_version:
            raise HTTPException(
                status_code=409,
                detail=f"Stale {label} update. Expected version {expected_version}, current version is {current_version}.",
            )

    def get_certificate_action_readiness(
        self,
        session: Session,
        *,
        certificate_id: str,
        user: AuthenticatedUser,
    ) -> list[dict[str, Any]]:
        """Read GxP readiness from committed scalars without refreshing drafts."""
        with session.no_autoflush:
            certificate = session.execute(
                select(
                    Certificate.id,
                    Certificate.site_id,
                    Certificate.certificate_type,
                    Certificate.case_id,
                    Certificate.production_line_id,
                    Certificate.line_code,
                    Certificate.latest_flag,
                    Certificate.row_version,
                ).where(Certificate.id == certificate_id)
            ).one_or_none()
            if certificate is None:
                raise HTTPException(status_code=404, detail="Certificate not found.")
            self._certificate_readiness_line_identity(session, certificate)
            version = self._certificate_readiness_version(session, certificate.id)
            edit_permission = "certificate.edit"
            promote_permission = "certificate.approve"
            edit_reason = None if edit_permission in user.permissions else "missing_permission"
            promote_reason = None if promote_permission in user.permissions else "missing_permission"
            if promote_reason is None:
                promote_reason = self._certificate_promotion_blocker_persisted(
                    session, certificate=certificate, version=version,
                )
            return [
                {
                    "action_key": "edit_latest_version",
                    "label": "Cập nhật chứng nhận",
                    "available": edit_reason is None,
                    "reason_code": edit_reason,
                    "required_permissions": [edit_permission],
                    "expected_version": certificate.row_version,
                },
                {
                    "action_key": "promote_current",
                    "label": "Đặt làm chứng nhận hiện hành",
                    "available": promote_reason is None,
                    "reason_code": promote_reason,
                    "required_permissions": [promote_permission],
                    "expected_version": certificate.row_version,
                },
            ]

    def _certificate_readiness_version(self, session: Session, certificate_id: str) -> Any:
        """Match latest-flag-first, version-number-fallback policy using SQL."""
        fields = (
            CertificateVersion.id,
            CertificateVersion.certificate_number,
            CertificateVersion.issue_date,
            CertificateVersion.expiry_date,
        )
        version = session.execute(
            select(*fields).where(
                CertificateVersion.certificate_id == certificate_id,
                CertificateVersion.is_latest_version.is_(True),
            ).limit(1)
        ).one_or_none()
        if version is None:
            version = session.execute(
                select(*fields).where(CertificateVersion.certificate_id == certificate_id)
                .order_by(CertificateVersion.version_no.desc()).limit(1)
            ).one_or_none()
        if version is None:
            raise HTTPException(status_code=409, detail="Certificate has no persisted version.")
        return version

    def _certificate_readiness_line_identity(self, session: Session, certificate: Any) -> str | None:
        """Validate committed Case/line ownership and resolve legacy context."""
        linked_case = None
        if certificate.case_id is not None:
            linked_case = session.execute(
                select(Case.site_id, Case.gxp_type, Case.scope_code)
                .where(Case.id == certificate.case_id)
            ).one_or_none()
            if (
                linked_case is None
                or linked_case.site_id != certificate.site_id
                or linked_case.gxp_type != certificate.certificate_type
            ):
                raise HTTPException(status_code=409, detail="Certificate references an invalid linked Case.")
        if certificate.production_line_id is not None:
            line_site_id = session.scalar(
                select(ProductionLine.site_id)
                .where(ProductionLine.id == certificate.production_line_id)
            )
            if line_site_id != certificate.site_id:
                raise HTTPException(status_code=409, detail="Certificate references an invalid canonical ProductionLine.")
        direct_code = self._normalize_line_code(certificate.line_code)
        if direct_code is not None:
            return direct_code
        return None if linked_case is None else self._normalize_line_code(linked_case.scope_code)

    def _certificate_promotion_blocker_persisted(
        self, session: Session, *, certificate: Any, version: Any,
    ) -> str | None:
        """Advisory-only peer/Case/CAPA projection; mutation checks stay locked."""
        legacy_line_code = self._certificate_readiness_line_identity(session, certificate)
        if certificate.latest_flag:
            return "already_current"
        if certificate.case_id is not None:
            case_state = session.scalar(
                select(Case.state).where(Case.id == certificate.case_id)
            )
            if case_state not in {CaseState.AWAITING_CERTIFICATE_DECISION, CaseState.CERTIFIED}:
                return "case_state_not_eligible"
            latest_capa = session.execute(
                select(CapaCycle.id, CapaCycle.status)
                .where(CapaCycle.case_id == certificate.case_id)
                .order_by(CapaCycle.round_no.desc(), CapaCycle.created_at.desc())
                .limit(1)
            ).one_or_none()
            if latest_capa is not None and latest_capa.status != CAPA_ACCEPTED_STATUS:
                return "latest_capa_not_accepted"
        if not version.certificate_number or version.issue_date is None or version.expiry_date is None:
            return "certificate_data_incomplete"
        if version.expiry_date < version.issue_date:
            return "certificate_expiry_precedes_issue"

        context = [
            Certificate.site_id == certificate.site_id,
            Certificate.certificate_type == certificate.certificate_type,
            self._certificate_valid_linked_case_sql(),
        ]
        if certificate.production_line_id is not None:
            context.append(Certificate.production_line_id == certificate.production_line_id)
        else:
            context.append(Certificate.production_line_id.is_(None))
            db_line_code = self._certificate_effective_line_sql()
            context.append(
                db_line_code.is_(None)
                if legacy_line_code is None
                else db_line_code == legacy_line_code
            )
        current_peers = session.execute(
            select(
                Certificate.id, Certificate.site_id, Certificate.certificate_type,
                Certificate.case_id, Certificate.production_line_id, Certificate.line_code,
            )
            .where(*context, Certificate.latest_flag.is_(True))
            .order_by(Certificate.id.asc())
        ).all()
        for peer in current_peers:
            self._certificate_readiness_line_identity(session, peer)
            if peer.id == certificate.id:
                continue
            current_version = self._certificate_readiness_version(session, peer.id)
            if current_version.issue_date is not None and version.issue_date < current_version.issue_date:
                return "candidate_issue_date_precedes_current"
        return None

    @staticmethod
    def _gmp_case_already_issued(session: Session, case_id: str) -> bool:
        """Read-only check for a GMP identity already issued from this Case.

        This guards *future issuance*, not legacy Certificate repair. A
        non-current or historically imported certificate still consumes the
        one-GMP-per-Case issuance slot; neither flag is a bypass.
        """
        return session.scalar(
            select(Certificate.id)
            .where(
                Certificate.case_id == case_id,
                Certificate.certificate_type == "GMP",
            )
            .limit(1)
        ) is not None

    def get_case_nonissuance_decision(self, session: Session, *, case_id: str) -> dict[str, Any]:
        """Canonical SQL readback for uncertain POST, without autoflush.

        A GET must neither flush unrelated pending ORM drafts nor replace their
        values with older persisted data. Query scalar columns rather than
        ORM instances to avoid identity-map projection leaks.
        """
        with session.no_autoflush:
            if session.scalar(select(Case.id).where(Case.id == case_id)) is None:
                raise HTTPException(status_code=404, detail="Case not found.")
            decision = session.execute(
                select(
                    CaseCertificateNonissuanceDecision.id,
                    CaseCertificateNonissuanceDecision.case_id,
                    CaseCertificateNonissuanceDecision.decided_on,
                    CaseCertificateNonissuanceDecision.decision_reference,
                    CaseCertificateNonissuanceDecision.explanation,
                    CaseCertificateNonissuanceDecision.recorded_by_user_id,
                ).where(CaseCertificateNonissuanceDecision.case_id == case_id)
            ).one_or_none()
        return {
            "case_id": case_id,
            "decision": None if decision is None else {
                "decision_id": decision.id,
                "case_id": decision.case_id,
                "decided_on": decision.decided_on,
                "decision_reference": decision.decision_reference,
                "explanation": decision.explanation,
                "recorded_by_user_id": decision.recorded_by_user_id,
            },
        }

    @staticmethod
    def _nonissuance_blocker_detail(reason_code: str) -> str:
        return {
            "case_state_not_eligible": "Case is not awaiting a certificate decision.",
            "nonissuance_already_recorded": "A non-issuance decision already exists; use canonical GET.",
            "final_evaluation_missing": "Final inspection evaluation must be recorded first.",
            "latest_capa_not_accepted": "Latest CAPA cycle must be accepted first.",
            "linked_certificate_exists": "Case already has a linked certificate record.",
        }[reason_code]

    def _nonissuance_decision_blocker(
        self, session: Session, *, case_id: str, case_state: CaseState,
    ) -> str | None:
        """One persisted-data business gate for readiness and locked POST.

        The mutation supplies locked Case fields. Readiness supplies SQL
        projections. Child status/date facts are read as scalar columns so a
        reused Session cannot flush or overwrite pending child ORM drafts.
        """
        if case_state != CaseState.AWAITING_CERTIFICATE_DECISION:
            return "case_state_not_eligible"
        if session.scalar(
            select(CaseCertificateNonissuanceDecision.id)
            .where(CaseCertificateNonissuanceDecision.case_id == case_id)
        ) is not None:
            return "nonissuance_already_recorded"
        final_evaluation = session.scalar(
            select(InspectionOutcome.final_evaluation)
            .where(InspectionOutcome.case_id == case_id)
        )
        if not str(final_evaluation or "").strip():
            return "final_evaluation_missing"
        latest_capa_status = session.scalar(
            select(CapaCycle.status)
            .where(CapaCycle.case_id == case_id)
            .order_by(CapaCycle.round_no.desc(), CapaCycle.created_at.desc())
            .limit(1)
        )
        if latest_capa_status is not None and latest_capa_status != CAPA_ACCEPTED_STATUS:
            return "latest_capa_not_accepted"
        if session.scalar(
            select(Certificate.id).where(Certificate.case_id == case_id).limit(1)
        ) is not None:
            return "linked_certificate_exists"
        return None

    def get_case_nonissuance_record_readiness(
        self, session: Session, *, case_id: str, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Read-only advisory readiness from persisted Case and child columns.

        No refresh of dirty ORM identities, no autoflush, and no authority to
        render, close, or legally issue a decision. POST rechecks under lock.
        """
        with session.no_autoflush:
            persisted = session.execute(
                select(Case.id, Case.state, Case.row_version)
                .where(Case.id == case_id)
            ).one_or_none()
            if persisted is None:
                raise HTTPException(status_code=404, detail="Case not found.")
            permission = NONISSUANCE_DECISION_PERMISSION
            blocker = (
                "missing_permission" if permission not in user.permissions
                else self._nonissuance_decision_blocker(
                    session, case_id=persisted.id, case_state=persisted.state,
                )
            )
        return {
            "action_key": "record_certificate_nonissuance_decision",
            "label": "Ghi nhận quyết định không cấp GCN",
            "case_id": persisted.id,
            "expected_case_version": persisted.row_version,
            "available": blocker is None,
            "reason_code": blocker,
            "required_permissions": [permission],
        }

    def record_case_nonissuance_decision(
        self, session: Session, *, case_id: str, expected_case_version: int,
        decided_on: date, decision_reference: str, explanation: str,
        reason: str | None, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Record the owner's explicit decision, not a Case lifecycle transition.

        No certificate, legal document or guessed historical refusal is created.
        Case lock serializes this against Case-backed certificate issuance.
        The service itself enforces authorization even for non-HTTP callers.
        """
        if NONISSUANCE_DECISION_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.approve.")
        # The Case lock uses populate_existing=True. Check the Session's
        # operator draft first, without autoflush: locking must not silently
        # persist or replace an uncommitted Case field edit.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before recording non-issuance.",
                )
            case = self._lock_case(session, case_id)
            self._assert_expected_version(case, expected_case_version, label="case")
            if not decision_reference or not decision_reference.strip() or len(decision_reference.strip()) > 255:
                raise HTTPException(status_code=422, detail="Decision reference is required (up to 255 characters).")
            if not explanation or not explanation.strip():
                raise HTTPException(status_code=422, detail="Decision explanation is required.")
            # A requested CAPA draft is not yet persisted and is absent from
            # the canonical SQL blocker. The subsequent actor/audit flush must
            # not insert it alongside a legal non-issuance decision.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == case.id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before non-issuance decision.",
                    )
                # An unsubmitted Certificate is absent from the persisted
                # blocker. The subsequent actor lookup would otherwise
                # autoflush it alongside the opposite legal decision.
                if isinstance(pending, Certificate) and pending.case_id == case.id:
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate has uncommitted changes; resolve draft before non-issuance decision.",
                    )
                # The persisted refusal blocker cannot see an unsubmitted
                # decision in this Session. A second intent must not flush
                # the first draft or fall through to a unique-key error.
                if (
                    isinstance(pending, CaseCertificateNonissuanceDecision)
                    and pending.case_id == case.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Non-issuance decision has uncommitted changes; resolve draft before recording another decision.",
                    )
            blocker = self._nonissuance_decision_blocker(session, case_id=case.id, case_state=case.state)
            if blocker is not None:
                raise HTTPException(status_code=409, detail=self._nonissuance_blocker_detail(blocker))
            # The legal decision/audit flush must not persist an unrelated
            # uncommitted intent from another Case or Site in this Session.
            self._assert_mutation_session_clean(session, operation="recording non-issuance")
        actor = self._get_or_create_app_user(session, user)
        decision = CaseCertificateNonissuanceDecision(
            case_id=case.id, decided_on=decided_on,
            decision_reference=decision_reference.strip(),
            explanation=explanation.strip(), recorded_by_user_id=actor.id,
        )
        session.add(decision)
        session.flush()
        self._write_audit_event(
            session, actor=actor, entity_type="case_certificate_nonissuance_decision",
            entity_id=decision.id, action="case_certificate_nonissuance_decision.record",
            payload=self._build_stage_payload(
                case_id=case.id, decided_on=decided_on.isoformat(),
                decision_reference=decision.decision_reference,
                explanation=decision.explanation, reason=reason,
            ),
            after={
                "case_id": case.id, "decided_on": decided_on.isoformat(),
                "decision_reference": decision.decision_reference,
                "explanation": decision.explanation,
            },
            reason=reason,
        )
        session.flush()
        return self.get_case_nonissuance_decision(session, case_id=case.id)

    def get_case_certificate_issue_readiness(
        self,
        session: Session,
        *,
        case_id: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Advisory Case issuance readiness from persisted, scalar sources.

        Read-only callers may carry a dirty cached Case or CAPA round. SQL
        source values must be authoritative without flushing or discarding
        those pending ORM changes; issuance still revalidates under Case lock.
        """
        with session.no_autoflush:
            persisted = session.execute(
                select(Case.id, Case.state, Case.gxp_type)
                .where(Case.id == case_id)
            ).one_or_none()
            if persisted is None:
                raise HTTPException(status_code=404, detail="Case not found.")
            permission = "certificate.issue"
            reason = None if permission in user.permissions else "missing_permission"
            if reason is None and session.scalar(
                select(CaseCertificateNonissuanceDecision.id)
                .where(CaseCertificateNonissuanceDecision.case_id == persisted.id)
            ) is not None:
                reason = "case_nonissuance_decision_recorded"
            if reason is None and persisted.gxp_type == "GMP" and self._gmp_case_already_issued(session, persisted.id):
                reason = "gmp_case_already_issued"
            if reason is None:
                if persisted.state not in {CaseState.AWAITING_CERTIFICATE_DECISION, CaseState.CERTIFIED}:
                    reason = "case_state_not_eligible"
                else:
                    latest_capa_status = session.scalar(
                        select(CapaCycle.status)
                        .where(CapaCycle.case_id == persisted.id)
                        .order_by(CapaCycle.round_no.desc(), CapaCycle.created_at.desc())
                        .limit(1)
                    )
                    if latest_capa_status is not None and latest_capa_status != CAPA_ACCEPTED_STATUS:
                        reason = "latest_capa_not_accepted"
        return {
            "action_key": "issue_certificate",
            "label": "Cấp chứng nhận GxP",
            "available": reason is None,
            "reason_code": reason,
            "required_permissions": [permission],
            "certificate_type": persisted.gxp_type,
            "issuance_basis": "inspection_case",
        }

    def get_business_eligibility_issue_readiness(
        self,
        session: Session,
        *,
        site_id: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Advisory GET must verify persisted Site identity rather than a
        # potentially deleted cached ORM Site, without flushing drafts.
        with session.no_autoflush:
            site_exists = session.scalar(
                select(Site.id).where(Site.id == site_id)
            ) is not None
        if not site_exists:
            raise HTTPException(status_code=404, detail="Site not found.")
        permission = "certificate.issue"
        reason = None if permission in user.permissions else "missing_permission"
        return {
            "action_key": "issue_business_eligibility",
            "label": "Cấp GCN đủ điều kiện",
            "available": reason is None,
            "reason_code": reason,
            "required_permissions": [permission],
        }

    def _business_eligibility_current_rows(
        self,
        session: Session,
        *,
        site_id: str,
    ) -> list[BusinessEligibilityCertificate]:
        return list(
            session.scalars(
                select(BusinessEligibilityCertificate)
                .where(
                    BusinessEligibilityCertificate.site_id == site_id,
                    BusinessEligibilityCertificate.latest_flag.is_(True),
                )
                .order_by(BusinessEligibilityCertificate.id.asc())
                # A Site lock serializes promotion, but an already-loaded peer
                # can still have latest_flag=False in this Session identity map.
                # Refresh the DB-current peer before demoting it.
                .execution_options(populate_existing=True)
            )
        )

    def _get_business_eligibility_promotion_blocker(
        self,
        session: Session,
        *,
        certificate: BusinessEligibilityCertificate,
        version: BusinessEligibilityVersion,
    ) -> str | None:
        if not version.certificate_number or version.issued_on is None:
            return "certificate_data_incomplete"
        persisted_company_id = session.scalar(
            select(Site.company_id).where(Site.id == certificate.site_id)
        )
        if persisted_company_id is None or persisted_company_id != certificate.company_id:
            return "site_company_owner_mismatch"

        for link in session.scalars(
            select(BusinessEligibilityCertificateLink).where(
                BusinessEligibilityCertificateLink.business_eligibility_version_id == version.id
            )
            # Revalidate the persisted link FK too: a separate writer may
            # have rebound it after this Session cached the old target.
            .execution_options(populate_existing=True)
        ):
            # A prior Session.get may retain the old Site/line relationship.
            # Revalidate the linked GxP Certificate from committed SQL before
            # this DDK may become Current. No client-side relation fallback.
            linked_certificate = session.scalars(
                select(Certificate).where(Certificate.id == link.certificate_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if linked_certificate is None:
                return "invalid_linked_certificate"
            try:
                if linked_certificate.site_id != certificate.site_id:
                    return "invalid_linked_certificate"
                self._certificate_line_identity(session, linked_certificate)
            except HTTPException:
                return "invalid_linked_certificate"

        current_rows = self._business_eligibility_current_rows(session, site_id=certificate.site_id)
        if len(current_rows) > 1:
            return "multiple_current_records"
        if len(current_rows) == 1 and current_rows[0].id == certificate.id:
            return "already_current"
        if current_rows and current_rows[0].id != certificate.id:
            try:
                current_version = self._load_latest_business_eligibility_version(session, current_rows[0].id)
                # The SQL-current root is refreshed, but a previously loaded
                # Version identity can still carry a stale issue date.
                # Compare against the latest committed peer-version values.
                session.refresh(current_version)
            except HTTPException:
                return "current_record_incomplete"
            if current_version.issued_on is None:
                return "current_record_incomplete"
            if version.issued_on < current_version.issued_on:
                return "candidate_issue_date_precedes_current"
        return None

    def get_business_eligibility_action_readiness(
        self,
        session: Session,
        *,
        business_eligibility_certificate_id: str,
        user: AuthenticatedUser,
    ) -> list[dict[str, Any]]:
        """Read persisted DDK eligibility without flushing or refreshing drafts."""
        with session.no_autoflush:
            certificate = session.execute(
                select(
                    BusinessEligibilityCertificate.id,
                    BusinessEligibilityCertificate.site_id,
                    BusinessEligibilityCertificate.company_id,
                    BusinessEligibilityCertificate.latest_flag,
                    BusinessEligibilityCertificate.row_version,
                ).where(
                    BusinessEligibilityCertificate.id == business_eligibility_certificate_id
                )
            ).one_or_none()
            if certificate is None:
                raise HTTPException(status_code=404, detail="Business eligibility certificate not found.")
            version = session.execute(
                select(
                    BusinessEligibilityVersion.id,
                    BusinessEligibilityVersion.certificate_number,
                    BusinessEligibilityVersion.issued_on,
                ).where(
                    BusinessEligibilityVersion.business_eligibility_certificate_id == certificate.id
                )
                .order_by(BusinessEligibilityVersion.version_no.desc())
                .limit(1)
            ).one_or_none()
            if version is None:
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility certificate has no persisted version.",
                )
            edit_permission = "certificate.edit"
            promote_permission = "certificate.approve"
            edit_reason = None if edit_permission in user.permissions else "missing_permission"
            promote_reason = None if promote_permission in user.permissions else "missing_permission"
            if promote_reason is None:
                promote_reason = self._business_eligibility_promotion_blocker_persisted(
                    session, certificate=certificate, version=version,
                )
            return [
                {
                    "action_key": "edit_latest_version",
                    "label": "Cập nhật GCN đủ điều kiện",
                    "available": edit_reason is None,
                    "reason_code": edit_reason,
                    "required_permissions": [edit_permission],
                    "expected_version": certificate.row_version,
                },
                {
                    "action_key": "promote_current",
                    "label": "Đặt làm GCN đủ điều kiện hiện hành",
                    "available": promote_reason is None,
                    "reason_code": promote_reason,
                    "required_permissions": [promote_permission],
                    "expected_version": certificate.row_version,
                },
            ]

    def _business_eligibility_promotion_blocker_persisted(
        self, session: Session, *, certificate: Any, version: Any,
    ) -> str | None:
        """Advisory-only SQL predicate. Mutation promotion remains authoritative."""
        if not version.certificate_number or version.issued_on is None:
            return "certificate_data_incomplete"
        # Site ownership may be reparented after a DDK candidate was issued.
        # An old Company's candidate cannot become the new Company's Current.
        persisted_company_id = session.scalar(
            select(Site.company_id).where(Site.id == certificate.site_id)
        )
        if persisted_company_id is None or persisted_company_id != certificate.company_id:
            return "site_company_owner_mismatch"

        source_links = session.execute(
            select(BusinessEligibilityCertificateLink.certificate_id)
            .where(
                BusinessEligibilityCertificateLink.business_eligibility_version_id == version.id
            )
        ).all()
        for link in source_links:
            linked = session.execute(
                select(
                    Certificate.site_id, Certificate.certificate_type,
                    Certificate.case_id, Certificate.production_line_id,
                ).where(Certificate.id == link.certificate_id)
            ).one_or_none()
            if linked is None or linked.site_id != certificate.site_id:
                return "invalid_linked_certificate"
            if linked.case_id is not None:
                linked_case = session.execute(
                    select(Case.site_id, Case.gxp_type)
                    .where(Case.id == linked.case_id)
                ).one_or_none()
                if (
                    linked_case is None
                    or linked_case.site_id != linked.site_id
                    or linked_case.gxp_type != linked.certificate_type
                ):
                    return "invalid_linked_certificate"
            if linked.production_line_id is not None:
                line_site_id = session.scalar(
                    select(ProductionLine.site_id)
                    .where(ProductionLine.id == linked.production_line_id)
                )
                if line_site_id != linked.site_id:
                    return "invalid_linked_certificate"

        current_ids = list(session.scalars(
            select(BusinessEligibilityCertificate.id)
            .where(
                BusinessEligibilityCertificate.site_id == certificate.site_id,
                BusinessEligibilityCertificate.latest_flag.is_(True),
            )
            .order_by(BusinessEligibilityCertificate.id.asc())
        ))
        if len(current_ids) > 1:
            return "multiple_current_records"
        if current_ids and current_ids[0] == certificate.id:
            return "already_current"
        if current_ids:
            current_version = session.execute(
                select(BusinessEligibilityVersion.issued_on)
                .where(
                    BusinessEligibilityVersion.business_eligibility_certificate_id
                    == current_ids[0]
                )
                .order_by(BusinessEligibilityVersion.version_no.desc())
                .limit(1)
            ).one_or_none()
            if current_version is None or current_version.issued_on is None:
                return "current_record_incomplete"
            if version.issued_on < current_version.issued_on:
                return "candidate_issue_date_precedes_current"
        return None

    def _get_certificate_promotion_blocker(
        self,
        session: Session,
        *,
        certificate: Certificate,
        version: CertificateVersion,
    ) -> str | None:
        self._certificate_line_identity(session, certificate)
        # Already-current is not a transition. Reject replay before any
        # inspection event or success audit can be created.
        if certificate.latest_flag:
            return "already_current"
        if certificate.case_id is not None:
            case = self._get_case(session, certificate.case_id)
            if case.state not in {CaseState.AWAITING_CERTIFICATE_DECISION, CaseState.CERTIFIED}:
                return "case_state_not_eligible"
            latest_capa = self._latest_case_capa_cycle(session, case.id)
            if latest_capa is not None and latest_capa.status != CAPA_ACCEPTED_STATUS:
                return "latest_capa_not_accepted"
        if not version.certificate_number or version.issue_date is None or version.expiry_date is None:
            return "certificate_data_incomplete"
        # Keep incomplete/historical candidate editing available, but never
        # make an internally impossible validity interval current. Both the
        # readiness GET and the locked promotion mutation use this predicate.
        if version.expiry_date < version.issue_date:
            return "certificate_expiry_precedes_issue"
        current_peers = list(session.scalars(
            select(Certificate).where(
                self._certificate_context_clause(session, certificate),
                Certificate.latest_flag.is_(True),
            ).order_by(Certificate.id)
            # SQL-filtered current peers can be stale ORM identities in a
            # long-lived Session; refresh before checking/demoting them.
            .execution_options(populate_existing=True)
        ))
        for current in current_peers:
            self._certificate_line_identity(session, current)
            if current.id == certificate.id:
                continue
            current_version = self._load_latest_certificate_version(session, current.id)
            # The SQL-current certificate root may be refreshed while its
            # Version remains stale in this Session identity map.
            session.refresh(current_version)
            if current_version.issue_date is not None and version.issue_date < current_version.issue_date:
                return "candidate_issue_date_precedes_current"
        return None

    def _diff_fields(self, before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
        changed: dict[str, dict[str, Any]] = {}
        for key in sorted(set(before) | set(after)):
            if before.get(key) != after.get(key):
                changed[key] = {"old": before.get(key), "new": after.get(key)}
        return changed

    def _normalize_audit_value(self, value: Any) -> Any:
        return normalize_and_redact_audit_payload(value)

    def _snapshot_fields(self, row: Any, field_names: list[str]) -> dict[str, Any]:
        return {
            field_name: self._normalize_audit_value(getattr(row, field_name))
            for field_name in field_names
        }

    def _team_member_payload(self, member: InspectionTeamMember) -> dict[str, Any]:
        return {
            "inspector_profile_id": member.inspector_profile_id,
            "person_id": member.person_id,
            "role_code": member.role_code,
            "role_label": member.role_label,
            "sort_order": member.sort_order,
            "identity_kind": member.identity_kind,
            "participant_catalog_id": member.participant_catalog_id,
            "display_name": member.display_name,
            "legacy_source_token": member.legacy_source_token,
        }

    def _get_site(self, session: Session, site_id: str) -> Site:
        row = session.get(Site, site_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Site not found.")
        return row

    def _lock_site(self, session: Session, site_id: str) -> Site:
        row = session.scalars(select(Site).where(Site.id == site_id).with_for_update()).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Site not found.")
        return row

    def _get_case(self, session: Session, case_id: str) -> Case:
        row = session.get(Case, case_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Case not found.")
        return row

    def _lock_case(self, session: Session, case_id: str) -> Case:
        """Refresh and lock the owning Case before terminal-state mutations."""
        row = session.scalars(
            select(Case).where(Case.id == case_id)
            .with_for_update(of=Case)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Case not found.")
        return row

    @staticmethod
    def _validate_certificate_linked_case(session: Session, certificate: Certificate) -> Case | None:
        if certificate.case_id is None:
            return None
        # The Certificate may be current while its owning Case was already
        # moved/changed by another committed writer. A cached Case snapshot
        # is not evidence of the Certificate's current legal Site/GxP link.
        linked_case = session.scalars(
            select(Case).where(Case.id == certificate.case_id)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if linked_case is None or linked_case.site_id != certificate.site_id or linked_case.gxp_type != certificate.certificate_type:
            raise HTTPException(status_code=409, detail="Certificate references an invalid linked Case.")
        return linked_case

    @staticmethod
    def _certificate_valid_linked_case_sql():
        return or_(
            Certificate.case_id.is_(None),
            select(Case.id)
            .where(
                Case.id == Certificate.case_id,
                Case.site_id == Certificate.site_id,
                Case.gxp_type == Certificate.certificate_type,
            )
            .correlate(Certificate)
            .exists(),
        )

    @classmethod
    def _certificate_effective_line_code(cls, session: Session, certificate: Certificate) -> str | None:
        """Return the direct-first compatibility line for a legacy certificate."""
        linked_case = cls._validate_certificate_linked_case(session, certificate)
        direct_line_code = cls._normalize_line_code(certificate.line_code)
        if direct_line_code is not None:
            return direct_line_code
        if linked_case is None:
            return None
        return cls._normalize_line_code(linked_case.scope_code)

    @staticmethod
    def _certificate_effective_line_sql():
        """SQL equivalent of the valid linked-Case compatibility fallback."""
        direct_line_code = func.nullif(func.trim(Certificate.line_code), "")
        linked_case_line_code = (
            select(func.nullif(func.trim(Case.scope_code), ""))
            .where(
                Case.id == Certificate.case_id,
                Case.site_id == Certificate.site_id,
                Case.gxp_type == Certificate.certificate_type,
            )
            .correlate(Certificate)
            .scalar_subquery()
        )
        return func.coalesce(direct_line_code, linked_case_line_code)

    @classmethod
    def _certificate_line_identity(cls, session: Session, certificate: Certificate) -> dict[str, str | None]:
        cls._validate_certificate_linked_case(session, certificate)
        if certificate.production_line_id is not None:
            # Same canonical ownership boundary for the line identity:
            # SQLAlchemy may retain a ProductionLine from before reparenting.
            line = session.scalars(
                select(ProductionLine).where(ProductionLine.id == certificate.production_line_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if line is None or line.site_id != certificate.site_id:
                raise HTTPException(status_code=409, detail="Certificate references an invalid canonical ProductionLine.")
            return {"production_line_id": line.id, "production_line_code": line.code, "production_line_identity_state": "canonical"}
        line_code = cls._certificate_effective_line_code(session, certificate)
        return {"production_line_id": None, "production_line_code": line_code, "production_line_identity_state": "legacy_unlinked" if line_code else "facility_wide"}

    def _certificate_context_clause(self, session: Session, certificate: Certificate):
        """Select current peers only within one canonical or legacy context."""
        base = [
            Certificate.site_id == certificate.site_id,
            Certificate.certificate_type == certificate.certificate_type,
            self._certificate_valid_linked_case_sql(),
        ]
        if certificate.production_line_id is not None:
            return and_(*base, Certificate.production_line_id == certificate.production_line_id)
        line_code = self._certificate_effective_line_code(session, certificate)
        normalized_db_line_code = self._certificate_effective_line_sql()
        if line_code is None:
            return and_(*base, Certificate.production_line_id.is_(None), normalized_db_line_code.is_(None))
        return and_(*base, Certificate.production_line_id.is_(None), normalized_db_line_code == line_code)

    def _assert_case_not_terminal(self, row: Case, *, operation: str) -> None:
        if row.state in TERMINAL_CASE_STATES:
            raise HTTPException(
                status_code=409,
                detail=f"Case {operation} is blocked for terminal state {row.state.value}.",
            )

    def _get_certificate(self, session: Session, certificate_id: str) -> Certificate:
        row = session.get(Certificate, certificate_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Certificate not found.")
        return row

    def _get_business_eligibility(self, session: Session, business_eligibility_certificate_id: str) -> BusinessEligibilityCertificate:
        row = session.get(BusinessEligibilityCertificate, business_eligibility_certificate_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Business eligibility certificate not found.")
        return row

    def _get_company(self, session: Session, company_id: str) -> Company:
        row = session.get(Company, company_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Company not found.")
        return row

    def _get_or_create_app_user(self, session: Session, user: AuthenticatedUser) -> AppUser:
        stmt = select(AppUser).where(AppUser.username == user.username)
        row = session.scalars(stmt).first()
        if row is not None:
            return row
        row = AppUser(username=user.username, display_name=user.username, is_active=True)
        session.add(row)
        session.flush()
        return row

    def _write_audit_event(
        self,
        session: Session,
        *,
        actor: AppUser,
        entity_type: str,
        entity_id: str,
        action: str,
        payload: dict[str, Any],
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        changes: dict[str, dict[str, Any]] | None = None,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> AuditEvent:
        normalized_before = None if before is None else self._normalize_audit_value(before)
        normalized_after = None if after is None else self._normalize_audit_value(after)
        if changes is None and normalized_before is not None and normalized_after is not None:
            changes = self._diff_fields(normalized_before, normalized_after)
        normalized_changes = None if changes is None else self._normalize_audit_value(changes)
        audit_event = AuditEvent(
            actor_type=AuditActorType.USER,
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            request_id=request_id,
            reason=reason,
            changed_fields_json=None if normalized_changes is None else json.dumps(normalized_changes, ensure_ascii=False, sort_keys=True),
            old_values_json=None if normalized_before is None else json.dumps(normalized_before, ensure_ascii=False, sort_keys=True),
            new_values_json=None if normalized_after is None else json.dumps(normalized_after, ensure_ascii=False, sort_keys=True),
            payload_redacted=json.dumps(self._normalize_audit_value(payload), ensure_ascii=False, sort_keys=True),
        )
        session.add(audit_event)
        session.flush()
        return audit_event

    def _write_inspection_event(
        self,
        session: Session,
        *,
        case_id: str,
        event_type: InspectionEventType | None,
        payload: dict[str, Any],
    ) -> InspectionEvent | None:
        if event_type is None:
            return None
        inspection_event = InspectionEvent(
            case_id=case_id,
            event_type=event_type,
            occurred_at=datetime.now(timezone.utc),
            payload=json.dumps(self._normalize_audit_value(payload), ensure_ascii=False),
        )
        session.add(inspection_event)
        session.flush()
        return inspection_event

    def _build_stage_payload(self, **kwargs: Any) -> dict[str, Any]:
        return {key: value for key, value in kwargs.items()}

    def _load_latest_certificate_version(self, session: Session, certificate_id: str) -> CertificateVersion:
        version = session.scalars(
            select(CertificateVersion)
            .where(CertificateVersion.certificate_id == certificate_id, CertificateVersion.is_latest_version.is_(True))
        ).first()
        if version is not None:
            return version
        version = session.scalars(
            select(CertificateVersion)
            .where(CertificateVersion.certificate_id == certificate_id)
            .order_by(CertificateVersion.version_no.desc())
        ).first()
        if version is None:
            raise HTTPException(status_code=409, detail="Certificate has no persisted version.")
        return version

    def _replace_certificate_scopes(
        self,
        session: Session,
        *,
        certificate_version_id: str,
        scopes: list[dict[str, Any]],
    ) -> list[CertificateScope]:
        existing = list(
            session.scalars(select(CertificateScope).where(CertificateScope.certificate_version_id == certificate_version_id))
        )
        for item in existing:
            session.delete(item)
        session.flush()

        created: list[CertificateScope] = []
        for payload in scopes:
            scope = CertificateScope(
                certificate_version_id=certificate_version_id,
                scope_key=payload.get("scope_key"),
                scope_text=payload["scope_text"],
                language_code=payload.get("language_code") or "vi",
                sort_order=int(payload.get("sort_order", 0)),
            )
            session.add(scope)
            created.append(scope)
        session.flush()
        return created

    def _serialize_certificate_scopes(self, scopes: list[CertificateScope]) -> list[dict[str, Any]]:
        return [
            {
                "id": scope.id,
                "scope_key": scope.scope_key,
                "scope_text": scope.scope_text,
                "language_code": scope.language_code,
                "sort_order": scope.sort_order,
            }
            for scope in sorted(scopes, key=lambda item: (item.sort_order, item.created_at, item.id))
        ]

    def _validate_certificate_case_link(
        self,
        *,
        site_id: str,
        case: Case | None,
        certificate_type: str,
        issuance_basis: str,
    ) -> None:
        if issuance_basis not in {"inspection_case", "administrative_no_inspection"}:
            raise HTTPException(status_code=422, detail="Unsupported certificate issuance basis.")
        if case is None and issuance_basis == "inspection_case":
            raise HTTPException(
                status_code=422,
                detail="inspection_case issuance requires a backing case_id.",
            )
        # Every Case-linked Certificate must preserve the canonical Case GxP.
        # Administrative issuance is not an exemption: read owners validate
        # Case/Certificate GxP identity regardless of issuance_basis.
        if case is not None and certificate_type != case.gxp_type:
            raise HTTPException(
                status_code=422,
                detail="Case-linked certificate_type must match the backing case gxp_type.",
            )
        if case is not None and case.site_id != site_id:
            raise HTTPException(
                status_code=422,
                detail="Case/site mismatch: case does not belong to the requested site.",
            )

    def _assert_case_certificate_eligibility(
        self,
        session: Session,
        *,
        case: Case,
        allow_states: set[CaseState],
        blocked_detail: str,
    ) -> None:
        if case.state not in allow_states:
            allowed_values = ", ".join(sorted(item.value for item in allow_states))
            raise HTTPException(
                status_code=409,
                detail=f"Case must be in one of [{allowed_values}] before certificate workflow can continue.",
            )
        if session.scalar(
            select(CaseCertificateNonissuanceDecision.id)
            .where(CaseCertificateNonissuanceDecision.case_id == case.id)
        ) is not None:
            raise HTTPException(status_code=409, detail="Case has an explicit non-issuance decision.")
        self._assert_latest_capa_accepted_if_present(session, case.id, blocked_detail=blocked_detail)

    def _assert_latest_capa_accepted_if_present(self, session: Session, case_id: str, *, blocked_detail: str) -> None:
        latest = self._latest_case_capa_cycle(session, case_id)
        if latest is not None and latest.status != CAPA_ACCEPTED_STATUS:
            raise HTTPException(status_code=409, detail=blocked_detail)

    def _load_latest_business_eligibility_version(
        self,
        session: Session,
        business_eligibility_certificate_id: str,
    ) -> BusinessEligibilityVersion:
        version = session.scalars(
            select(BusinessEligibilityVersion)
            .where(BusinessEligibilityVersion.business_eligibility_certificate_id == business_eligibility_certificate_id)
            .order_by(BusinessEligibilityVersion.version_no.desc())
        ).first()
        if version is None:
            raise HTTPException(status_code=409, detail="Business eligibility certificate has no persisted version.")
        return version

    def _replace_business_eligibility_links(
        self,
        session: Session,
        *,
        business_eligibility_version_id: str,
        linked_certificates: list[dict[str, Any]],
        site_id: str,
    ) -> list[BusinessEligibilityCertificateLink]:
        validated_links: list[tuple[str, str]] = []
        seen_certificate_ids: set[str] = set()
        for payload in linked_certificates:
            certificate_id = payload["certificate_id"]
            raw_link_role = payload.get("link_role")
            link_role = "source_certificate" if raw_link_role is None else raw_link_role
            if link_role not in BUSINESS_ELIGIBILITY_LINK_ROLES:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unsupported business eligibility link_role: {link_role}.",
                )
            if certificate_id in seen_certificate_ids:
                raise HTTPException(
                    status_code=422,
                    detail=f"Duplicate business eligibility linked certificate: {certificate_id}.",
                )
            seen_certificate_ids.add(certificate_id)
            # The DDK aggregate token does not invalidate a linked GxP
            # identity cached by this Session before a different transaction
            # reassigned its Site. Validate the canonical linked row.
            certificate = session.scalars(
                select(Certificate).where(Certificate.id == certificate_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if certificate is None:
                raise HTTPException(status_code=404, detail=f"Linked certificate {certificate_id} was not found.")
            if certificate.site_id != site_id:
                raise HTTPException(status_code=409, detail="Business eligibility linked certificate belongs to a different site.")
            self._certificate_line_identity(session, certificate)
            validated_links.append((certificate_id, link_role))

        existing = list(
            session.scalars(
                select(BusinessEligibilityCertificateLink).where(
                    BusinessEligibilityCertificateLink.business_eligibility_version_id == business_eligibility_version_id
                )
                .execution_options(populate_existing=True)
            )
        )
        for item in existing:
            session.delete(item)
        session.flush()

        created: list[BusinessEligibilityCertificateLink] = []
        for certificate_id, link_role in validated_links:
            link = BusinessEligibilityCertificateLink(
                business_eligibility_version_id=business_eligibility_version_id,
                certificate_id=certificate_id,
                link_role=link_role,
            )
            session.add(link)
            created.append(link)
        session.flush()
        return created

    def _serialize_business_eligibility_links(
        self,
        links: list[BusinessEligibilityCertificateLink],
    ) -> list[dict[str, Any]]:
        return [
            {
                "id": link.id,
                "certificate_id": link.certificate_id,
                "link_role": link.link_role,
            }
            for link in sorted(links, key=lambda item: (item.created_at, item.id))
        ]

    def _validate_team_members(self, members: list[dict[str, Any]]) -> None:
        if not members:
            raise HTTPException(status_code=422, detail="Inspection team must include at least one member.")
        for index, item in enumerate(members):
            try:
                validate_runtime_team_member(
                    inspector_profile_id=item.get("inspector_profile_id"),
                    person_id=item.get("person_id"),
                    participant_catalog_id=item.get("participant_catalog_id"),
                    identity_kind=item.get("identity_kind"),
                    role_code=item.get("role_code"),
                    sort_order=int(item.get("sort_order", 0)),
                )
            except (InspectionContractViolation, TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Inspection team member at index {index}: {exc}",
                ) from exc
        try:
            validate_unique_team_sort_orders(int(item.get("sort_order", 0)) for item in members)
        except (InspectionContractViolation, TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    def _validate_team_member_identities(self, session: Session, members: list[dict[str, Any]]) -> None:
        profile_ids = {str(item["inspector_profile_id"]) for item in members if item.get("inspector_profile_id")}
        person_ids = {str(item["person_id"]) for item in members if item.get("person_id")}
        profiles = {
            str(profile.id): profile
            for profile in session.scalars(select(InspectorProfile).where(InspectorProfile.id.in_(profile_ids)))
        } if profile_ids else {}
        existing_people = set(session.scalars(select(Person.id).where(Person.id.in_(person_ids)))) if person_ids else set()
        inspector_owned_person_ids = set(
            session.scalars(
                select(InspectorProfile.person_id).where(InspectorProfile.person_id.in_(person_ids))
            )
        ) if person_ids else set()
        missing_profiles = sorted(profile_ids - set(profiles))
        inactive_profiles = sorted(profile_id for profile_id, profile in profiles.items() if not profile.is_active)
        missing_people = sorted(person_ids - existing_people)
        if missing_profiles or missing_people:
            invalid = ", ".join([
                *(f"inspector_profile:{item}" for item in missing_profiles),
                *(f"person:{item}" for item in missing_people),
            ])
            raise HTTPException(status_code=422, detail=f"Inspection team contains unknown identity: {invalid}.")
        if inactive_profiles:
            raise HTTPException(
                status_code=422,
                detail=f"Inspection team contains inactive_inspector_profile: {', '.join(inactive_profiles)}.",
            )
        if inspector_owned_person_ids:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Inspection team person identity is inspector_profile-owned: "
                    f"{', '.join(sorted(inspector_owned_person_ids))}."
                ),
            )
        catalog_ids = {str(item["participant_catalog_id"]) for item in members if item.get("participant_catalog_id")}
        catalogs = {str(item.id): item for item in session.scalars(select(InspectionTeamParticipantCatalog).where(InspectionTeamParticipantCatalog.id.in_(catalog_ids)))} if catalog_ids else {}
        missing_catalogs = sorted(catalog_ids - set(catalogs))
        inactive_catalogs = sorted(key for key, item in catalogs.items() if not item.is_active or item.participant_kind != "ORGANIZATION_REPRESENTATIVE")
        if missing_catalogs or inactive_catalogs:
            raise HTTPException(status_code=422, detail=f"Inspection team contains invalid participant catalog: {', '.join(missing_catalogs + inactive_catalogs)}.")

    def _team_member_display_name(self, session: Session, item: dict[str, Any]) -> str:
        kind = item.get("identity_kind")
        if kind == "ORGANIZATION_REPRESENTATIVE":
            catalog = session.get(InspectionTeamParticipantCatalog, item.get("participant_catalog_id"))
            if catalog is None or not catalog.is_active:
                raise HTTPException(status_code=422, detail="Inspection team participant catalog is unavailable.")
            return catalog.display_name
        profile_id = item.get("inspector_profile_id")
        person_id = item.get("person_id")
        if profile_id:
            profile = session.get(InspectorProfile, profile_id)
            person = None if profile is None else session.get(Person, profile.person_id)
        else:
            person = session.get(Person, person_id) if person_id else None
        if person is None:
            raise HTTPException(status_code=422, detail="Inspection team identity has no canonical display name.")
        return person.display_name or person.full_name

    def _get_capa_cycle(self, session: Session, capa_cycle_id: str) -> CapaCycle:
        row = session.get(CapaCycle, capa_cycle_id)
        if row is None:
            raise HTTPException(status_code=404, detail="CAPA cycle not found.")
        return row

    def _assert_capa_has_no_dirty_legal_intents(
        self, session: Session, *, case_id: str, operation: str,
    ) -> None:
        """A CAPA flush must not persist separate edits to legal decisions."""
        for cached in tuple(session.dirty):
            if not isinstance(cached, (CaseCertificateNonissuanceDecision, Certificate)):
                continue
            original_cases = inspect(cached).attrs.case_id.history.deleted
            if (
                (cached.case_id == case_id or case_id in original_cases)
                and session.is_modified(cached, include_collections=False)
            ):
                label = (
                    "Non-issuance decision"
                    if isinstance(cached, CaseCertificateNonissuanceDecision)
                    else "Certificate"
                )
                raise HTTPException(
                    status_code=409,
                    detail=f"{label} has uncommitted changes; resolve draft before CAPA {operation}.",
                )

    def _assert_capa_has_no_pending_certificate_versions(
        self, session: Session, *, case_id: str, operation: str,
    ) -> None:
        """Never flush a separate GCN version draft through a CAPA mutation.

        The Case owner belongs to the Certificate, not the CertificateVersion.
        Inspect both original and current version parent when locally edited;
        query committed Certificate ownership inside caller's no_autoflush.
        """
        owner_by_certificate: dict[str, str | None] = {}

        def belongs_to_case(certificate_id: str | None) -> bool:
            if not certificate_id:
                return False
            if certificate_id not in owner_by_certificate:
                owner_by_certificate[certificate_id] = session.scalar(
                    select(Certificate.case_id).where(Certificate.id == certificate_id)
                )
            return owner_by_certificate[certificate_id] == case_id

        for pending in tuple(session.new):
            if (
                isinstance(pending, CertificateVersion)
                and belongs_to_case(pending.certificate_id)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Certificate version has uncommitted changes; resolve draft before CAPA {operation}.",
                )
        for cached in tuple(session.dirty):
            if not isinstance(cached, CertificateVersion):
                continue
            if not session.is_modified(cached, include_collections=False):
                continue
            original_parents = inspect(cached).attrs.certificate_id.history.deleted
            if belongs_to_case(cached.certificate_id) or any(
                belongs_to_case(parent) for parent in original_parents
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Certificate version has uncommitted changes; resolve draft before CAPA {operation}.",
                )
        # GCN scopes are owned by a version, then its Certificate, then Case.
        # Resolve committed canonical UUID lineage; never infer from labels or
        # let a CAPA flush save an independent scope edit.
        certificate_by_version: dict[str, str | None] = {}

        def scope_belongs_to_case(version_id: str | None) -> bool:
            if not version_id:
                return False
            if version_id not in certificate_by_version:
                certificate_by_version[version_id] = session.scalar(
                    select(CertificateVersion.certificate_id)
                    .where(CertificateVersion.id == version_id)
                )
            return belongs_to_case(certificate_by_version[version_id])

        for pending in tuple(session.new):
            if (
                isinstance(pending, CertificateScope)
                and scope_belongs_to_case(pending.certificate_version_id)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Certificate scope has uncommitted changes; resolve draft before CAPA {operation}.",
                )
        for cached in tuple(session.dirty):
            if not isinstance(cached, CertificateScope):
                continue
            if not session.is_modified(cached, include_collections=False):
                continue
            original_versions = inspect(cached).attrs.certificate_version_id.history.deleted
            if scope_belongs_to_case(cached.certificate_version_id) or any(
                scope_belongs_to_case(parent) for parent in original_versions
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Certificate scope has uncommitted changes; resolve draft before CAPA {operation}.",
                )

    def _lock_capa_parent_then_refresh(
        self, session: Session, *, capa_cycle_id: str, operation: str,
    ) -> CapaCycle:
        """Serialize child mutation against terminal Case owner transitions."""
        # A long-lived Session may have cached a child before its owning
        # Case FK was changed by another transaction. Never trust the cached
        # relationship to decide which Case lock protects this mutation.
        # This admission path runs before any intentional CAPA mutation.
        # Reused Sessions may carry unrelated drafts and pending inserts;
        # neither owner verification nor row locks may implicitly flush them.
        with session.no_autoflush:
            cached_cycle = self._get_capa_cycle(session, capa_cycle_id)
            # populate_existing would otherwise silently discard an operator's
            # uncommitted CAPA edit. Reject instead of refreshing that draft.
            if session.is_modified(cached_cycle, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="CAPA cycle has uncommitted changes; resolve the draft before mutation.",
                )
            case_id = session.scalar(
                select(CapaCycle.case_id).where(CapaCycle.id == capa_cycle_id)
            )
            if case_id is None:
                raise HTTPException(status_code=404, detail="CAPA cycle not found.")
            if cached_cycle.case_id != case_id:
                raise HTTPException(status_code=409, detail="CAPA cycle Case owner changed; reload canonical cycle.")
            # _lock_case() refreshes the cached parent using populate_existing;
            # reject local edits first, rather than silently losing a Case draft.
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before CAPA mutation.",
                )
            # Update/submit/assess subsequently query the latest CAPA round
            # outside this no-autoflush admission. A separate new, unsubmitted
            # cycle for the same Case would otherwise be flushed by that
            # query, silently persisting the operator's pending draft.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == case_id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before mutation.",
                    )
            # A pending DELETE of this or another CAPA round must not be
            # flushed along with update/submit/assess. Preserving the
            # historical cycle is more important than accepting a mutation
            # while the operator Session contains an uncommitted deletion.
            for deleted in tuple(session.deleted):
                if isinstance(deleted, CapaCycle) and deleted.case_id == case_id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before mutation.",
                    )
            # A different cached cycle may also be dirty: protect that draft
            # before populate_existing, even when the target is older.
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, CapaCycle)
                    and cached.case_id == case_id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before mutation.",
                    )
            # A separate, unsubmitted InspectionOutcome intent must not be
            # flushed by the latest-round SELECT or CAPA audit. Match both
            # pending rows and edited rows, including an original Case owner
            # when the operator locally changed the foreign key.
            for pending in tuple(session.new):
                if isinstance(pending, InspectionOutcome) and pending.case_id == case_id:
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before CAPA mutation.",
                    )
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionOutcome):
                    continue
                original_cases = inspect(cached).attrs.case_id.history.deleted
                if (
                    (cached.case_id == case_id or case_id in original_cases)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before CAPA mutation.",
                    )
            # An unsubmitted legal refusal is a different mutation intent.
            # CAPA update/submit/assess must never autoflush a same-Case
            # decision before its authoritative recording operation.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, CaseCertificateNonissuanceDecision)
                    and pending.case_id == case_id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Non-issuance decision has uncommitted changes; resolve draft before CAPA mutation.",
                    )
            # An unsubmitted certificate candidate is a separate legal
            # issuance intent, not a side effect of CAPA update/submit/assess.
            for pending in tuple(session.new):
                if isinstance(pending, Certificate) and pending.case_id == case_id:
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate has uncommitted changes; resolve draft before CAPA mutation.",
                    )
            # CAPA update/submit/assess may flush the entire Session.
            # A staged or edited PCT/CT round is a separate operator intent;
            # do not persist it through CAPA or overwrite a cached draft.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, InspectionApprovalSubmission)
                    and pending.case_id == case_id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before CAPA mutation.",
                    )
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionApprovalSubmission):
                    continue
                original_cases = inspect(cached).attrs.case_id.history.deleted
                if (
                    (cached.case_id == case_id or case_id in original_cases)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before CAPA mutation.",
                    )
            self._assert_capa_has_no_dirty_legal_intents(
                session, case_id=case_id, operation="mutation",
            )
            self._assert_capa_has_no_pending_certificate_versions(
                session, case_id=case_id, operation="mutation",
            )
            parent = self._lock_case(session, case_id)
            self._assert_case_not_terminal(parent, operation=operation)
            cycle = session.scalars(
                select(CapaCycle).where(CapaCycle.id == capa_cycle_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if cycle is None:
                raise HTTPException(status_code=404, detail="CAPA cycle not found.")
            if cycle.case_id != parent.id:
                raise HTTPException(status_code=409, detail="CAPA cycle Case owner changed; reload canonical cycle.")
            return cycle

    def _site_has_gxp_context(
        self,
        session: Session,
        *,
        site_id: str,
        gxp_type: str,
        line_code: str | None,
        production_line_id: str | None = None,
    ) -> bool:
        if production_line_id is not None:
            return session.scalars(
                select(Case.id).where(
                    Case.site_id == site_id,
                    Case.gxp_type == gxp_type,
                    Case.production_line_id == production_line_id,
                )
            ).first() is not None or session.scalars(
                select(Certificate.id).where(
                    Certificate.site_id == site_id,
                    Certificate.certificate_type == gxp_type,
                    Certificate.latest_flag.is_(True),
                    Certificate.production_line_id == production_line_id,
                    self._certificate_valid_linked_case_sql(),
                )
            ).first() is not None
        normalized_line_code = self._normalize_line_code(line_code)
        case_match = session.scalars(
            select(Case.id).where(
                Case.site_id == site_id,
                Case.gxp_type == gxp_type,
                Case.production_line_id.is_(None),
                func.nullif(func.trim(Case.scope_code), "") == normalized_line_code,
            )
        ).first()
        if case_match is not None:
            return True
        certificate_match = session.scalars(
            select(Certificate.id).where(
                Certificate.site_id == site_id,
                Certificate.certificate_type == gxp_type,
                Certificate.latest_flag.is_(True),
                Certificate.production_line_id.is_(None),
                self._certificate_valid_linked_case_sql(),
                self._certificate_effective_line_sql() == normalized_line_code,
            )
        ).first()
        return certificate_match is not None

    def _find_open_context_case(
        self,
        session: Session,
        *,
        site_id: str,
        gxp_type: str,
        line_code: str | None,
        production_line_id: str | None = None,
    ) -> Case | None:
        normalized_line_code = self._normalize_line_code(line_code)
        identity_clause = (
            Case.production_line_id == production_line_id
            if production_line_id is not None
            else and_(Case.production_line_id.is_(None), func.nullif(func.trim(Case.scope_code), "") == normalized_line_code)
        )
        return session.scalars(
            select(Case)
            .where(
                Case.site_id == site_id,
                Case.gxp_type == gxp_type,
                identity_clause,
                Case.state.in_(tuple(OPEN_CASE_STATES)),
            )
            .order_by(Case.created_at.desc(), Case.id.desc())
        ).first()

    def _validate_create_inspection_case_context(
        self,
        session: Session,
        *,
        site_id: str,
        gxp_type: str,
        line_code: str | None,
        production_line_id: str | None = None,
    ) -> tuple[str, str | None, ProductionLine | None]:
        normalized_gxp_type = str(gxp_type or "").strip()
        if normalized_gxp_type not in SUPPORTED_CASE_GXP_TYPES:
            raise HTTPException(status_code=422, detail="Unsupported GxP context for reassessment creation.")
        normalized_line_code = self._normalize_line_code(line_code)
        # Site lock alone cannot make an already cached ProductionLine canonical.
        # Lock and refresh the line before validating its Site and code, so an
        # independently committed reparent or rename cannot create a Case under
        # a stale line identity.
        line = None if production_line_id is None else session.scalars(
            select(ProductionLine).where(ProductionLine.id == production_line_id)
            .with_for_update(of=ProductionLine)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if production_line_id is not None:
            if line is None or line.site_id != site_id:
                raise HTTPException(status_code=422, detail="Selected ProductionLine does not belong to this site.")
            if normalized_line_code is not None and normalized_line_code != line.code:
                raise HTTPException(status_code=422, detail="line_code does not match the selected canonical ProductionLine.")
        elif normalized_line_code is not None:
            raise HTTPException(status_code=422, detail="Canonical ProductionLine identity has not been resolved for this legacy line context.")
        if not self._site_has_gxp_context(
            session,
            site_id=site_id,
            gxp_type=normalized_gxp_type,
            line_code=normalized_line_code,
            production_line_id=production_line_id,
        ):
            raise HTTPException(
                status_code=422,
                detail="Selected facility/GxP/line context is not an authoritative existing context for reassessment creation.",
            )
        return normalized_gxp_type, (None if line is None else line.code), line

    def _initial_case_context_occupied(
        self, session: Session, *, site_id: str, gxp_type: str,
        production_line_id: str | None,
    ) -> bool:
        """Any historical Case or GxP Certificate is prior context.

        The reassessment projection deliberately uses *current* Certificate
        rows; a genuinely first Case must additionally reject historical,
        non-latest GCN rows. Canonical UUID identity takes precedence over
        matching legacy code text.
        """
        case_identity = (
            Case.production_line_id == production_line_id
            if production_line_id is not None
            else and_(
                Case.production_line_id.is_(None),
                func.nullif(func.trim(Case.scope_code), "").is_(None),
            )
        )
        if session.scalar(
            select(Case.id).where(
                Case.site_id == site_id, Case.gxp_type == gxp_type, case_identity,
            )
        ) is not None:
            return True
        certificate_identity = (
            Certificate.production_line_id == production_line_id
            if production_line_id is not None
            else and_(
                Certificate.production_line_id.is_(None),
                self._certificate_effective_line_sql().is_(None),
            )
        )
        return session.scalar(
            select(Certificate.id).where(
                Certificate.site_id == site_id,
                Certificate.certificate_type == gxp_type,
                certificate_identity,
            )
        ) is not None

    def get_create_initial_case_action_readiness(
        self, session: Session, *, site_id: str, gxp_type: str | None,
        line_code: str | None, production_line_id: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Projection for the first Case in one explicit Site/GxP/line context."""
        permissions = [CREATE_INSPECTION_CASE_PERMISSION]
        outcome = {
            "action_key": "create_initial_case",
            "label": "Hồ sơ mới",
            "required_permissions": permissions,
        }
        if CREATE_INSPECTION_CASE_PERMISSION not in user.permissions:
            return {**outcome, "readiness_status": "forbidden", "detail": "Không có quyền tạo hồ sơ mới."}
        if gxp_type is None or str(gxp_type).strip() not in SUPPORTED_CASE_GXP_TYPES:
            return {**outcome, "readiness_status": "unavailable", "detail": "Chọn loại GxP được hỗ trợ (GMP/GLP/GMPbb)."}
        if self._normalize_line_code(line_code) is not None and production_line_id is None:
            return {**outcome, "readiness_status": "unavailable", "detail": "Mã dây chuyền legacy không phải định danh ProductionLine canonical."}
        # Advisory readiness must only inspect committed owner values. Never
        # flush unrelated operator drafts or refresh their cached ORM objects.
        with session.no_autoflush:
            site = session.execute(
                select(Site.id, Site.company_id).where(Site.id == site_id)
            ).one_or_none()
            if site is None:
                return {**outcome, "readiness_status": "unavailable", "detail": "Cơ sở không tồn tại."}
            company_inactive = session.scalar(
                select(Company.is_inactive).where(Company.id == site.company_id)
            )
            if company_inactive is None or company_inactive:
                return {**outcome, "readiness_status": "unavailable", "detail": "Công ty sở hữu không tồn tại hoặc đã ngừng hoạt động."}
            if production_line_id is not None:
                line = session.execute(
                    select(ProductionLine.site_id, ProductionLine.code)
                    .where(ProductionLine.id == production_line_id)
                ).one_or_none()
                if line is None or line.site_id != site.id:
                    return {**outcome, "readiness_status": "unavailable", "detail": "ProductionLine UUID không thuộc cơ sở đã chọn."}
                if self._normalize_line_code(line_code) not in (None, line.code):
                    return {**outcome, "readiness_status": "unavailable", "detail": "Mã dây chuyền không khớp ProductionLine UUID."}
            if self._initial_case_context_occupied(
                session, site_id=site.id, gxp_type=str(gxp_type).strip(),
                production_line_id=production_line_id,
            ):
                return {**outcome, "readiness_status": "conflict", "detail": "Đã có Case hoặc GCN trong ngữ cảnh này; không phải hồ sơ đầu tiên."}
            return {**outcome, "readiness_status": "available", "detail": "Có thể tạo Case nháp mới, không sao chép dữ liệu từ Case cũ hoặc KHKT."}

    def create_initial_inspection_case(
        self, session: Session, *, site_id: str, case_id: str,
        gxp_type: str, production_line_id: str | None,
        inspection_type: str, applicable_standard: str | None,
        reason: str, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """First canonical Case in a new Site/GxP/physical-line context.

        Does not copy a legacy Case, assessment, KHKT, evaluation scope,
        Certificate or any unrelated Site/GxP context. UUID4 is supplied
        before POST; a lost response is resolved via GET /cases/{case_id}.
        """
        require_permissions(user, {"case.edit"})
        if gxp_type not in SUPPORTED_CASE_GXP_TYPES:
            raise HTTPException(status_code=422, detail="Unsupported GxP type for initial Case creation.")
        normalized_type = self._facility_master_required_text(
            inspection_type, field="inspection_type", limit=255,
        )
        if normalized_type.casefold() == REASSESSMENT_INSPECTION_TYPE.casefold():
            raise HTTPException(status_code=422, detail="Use the reassessment Case workflow for inspection type Tái.")
        normalized_reason = self._facility_master_required_text(reason, field="reason", limit=10000)
        normalized_standard = self._facility_master_optional_text(
            applicable_standard, field="applicable_standard", limit=255,
        )
        # Site locking/refreshing may flush any pending Session object.
        # Reject independent intents before the first possible owner read.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="initial Case creation")
        site = self._lock_site(session, site_id)
        # A Session may cache the Site before another writer changes its owner.
        # Refresh after the Site lock; do not trust the cached company_id.
        session.refresh(site)
        # Serialize initial Case admission with concurrent Company deactivation.
        # Lock order is Site -> Company, matching physical-line creation.
        company = session.scalars(
            select(Company).where(Company.id == site.company_id)
            .with_for_update(of=Company)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if company is None or company.is_inactive:
            raise HTTPException(status_code=409, detail="Site owning Company is missing or inactive.")
        # Refresh the physical line under lock before any new Case owner exists.
        line = None
        if production_line_id is not None:
            line = session.scalars(
                select(ProductionLine).where(ProductionLine.id == production_line_id)
                .with_for_update(of=ProductionLine)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if line is None or line.site_id != site.id:
                raise HTTPException(status_code=422, detail="Selected ProductionLine UUID is not owned by this Site.")
        if session.scalar(select(Case.id).where(Case.id == case_id)) is not None:
            raise HTTPException(status_code=409, detail="Case UUID already exists; resolve unknown POST via canonical GET.")
        if self._initial_case_context_occupied(
            session, site_id=site.id, gxp_type=gxp_type,
            production_line_id=production_line_id,
        ):
            raise HTTPException(
                status_code=409,
                detail="Existing Case or Certificate belongs to this Site/GxP/line context; use a separately admitted workflow.",
            )
        actor = self._get_or_create_app_user(session, user)
        case = Case(
            id=case_id, site_id=site.id, gxp_type=gxp_type,
            production_line_id=None if line is None else line.id,
            # Compatibility scope_code is varchar(32); physical code may be 64.
            # The immutable UUID FK remains authoritative for longer codes.
            scope_code=None if line is None or len(line.code) > 32 else line.code,
            inspection_type=normalized_type, applicable_standard=normalized_standard,
            state=CaseState.DRAFT, opened_year=None,
            legacy_inspection_id=None, legacy_inspection_code=None,
        )
        session.add(case)
        session.flush()
        after = {
            "case_id": case.id, "site_id": case.site_id,
            "gxp_type": case.gxp_type, "production_line_id": case.production_line_id,
            "line_code": None if line is None else line.code, "inspection_type": case.inspection_type,
            "applicable_standard": case.applicable_standard, "state": case.state.value,
            "row_version": case.row_version, "legacy_inspection_id": None,
            "legacy_inspection_code": None,
        }
        audit = self._write_audit_event(
            session, actor=actor, entity_type="case", entity_id=case.id,
            action="case.create_initial_case",
            payload={"site_id": site.id, "case_id": case.id, "gxp_type": gxp_type, "production_line_id": case.production_line_id},
            after=after, reason=normalized_reason,
        )
        return {**after, "audit_event_id": audit.id}

    def get_create_reassessment_case_action_readiness(
        self,
        session: Session,
        *,
        site_id: str,
        gxp_type: str | None,
        line_code: str | None,
        production_line_id: str | None = None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        required_permissions = [CREATE_INSPECTION_CASE_PERMISSION]
        normalized_gxp_type = str(gxp_type or "").strip() or None
        normalized_line_code = self._normalize_line_code(line_code)
        if production_line_id is None and normalized_line_code is not None:
            return {"action_key": "create_reassessment_case", "label": "Tái đánh giá", "readiness_status": "unavailable", "detail": "Canonical ProductionLine identity has not been resolved for this legacy line context.", "required_permissions": required_permissions}
        if normalized_gxp_type is None:
            return {
                "action_key": "create_reassessment_case",
                "label": "Tái đánh giá",
                "readiness_status": "unavailable",
                "detail": "Chọn một ngữ cảnh GxP cụ thể trước khi tạo hồ sơ tái đánh giá.",
                "required_permissions": required_permissions,
            }
        if CREATE_INSPECTION_CASE_PERMISSION not in user.permissions:
            return {
                "action_key": "create_reassessment_case",
                "label": "Tái đánh giá",
                "readiness_status": "forbidden",
                "detail": "Tài khoản hiện tại không có quyền tạo hồ sơ tái đánh giá.",
                "required_permissions": required_permissions,
            }
        if normalized_gxp_type not in SUPPORTED_CASE_GXP_TYPES:
            return {
                "action_key": "create_reassessment_case",
                "label": "Tái đánh giá",
                "readiness_status": "unavailable",
                "detail": "Ngữ cảnh GxP đã chọn không hỗ trợ tạo hồ sơ tái đánh giá mới.",
                "required_permissions": required_permissions,
            }
        # Owner context/readiness is a persisted advisory projection, not a
        # mutation: no autoflush and no identity-map refresh of active drafts.
        with session.no_autoflush:
            if production_line_id is not None:
                # Readiness is a projection, not mutation admission, but must
                # still report the latest committed ProductionLine Site/code.
                # The creator may have cached this ORM identity before reparenting.
                line = session.execute(
                    select(ProductionLine.site_id, ProductionLine.code)
                    .where(ProductionLine.id == production_line_id)
                ).one_or_none()
                if line is None or line.site_id != site_id:
                    return {
                        "action_key": "create_reassessment_case",
                        "label": "Tái đánh giá",
                        "readiness_status": "unavailable",
                        "detail": "Selected ProductionLine does not belong to this site.",
                        "required_permissions": required_permissions,
                    }
                if normalized_line_code is not None and normalized_line_code != line.code:
                    return {
                        "action_key": "create_reassessment_case",
                        "label": "Tái đánh giá",
                        "readiness_status": "unavailable",
                        "detail": "line_code does not match the selected canonical ProductionLine.",
                        "required_permissions": required_permissions,
                    }
            if not self._site_has_gxp_context(
                session,
                site_id=site_id,
                gxp_type=normalized_gxp_type,
                line_code=normalized_line_code,
                production_line_id=production_line_id,
            ):
                return {
                    "action_key": "create_reassessment_case",
                    "label": "Tái đánh giá",
                    "readiness_status": "unavailable",
                    "detail": "Ngữ cảnh cơ sở/GxP/dây chuyền đã chọn không khớp với context authoritative hiện có để tái đánh giá.",
                    "required_permissions": required_permissions,
                }
            existing_case = self._find_open_context_case(
                session,
                site_id=site_id,
                gxp_type=normalized_gxp_type,
                line_code=normalized_line_code,
                production_line_id=production_line_id,
            )
            if existing_case is not None:
                return {
                    "action_key": "create_reassessment_case",
                    "label": "Tái đánh giá",
                    "readiness_status": "conflict",
                    "detail": "Đã có một hồ sơ tái đánh giá chưa kết thúc cho đúng cơ sở/GxP/dây chuyền này.",
                    "required_permissions": required_permissions,
                }
            return {
                "action_key": "create_reassessment_case",
                "label": "Tái đánh giá",
                "readiness_status": "available",
                "detail": "Có thể tạo hồ sơ tái đánh giá mới cho đúng ngữ cảnh cơ sở/GxP/dây chuyền đang chọn.",
                "required_permissions": required_permissions,
            }

    def _get_change_request(self, session: Session, change_request_id: str) -> ChangeRequest:
        row = session.get(ChangeRequest, change_request_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Change request not found.")
        return row

    @staticmethod
    def _serialize_change_request_mutation(
        row: ChangeRequest,
        *,
        audit_event_id: str,
        change_detail_id: str | None = None,
        change_approval_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            "change_request_id": row.id,
            "row_version": row.row_version,
            "state": row.state.value,
            "audit_event_id": audit_event_id,
            "change_detail_id": change_detail_id,
            "change_approval_id": change_approval_id,
        }

    @staticmethod
    def _facility_master_required_text(value: str | None, *, field: str, limit: int) -> str:
        normalized = str(value or "").strip()
        if not normalized or len(normalized) > limit:
            raise HTTPException(
                status_code=422, detail=f"{field} must contain 1 to {limit} characters."
            )
        return normalized

    @staticmethod
    def _facility_master_optional_text(value: str | None, *, field: str, limit: int) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if len(normalized) > limit:
            raise HTTPException(status_code=422, detail=f"{field} exceeds {limit} characters.")
        return normalized

    def create_company_master(
        self, session: Session, *, company_id: str, legal_name: str,
        legal_address: str, english_name: str | None, short_name: str | None,
        legal_address_en: str | None, reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Explicit new Company identity; no name-based deduplication.

        UUID v4 is client-generated before the first POST. If response delivery
        fails, the operator reads canonical GET /companies/{id}; do not replay.
        """
        # Enforce the HTTP case.edit entitlement at the service mutation owner.
        # A direct/internal caller must not validate/probe identities or flush
        # a pending draft when it is not authorized to create a master.
        require_permissions(user, {"case.edit"})
        normalized = {
            "legal_name": self._facility_master_required_text(legal_name, field="legal_name", limit=512),
            "legal_address": self._facility_master_required_text(legal_address, field="legal_address", limit=10000),
            "english_name": self._facility_master_optional_text(english_name, field="english_name", limit=512),
            "short_name": self._facility_master_optional_text(short_name, field="short_name", limit=128),
            "legal_address_en": self._facility_master_optional_text(legal_address_en, field="legal_address_en", limit=10000),
        }
        # A Company create may flush the entire Session, not just its new
        # master row. Reject independent Case/Site drafts before any SELECT
        # can autoflush them during UUID admission.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="company creation")
            if session.scalar(select(Company.id).where(Company.id == company_id)) is not None:
                raise HTTPException(status_code=409, detail="Company UUID already exists; resolve the original POST with canonical GET.")
        actor = self._get_or_create_app_user(session, user)
        company = Company(id=company_id, **normalized, is_inactive=False)
        session.add(company)
        session.flush()
        audit = self._write_audit_event(
            session, actor=actor, entity_type="company", entity_id=company.id,
            action="company.create", payload={"company_id": company.id, **normalized},
            after={"company_id": company.id, **normalized, "legacy_company_id": None, "is_inactive": False},
            reason=reason,
        )
        return {
            "id": company.id, "legacy_company_id": None, **normalized,
            "is_inactive": company.is_inactive, "audit_event_id": audit.id,
        }

    def create_site_master(
        self, session: Session, *, company_id: str, site_id: str,
        site_name: str, site_address: str, site_name_en: str | None,
        site_address_en: str | None, province_name: str | None,
        short_name: str | None, reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Create a Site under an explicitly selected active Company owner.

        Does not fabricate GxP registration, ProductionLine or inspection Case.
        """
        # Enforce the HTTP case.edit entitlement at the service mutation owner.
        # A direct/internal caller must not validate/probe identities or flush
        # a pending draft when it is not authorized to create a master.
        require_permissions(user, {"case.edit"})
        normalized = {
            "site_name": self._facility_master_required_text(site_name, field="site_name", limit=512),
            "site_address": self._facility_master_required_text(site_address, field="site_address", limit=10000),
            "site_name_en": self._facility_master_optional_text(site_name_en, field="site_name_en", limit=512),
            "site_address_en": self._facility_master_optional_text(site_address_en, field="site_address_en", limit=10000),
            "province_name": self._facility_master_optional_text(province_name, field="province_name", limit=255),
            "short_name": self._facility_master_optional_text(short_name, field="short_name", limit=255),
        }
        # The Company lock and populate_existing refresh must not autoflush
        # or discard independent operator drafts. Fence the whole Session
        # before resolving the canonical Company owner or new Site UUID.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="site creation")
            company = session.scalars(
                select(Company).where(Company.id == company_id)
                .with_for_update(of=Company).execution_options(populate_existing=True)
            ).one_or_none()
            if company is None:
                raise HTTPException(status_code=404, detail="Company not found.")
            if company.is_inactive:
                raise HTTPException(status_code=409, detail="Cannot create a Site under an inactive Company.")
            if session.scalar(select(Site.id).where(Site.id == site_id)) is not None:
                raise HTTPException(status_code=409, detail="Site UUID already exists; resolve the original POST with canonical GET.")
        actor = self._get_or_create_app_user(session, user)
        site = Site(id=site_id, company_id=company.id, **normalized)
        session.add(site)
        session.flush()
        audit = self._write_audit_event(
            session, actor=actor, entity_type="site", entity_id=site.id,
            action="site.create",
            payload={"site_id": site.id, "company_id": company.id, **normalized},
            after={"site_id": site.id, "company_id": company.id, **normalized, "legacy_site_id": None},
            reason=reason,
        )
        return {
            "id": site.id, "legacy_site_id": None,
            "company_id": company.id, **normalized, "audit_event_id": audit.id,
        }


    @staticmethod
    def _reviewed_master_changes(
        *,
        expected: dict[str, Any],
        changes: dict[str, Any],
        required_fields: dict[str, int],
        optional_fields: dict[str, int],
        owner_snapshot: dict[str, Any],
        operation: str,
    ) -> dict[str, Any]:
        """Compare a complete canonical GET snapshot; do not invent a row version.

        Company/Site are legacy-backed identities without row_version. Compare
        the full editable profile under the row lock, not only edited fields.
        """
        if set(expected) != set(owner_snapshot):
            raise HTTPException(status_code=422, detail=f"{operation} requires a complete canonical profile precondition.")
        if not changes or any(k not in required_fields and k not in optional_fields for k in changes):
            raise HTTPException(status_code=422, detail=f"{operation} contains no editable profile fields or an unsupported change.")
        if any(expected[key] != persisted for key, persisted in owner_snapshot.items()):
            raise HTTPException(status_code=409, detail=f"{operation} has changed since it was reviewed; reload canonical profile.")
        normalized: dict[str, Any] = {}
        for key, value in changes.items():
            if key in required_fields:
                normalized[key] = CaseWorkflowService._facility_master_required_text(
                    value, field=key, limit=required_fields[key],
                )
            else:
                normalized[key] = CaseWorkflowService._facility_master_optional_text(
                    value, field=key, limit=optional_fields[key],
                )
        if not any(owner_snapshot[key] != value for key, value in normalized.items()):
            raise HTTPException(status_code=422, detail=f"{operation} has no effective changes.")
        return normalized

    def update_company_master(
        self, session: Session, *, company_id: str,
        expected: dict[str, Any], changes: dict[str, Any],
        reason: str, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Correct registered Company fields; not an ownership/deactivation API."""
        require_permissions(user, {"case.edit"})
        normalized_reason = self._facility_master_required_text(
            reason, field="reason", limit=10000,
        )
        required_fields = {"legal_name": 512, "legal_address": 10000}
        optional_fields = {"english_name": 512, "short_name": 128, "legal_address_en": 10000}
        if not changes or any(key not in required_fields and key not in optional_fields for key in changes):
            raise HTTPException(status_code=422, detail="Company correction may only change editable profile fields.")
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="company profile correction")
            company = session.scalars(
                select(Company).where(Company.id == company_id)
                .with_for_update(of=Company).execution_options(populate_existing=True)
            ).one_or_none()
            if company is None:
                raise HTTPException(status_code=404, detail="Company not found.")
            fields = tuple(required_fields) + tuple(optional_fields) + ("is_inactive",)
            before = {key: getattr(company, key) for key in fields}
            normalized = self._reviewed_master_changes(
                expected=expected, changes=changes,
                required_fields=required_fields, optional_fields=optional_fields,
                owner_snapshot=before, operation="Company profile",
            )
        actor = self._get_or_create_app_user(session, user)
        for key, value in normalized.items():
            setattr(company, key, value)
        after = {key: getattr(company, key) for key in fields}
        audit = self._write_audit_event(
            session, actor=actor, entity_type="company", entity_id=company.id,
            action="company.update",
            payload={"company_id": company.id, "changed_keys": sorted(normalized)},
            before=before, after=after, reason=normalized_reason,
        )
        session.flush()
        return {
            "id": company.id, "legacy_company_id": company.legacy_company_id,
            **after, "audit_event_id": audit.id,
        }

    def update_site_master(
        self, session: Session, *, site_id: str,
        expected: dict[str, Any], changes: dict[str, Any],
        reason: str, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Correct registered Site fields without altering its Company identity."""
        require_permissions(user, {"case.edit"})
        normalized_reason = self._facility_master_required_text(
            reason, field="reason", limit=10000,
        )
        required_fields = {"site_name": 512, "site_address": 10000}
        optional_fields = {
            "site_name_en": 512, "site_address_en": 10000,
            "province_name": 255, "short_name": 255,
        }
        if not changes or any(key not in required_fields and key not in optional_fields for key in changes):
            raise HTTPException(status_code=422, detail="Site correction may only change editable profile fields.")
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="site profile correction")
            site = session.scalars(
                select(Site).where(Site.id == site_id)
                .with_for_update(of=Site).execution_options(populate_existing=True)
            ).one_or_none()
            if site is None:
                raise HTTPException(status_code=404, detail="Site not found.")
            fields = ("company_id",) + tuple(required_fields) + tuple(optional_fields)
            before = {key: getattr(site, key) for key in fields}
            normalized = self._reviewed_master_changes(
                expected=expected, changes=changes,
                required_fields=required_fields, optional_fields=optional_fields,
                owner_snapshot=before, operation="Site profile",
            )
            # Company read is explicitly locked against an in-flight deactivation.
            company = session.scalars(
                select(Company).where(Company.id == site.company_id)
                .with_for_update(of=Company).execution_options(populate_existing=True)
            ).one_or_none()
            if company is None or company.is_inactive:
                raise HTTPException(status_code=409, detail="Site owning Company is missing or inactive.")
        actor = self._get_or_create_app_user(session, user)
        for key, value in normalized.items():
            setattr(site, key, value)
        after = {key: getattr(site, key) for key in fields}
        audit = self._write_audit_event(
            session, actor=actor, entity_type="site", entity_id=site.id,
            action="site.update",
            payload={"site_id": site.id, "company_id": site.company_id, "changed_keys": sorted(normalized)},
            before=before, after=after, reason=normalized_reason,
        )
        session.flush()
        return {
            "id": site.id, "legacy_site_id": site.legacy_site_id,
            **after, "audit_event_id": audit.id,
        }

    def create_production_line_master(
        self, session: Session, *, site_id: str, production_line_id: str,
        code: str, effective_from: date, effective_to: date | None,
        physical_identity_evidence_reference: str, reason: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Register an explicitly evidenced physical line without legacy inference.

        This is NOT the reviewed B6J legacy population writer, transformation
        admission, regulatory scope owner, or Case/Certificate linkage.
        Stable client-generated UUID v4 is the only replay/recovery identity.
        """
        # Enforce the HTTP case.edit entitlement at the service mutation owner.
        # A direct/internal caller must not validate/probe identities or flush
        # a pending draft when it is not authorized to create a master.
        require_permissions(user, {"case.edit"})
        normalized_code = self._facility_master_required_text(code, field="code", limit=64)
        reference = self._facility_master_required_text(
            physical_identity_evidence_reference,
            field="physical_identity_evidence_reference", limit=512,
        )
        normalized_reason = self._facility_master_required_text(reason, field="reason", limit=10000)
        if effective_to is not None and effective_from >= effective_to:
            raise HTTPException(status_code=422, detail="effective_to must be after effective_from.")
        # Locking/refreshing the Site is an ORM query that can autoflush a
        # foreign Case draft. Fence the whole Session before that owner read.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="production line creation")
        # Site lock serializes new line creation with Site owner changes.
        site = session.scalars(
            select(Site).where(Site.id == site_id)
            .with_for_update(of=Site).execution_options(populate_existing=True)
        ).one_or_none()
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found.")
        # The Site lock protects its owner link; lock the Company row as well
        # so deactivation cannot race between the check and line insertion.
        company = session.scalars(
            select(Company).where(Company.id == site.company_id)
            .with_for_update(of=Company)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if company is None or company.is_inactive:
            raise HTTPException(status_code=409, detail="Site's owning Company is missing or inactive.")
        if session.scalar(
            select(ProductionLine.id).where(ProductionLine.id == production_line_id)
        ) is not None:
            raise HTTPException(
                status_code=409,
                detail="ProductionLine UUID already exists; resolve the original POST via canonical GET.",
            )
        # No Site+code uniqueness or automatic legacy matching: codes are
        # compatibility labels, NOT physical identity, lineage, or GxP owners.
        actor = self._get_or_create_app_user(session, user)
        line = ProductionLine(
            id=production_line_id, site_id=site.id, code=normalized_code,
            effective_from=effective_from, effective_to=effective_to,
        )
        session.add(line)
        session.flush()
        audit = self._write_audit_event(
            session, actor=actor, entity_type="production_line", entity_id=line.id,
            action="production_line.create",
            payload={
                "site_id": site.id, "production_line_id": line.id, "code": line.code,
                "effective_from": effective_from.isoformat(),
                "effective_to": None if effective_to is None else effective_to.isoformat(),
                "physical_identity_evidence_reference": reference,
            },
            after={
                "id": line.id, "site_id": site.id, "code": line.code,
                "effective_from": effective_from.isoformat(),
                "effective_to": None if effective_to is None else effective_to.isoformat(),
                "row_version": line.row_version,
                "physical_identity_evidence_reference": reference,
            },
            reason=normalized_reason,
        )
        return {
            "id": line.id, "site_id": line.site_id, "code": line.code,
            "effective_from": line.effective_from, "effective_to": line.effective_to,
            "row_version": line.row_version, "audit_event_id": audit.id,
        }

    def get_create_change_request_action_readiness(
        self,
        session: Session,
        *,
        site_id: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        required_permissions = [CHANGE_REQUEST_EDIT_PERMISSION]
        # Readiness is advisory: inspect persisted Site identity without
        # flushing drafts or relying on an already-cached ORM Site object.
        # The POST rechecks under its authoritative Site owner lock.
        with session.no_autoflush:
            site_exists = session.scalar(
                select(Site.id).where(Site.id == site_id)
            ) is not None
        if not site_exists:
            return {
                "action_key": "create_change_request",
                "label": "Thay đổi",
                "readiness_status": "unavailable",
                "detail": "Cơ sở không tồn tại.",
                "required_permissions": required_permissions,
            }
        if CHANGE_REQUEST_EDIT_PERMISSION not in user.permissions:
            return {
                "action_key": "create_change_request",
                "label": "Thay đổi",
                "readiness_status": "forbidden",
                "detail": "Tài khoản hiện tại không có quyền tạo yêu cầu thay đổi.",
                "required_permissions": required_permissions,
            }
        return {
            "action_key": "create_change_request",
            "label": "Thay đổi",
            "readiness_status": "available",
            "detail": "Có thể tạo yêu cầu thay đổi canonical cho cơ sở đang chọn.",
            "required_permissions": required_permissions,
        }

    def get_change_request_action_readiness(
        self,
        session: Session,
        *,
        change_request_id: str,
        user: AuthenticatedUser,
    ) -> list[dict[str, Any]]:
        """Advisory actions from persisted owner state without draft autoflush."""
        with session.no_autoflush:
            return self._get_change_request_action_readiness_persisted(
                session, change_request_id=change_request_id, user=user,
            )

    def _get_change_request_action_readiness_persisted(
        self,
        session: Session,
        *,
        change_request_id: str,
        user: AuthenticatedUser,
    ) -> list[dict[str, Any]]:
        # Read the authoritative persisted parent as scalar columns. Never
        # refresh a cached operator draft or autoflush it during a GET.
        row = session.execute(
            select(
                ChangeRequest.id,
                ChangeRequest.site_id,
                ChangeRequest.state,
                ChangeRequest.row_version,
            ).where(ChangeRequest.id == change_request_id)
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Change request not found.")
        actions: list[dict[str, Any]] = []
        can_edit = CHANGE_REQUEST_EDIT_PERMISSION in user.permissions
        can_approve = CHANGE_REQUEST_APPROVE_PERMISSION in user.permissions
        editable = row.state in CHANGE_REQUEST_EDITABLE_STATES
        approval_editable = row.state in CHANGE_APPROVAL_EDITABLE_STATES
        certificate_successor_permissions = [
            CHANGE_REQUEST_EDIT_PERMISSION,
            "certificate.issue",
        ]
        can_issue_certificate_successor = all(
            permission in user.permissions
            for permission in certificate_successor_permissions
        )
        actions.extend([
            {
                "action_key": "edit_change_request",
                "label": "Sửa đề nghị",
                "available": can_edit and editable,
                "reason_code": None if can_edit and editable else "missing_permission" if not can_edit else "state_not_editable",
                "required_permissions": [CHANGE_REQUEST_EDIT_PERMISSION],
                "expected_version": row.row_version,
                "target_state": None,
            },
            {
                "action_key": "add_change_detail",
                "label": "Thêm chi tiết",
                "available": can_edit and editable,
                "reason_code": None if can_edit and editable else "missing_permission" if not can_edit else "state_not_editable",
                "required_permissions": [CHANGE_REQUEST_EDIT_PERMISSION],
                "expected_version": row.row_version,
                "target_state": None,
            },
            {
                "action_key": "edit_change_detail",
                "label": "Sửa chi tiết",
                "available": can_edit and editable,
                "reason_code": None if can_edit and editable else "missing_permission" if not can_edit else "state_not_editable",
                "required_permissions": [CHANGE_REQUEST_EDIT_PERMISSION],
                "expected_version": row.row_version,
                "target_state": None,
            },
            {
                "action_key": "edit_change_approval",
                "label": "Cập nhật xử lý",
                "available": can_approve and approval_editable,
                "reason_code": None if can_approve and approval_editable else "missing_permission" if not can_approve else "state_not_editable",
                "required_permissions": [CHANGE_REQUEST_APPROVE_PERMISSION],
                "expected_version": row.row_version,
                "target_state": None,
            },
        ])
        # Read-only actions must use the current owning Site/Company too:
        # a cached Site can make a reparented DDK link look eligible.
        # Project committed Site ownership without refreshing operator drafts.
        site = session.execute(
            select(Site.id, Site.company_id).where(Site.id == row.site_id)
        ).one_or_none()
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found.")
        certificate_source_links = session.execute(
            select(
                ChangeRequestAffectedArtifact.id,
                ChangeRequestAffectedArtifact.certificate_id,
            )
            .where(
                ChangeRequestAffectedArtifact.change_request_id == row.id,
                ChangeRequestAffectedArtifact.certificate_id.is_not(None),
            )
            .order_by(ChangeRequestAffectedArtifact.id.asc())
        ).all()
        for source_link in certificate_source_links:
            self._validate_change_request_artifact_target_readiness(
                session,
                site=site,
                certificate_id=source_link.certificate_id,
                business_eligibility_certificate_id=None,
            )
            # The actual successor mutation requires a persisted source
            # CertificateVersion. Do not advertise an action that would
            # deterministically fail with HTTP 409 at the owner layer.
            has_source_version = session.scalar(
                select(CertificateVersion.id)
                .where(CertificateVersion.certificate_id == source_link.certificate_id)
                .limit(1)
            ) is not None
            available = editable and can_issue_certificate_successor and has_source_version
            actions.append(
                {
                    "action_key": f"issue_certificate_successor:{source_link.id}",
                    "label": "Tạo GCN điều chỉnh",
                    "available": available,
                    "reason_code": (
                        None
                        if available
                        else (
                            "missing_permission"
                            if not can_issue_certificate_successor
                            else "state_not_editable"
                            if not editable
                            else "source_version_missing"
                        )
                    ),
                    "required_permissions": certificate_successor_permissions,
                    "expected_version": row.row_version,
                    "target_state": None,
                    "source_affected_artifact_id": source_link.id,
                }
            )

        business_eligibility_successor_permissions = [
            CHANGE_REQUEST_EDIT_PERMISSION,
            "certificate.issue",
        ]
        can_issue_business_eligibility_successor = all(
            permission in user.permissions
            for permission in business_eligibility_successor_permissions
        )
        business_eligibility_source_links = session.execute(
            select(
                ChangeRequestAffectedArtifact.id,
                ChangeRequestAffectedArtifact.business_eligibility_certificate_id,
            )
            .where(
                ChangeRequestAffectedArtifact.change_request_id == row.id,
                ChangeRequestAffectedArtifact.business_eligibility_certificate_id.is_not(None),
            )
            .order_by(ChangeRequestAffectedArtifact.id.asc())
        ).all()
        for source_link in business_eligibility_source_links:
            self._validate_change_request_artifact_target_readiness(
                session,
                site=site,
                certificate_id=None,
                business_eligibility_certificate_id=source_link.business_eligibility_certificate_id,
            )
            source_version_id = session.scalar(
                select(BusinessEligibilityVersion.id)
                .where(
                    BusinessEligibilityVersion.business_eligibility_certificate_id
                    == source_link.business_eligibility_certificate_id
                )
                .order_by(BusinessEligibilityVersion.version_no.desc())
                .limit(1)
            )
            # DDK successor issuance revalidates every copied GxP link under
            # _replace_business_eligibility_links. Readiness must not advertise
            # a deterministic 409/422 for an already-invalid committed link
            # graph (including stale identities cached in this Session).
            invalid_source_links = False
            if source_version_id is not None and editable and can_issue_business_eligibility_successor:
                seen_certificate_ids: set[str] = set()
                source_gxp_links = session.execute(
                    select(
                        BusinessEligibilityCertificateLink.link_role,
                        BusinessEligibilityCertificateLink.certificate_id,
                    ).where(
                        BusinessEligibilityCertificateLink.business_eligibility_version_id
                        == source_version_id
                    )
                ).all()
                for link in source_gxp_links:
                    if (
                        link.link_role not in BUSINESS_ELIGIBILITY_LINK_ROLES
                        or link.certificate_id in seen_certificate_ids
                    ):
                        invalid_source_links = True
                        break
                    seen_certificate_ids.add(link.certificate_id)
                    try:
                        self._validate_change_request_artifact_target_readiness(
                            session,
                            site=site,
                            certificate_id=link.certificate_id,
                            business_eligibility_certificate_id=None,
                        )
                    except HTTPException:
                        invalid_source_links = True
                        break
            available = (
                editable and can_issue_business_eligibility_successor
                and source_version_id is not None and not invalid_source_links
            )
            actions.append(
                {
                    "action_key": f"issue_business_eligibility_successor:{source_link.id}",
                    "label": "Tạo GCN ĐĐK điều chỉnh",
                    "available": available,
                    "reason_code": (
                        None
                        if available
                        else (
                            "missing_permission"
                            if not can_issue_business_eligibility_successor
                            else "state_not_editable"
                            if not editable
                            else "source_version_missing"
                            if source_version_id is None
                            else "invalid_source_links"
                        )
                    ),
                    "required_permissions": business_eligibility_successor_permissions,
                    "expected_version": row.row_version,
                    "target_state": None,
                    "source_affected_artifact_id": source_link.id,
                }
            )

        issued_links = session.execute(
            select(
                ChangeRequestIssuedArtifact.id,
                ChangeRequestIssuedArtifact.source_affected_artifact_id,
                ChangeRequestIssuedArtifact.certificate_id,
                ChangeRequestIssuedArtifact.business_eligibility_certificate_id,
            )
            .where(ChangeRequestIssuedArtifact.change_request_id == row.id)
            .order_by(ChangeRequestIssuedArtifact.id.asc())
        ).all()
        for issued_link in issued_links:
            artifact_kind, artifact_id = self._validate_change_request_artifact_target_readiness(
                session,
                site=site,
                certificate_id=issued_link.certificate_id,
                business_eligibility_certificate_id=issued_link.business_eligibility_certificate_id,
            )
            if artifact_kind == "certificate":
                canonical_actions = self.get_certificate_action_readiness(
                    session,
                    certificate_id=artifact_id,
                    user=user,
                )
                edit_action = next(
                    item
                    for item in canonical_actions
                    if item["action_key"] == "edit_latest_version"
                )
                promote_action = next(
                    item
                    for item in canonical_actions
                    if item["action_key"] == "promote_current"
                )
                edit_action_key = f"edit_issued_certificate:{issued_link.id}"
                action_key = f"promote_issued_certificate:{issued_link.id}"
            else:
                canonical_actions = self.get_business_eligibility_action_readiness(
                    session,
                    business_eligibility_certificate_id=artifact_id,
                    user=user,
                )
                edit_action = next(
                    item
                    for item in canonical_actions
                    if item["action_key"] == "edit_latest_version"
                )
                promote_action = next(
                    item
                    for item in canonical_actions
                    if item["action_key"] == "promote_current"
                )
                edit_action_key = (
                    f"edit_issued_business_eligibility:{issued_link.id}"
                )
                action_key = (
                    f"promote_issued_business_eligibility:{issued_link.id}"
                )
            actions.append(
                {
                    "action_key": edit_action_key,
                    "label": edit_action["label"],
                    "available": edit_action["available"],
                    "reason_code": edit_action["reason_code"],
                    "required_permissions": edit_action["required_permissions"],
                    "expected_version": edit_action["expected_version"],
                    "target_state": None,
                    "source_affected_artifact_id": issued_link.source_affected_artifact_id,
                    "issued_artifact_link_id": issued_link.id,
                    "target_artifact_kind": artifact_kind,
                    "target_artifact_id": artifact_id,
                }
            )
            actions.append(
                {
                    "action_key": action_key,
                    "label": promote_action["label"],
                    "available": promote_action["available"],
                    "reason_code": promote_action["reason_code"],
                    "required_permissions": promote_action["required_permissions"],
                    "expected_version": promote_action["expected_version"],
                    "target_state": None,
                    "source_affected_artifact_id": issued_link.source_affected_artifact_id,
                    "issued_artifact_link_id": issued_link.id,
                    "target_artifact_kind": artifact_kind,
                    "target_artifact_id": artifact_id,
                }
            )

        for target_state in sorted(ALLOWED_CHANGE_REQUEST_TRANSITIONS.get(row.state, set()), key=lambda item: item.value):
            permission = change_request_transition_permission(target_state)
            permitted = permission in user.permissions
            actions.append({
                "action_key": f"transition_change_request:{target_state.value}",
                "label": f"Chuyển sang {target_state.value}",
                "available": permitted,
                "reason_code": None if permitted else "missing_permission",
                "required_permissions": [permission],
                "expected_version": row.row_version,
                "target_state": target_state.value,
            })
        return actions

    @staticmethod
    def _validate_change_request_artifact_target_readiness(
        session: Session,
        *,
        site: Any,
        certificate_id: str | None,
        business_eligibility_certificate_id: str | None,
    ) -> tuple[str, str]:
        """Validate committed target ownership without refreshing ORM drafts.

        Readiness is advisory. Mutations retain their independently locked
        canonical validator; this projection never replaces mutation checks.
        """
        if (certificate_id is None) == (business_eligibility_certificate_id is None):
            raise HTTPException(
                status_code=409,
                detail="Change request artifact link must reference exactly one canonical artifact.",
            )
        if certificate_id is not None:
            certificate = session.execute(
                select(
                    Certificate.id,
                    Certificate.site_id,
                    Certificate.certificate_type,
                    Certificate.case_id,
                    Certificate.production_line_id,
                ).where(Certificate.id == certificate_id)
            ).one_or_none()
            if certificate is None or certificate.site_id != site.id:
                raise HTTPException(
                    status_code=409,
                    detail="Change request artifact references a certificate outside the owning site.",
                )
            if certificate.case_id is not None:
                linked_case = session.execute(
                    select(Case.site_id, Case.gxp_type)
                    .where(Case.id == certificate.case_id)
                ).one_or_none()
                if (
                    linked_case is None
                    or linked_case.site_id != certificate.site_id
                    or linked_case.gxp_type != certificate.certificate_type
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate references an invalid linked Case.",
                    )
            if certificate.production_line_id is not None:
                line_site_id = session.scalar(
                    select(ProductionLine.site_id)
                    .where(ProductionLine.id == certificate.production_line_id)
                )
                if line_site_id != certificate.site_id:
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate references an invalid canonical ProductionLine.",
                    )
            return "certificate", certificate.id

        business_eligibility = session.execute(
            select(
                BusinessEligibilityCertificate.id,
                BusinessEligibilityCertificate.site_id,
                BusinessEligibilityCertificate.company_id,
            ).where(
                BusinessEligibilityCertificate.id == business_eligibility_certificate_id
            )
        ).one_or_none()
        if (
            business_eligibility is None
            or business_eligibility.site_id != site.id
            or business_eligibility.company_id != site.company_id
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Change request artifact references a business eligibility "
                    "record outside the owning site/company."
                ),
            )
        return "business_eligibility_certificate", business_eligibility.id

    def _validate_change_request_artifact_target(
        self,
        session: Session,
        *,
        site: Site,
        certificate_id: str | None,
        business_eligibility_certificate_id: str | None,
    ) -> tuple[str, str]:
        if (certificate_id is None) == (business_eligibility_certificate_id is None):
            raise HTTPException(
                status_code=409,
                detail="Change request artifact link must reference exactly one canonical artifact.",
            )
        if certificate_id is not None:
            # A previously loaded certificate can retain its former Site in a
            # long-lived Session after another writer commits a reparent. The
            # affected/issued Change Request links must follow committed
            # canonical ownership, never the identity-map snapshot.
            certificate = session.scalars(
                select(Certificate).where(Certificate.id == certificate_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if certificate is None or certificate.site_id != site.id:
                raise HTTPException(
                    status_code=409,
                    detail="Change request artifact references a certificate outside the owning site.",
                )
            self._certificate_line_identity(session, certificate)
            return "certificate", certificate.id

        # The same owner boundary applies to Site *and* Company for DDK:
        # both can change in a committed transaction after an ORM identity
        # was cached by the Change Request Session.
        business_eligibility = session.scalars(
            select(BusinessEligibilityCertificate).where(
                BusinessEligibilityCertificate.id == business_eligibility_certificate_id
            ).execution_options(populate_existing=True)
        ).one_or_none()
        if (
            business_eligibility is None
            or business_eligibility.site_id != site.id
            or business_eligibility.company_id != site.company_id
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Change request artifact references a business eligibility "
                    "record outside the owning site/company."
                ),
            )
        return "business_eligibility_certificate", business_eligibility.id

    def _resolve_change_request_affected_artifact_snapshot(
        self,
        session: Session,
        *,
        site: Site,
    ) -> list[dict[str, str | None]]:
        affected: list[dict[str, str | None]] = []
        current_certificates = list(
            session.scalars(
                select(Certificate)
                .where(
                    Certificate.site_id == site.id,
                    Certificate.latest_flag.is_(True),
                )
                .order_by(Certificate.id.asc())
            )
        )
        for certificate in current_certificates:
            self._validate_change_request_artifact_target(
                session,
                site=site,
                certificate_id=certificate.id,
                business_eligibility_certificate_id=None,
            )
            current_context_rows = list(
                session.scalars(
                    select(Certificate)
                    .where(
                        self._certificate_context_clause(session, certificate),
                        Certificate.latest_flag.is_(True),
                    )
                    .order_by(Certificate.id.asc())
                )
            )
            if len(current_context_rows) > 1:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Change request creation is blocked because the site has "
                        "multiple current certificates for the same regulatory context."
                    ),
                )
            affected.append(
                {
                    "certificate_id": certificate.id,
                    "business_eligibility_certificate_id": None,
                }
            )

        current_business_eligibility = self._business_eligibility_current_rows(
            session,
            site_id=site.id,
        )
        if len(current_business_eligibility) > 1:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Change request creation is blocked because the site has "
                    "multiple current business eligibility records."
                ),
            )
        if current_business_eligibility:
            business_eligibility = current_business_eligibility[0]
            self._validate_change_request_artifact_target(
                session,
                site=site,
                certificate_id=None,
                business_eligibility_certificate_id=business_eligibility.id,
            )
            affected.append(
                {
                    "certificate_id": None,
                    "business_eligibility_certificate_id": business_eligibility.id,
                }
            )
        return affected

    @staticmethod
    def _serialize_change_request_artifact_link(
        link: ChangeRequestAffectedArtifact | ChangeRequestIssuedArtifact,
    ) -> dict[str, str | None]:
        return {
            "link_id": link.id,
            "artifact_kind": (
                "certificate"
                if link.certificate_id is not None
                else "business_eligibility_certificate"
            ),
            "artifact_id": (
                link.certificate_id
                if link.certificate_id is not None
                else link.business_eligibility_certificate_id
            ),
            "source_affected_artifact_id": (
                link.source_affected_artifact_id
                if isinstance(link, ChangeRequestIssuedArtifact)
                else None
            ),
        }

    def create_change_request(
        self,
        session: Session,
        *,
        site_id: str,
        scope_label: str | None,
        description: str | None,
        submitted_on: date | None,
        requester_name: str | None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_EDIT_PERMISSION})
        # Share the Site owner lock used by certificate/eligibility promotion.
        # Snapshot current affected artifacts only after competing promotions
        # have committed, so the new Change Request does not capture stale
        # latest_flag/current records.
        #
        # The row lock does not refresh a Site identity previously loaded by
        # this Session. Compare committed Company ownership with the caller's
        # Site snapshot *before* selecting current DDK or creating an actor,
        # request, affected link or audit. Do not flush/refresh an operator's
        # dirty Site draft just to perform this owner admission.
        with session.no_autoflush:
            site = self._get_site(session, site_id)
            committed_site = session.execute(
                select(Site.id, Site.company_id)
                .where(Site.id == site_id)
                .with_for_update(of=Site)
            ).one_or_none()
            if committed_site is None:
                raise HTTPException(status_code=404, detail="Site not found.")
            if site.company_id != committed_site.company_id:
                raise HTTPException(
                    status_code=409,
                    detail="Change request Site/Company owner changed; reload canonical Site.",
                )
            # Resolving the affected artifacts and creating the request may
            # autoflush unrelated Case/Site operator drafts from this Session.
            self._assert_mutation_session_clean(session, operation="change request creation")
        affected_snapshot = self._resolve_change_request_affected_artifact_snapshot(
            session,
            site=site,
        )
        actor = self._get_or_create_app_user(session, user)
        row = ChangeRequest(
            site_id=site.id,
            scope_label=scope_label,
            description=description,
            submitted_on=submitted_on,
            requester_name=requester_name,
            state=ChangeRequestState.RECEIVED,
        )
        session.add(row)
        session.flush()
        affected_links = [
            ChangeRequestAffectedArtifact(
                change_request_id=row.id,
                certificate_id=item["certificate_id"],
                business_eligibility_certificate_id=item["business_eligibility_certificate_id"],
            )
            for item in affected_snapshot
        ]
        session.add_all(affected_links)
        session.flush()
        after = {
            "site_id": row.site_id,
            "scope_label": row.scope_label,
            "description": row.description,
            "submitted_on": row.submitted_on,
            "requester_name": row.requester_name,
            "state": row.state.value,
            "affected_artifacts": [
                self._serialize_change_request_artifact_link(link)
                for link in affected_links
            ],
        }
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request",
            entity_id=row.id,
            action="change_request.create",
            payload=self._build_stage_payload(change_request_id=row.id, reason=reason),
            before=None,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_change_request_mutation(row, audit_event_id=audit.id)

    def issue_change_request_certificate_successor(
        self,
        session: Session,
        *,
        change_request_id: str,
        source_affected_artifact_id: str,
        expected_version: int,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_EDIT_PERMISSION, CERTIFICATE_ISSUE_PERMISSION})
        # This issuance can flush the entire Session, including unsubmitted
        # CAPA drafts for a different Case. Fence before the owner SELECT.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change request successor issuance")
        row = self._get_change_request(session, change_request_id)
        # The Change Request owns successor issuance. Serialize against its
        # committed root before checking the optimistic token or writing artifacts.
        session.refresh(row, with_for_update=True)
        self._assert_expected_version(row, expected_version, label="change_request")
        if row.state not in CHANGE_REQUEST_EDITABLE_STATES:
            raise HTTPException(
                status_code=409,
                detail="Change request successors are read-only in the current state.",
            )
        # The root lock protects this Change Request, but cannot refresh an
        # affected-link identity already cached by this Session. Re-read the
        # committed source FK before deciding which artifact may be issued.
        source_link = session.scalars(
            select(ChangeRequestAffectedArtifact).where(
                ChangeRequestAffectedArtifact.id == source_affected_artifact_id
            ).execution_options(populate_existing=True)
        ).one_or_none()
        if source_link is None:
            raise HTTPException(
                status_code=404,
                detail="Change request affected artifact link not found.",
            )
        if source_link.change_request_id != row.id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Affected artifact link belongs to a different change request."
                ),
            )
        if source_link.certificate_id is None:
            raise HTTPException(
                status_code=422,
                detail="Affected artifact does not reference a certificate.",
            )

        # Source ownership is validated against the committed Site/Company,
        # not a Site identity cached before another transaction's change.
        site = session.scalars(
            select(Site).where(Site.id == row.site_id)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found.")
        self._validate_change_request_artifact_target(
            session,
            site=site,
            certificate_id=source_link.certificate_id,
            business_eligibility_certificate_id=None,
        )
        source_certificate = self._get_certificate(
            session,
            source_link.certificate_id,
        )
        # Coordinate with Certificate latest-version writers, which lock the
        # certificate aggregate root. Hold this lock through source version,
        # scopes, successor and audit writes (until the caller commits).
        session.refresh(source_certificate, with_for_update=True)
        # Source ownership may have changed while waiting for this root lock.
        self._validate_change_request_artifact_target(
            session,
            site=site,
            certificate_id=source_certificate.id,
            business_eligibility_certificate_id=None,
        )
        source_identity = self._certificate_line_identity(
            session,
            source_certificate,
        )
        source_version = self._load_latest_certificate_version(
            session,
            source_certificate.id,
        )
        # The Change Request lock does not protect a previously cached
        # CertificateVersion. Copy only committed source-version fields.
        session.refresh(source_version)
        source_scopes = list(
            session.scalars(
                select(CertificateScope)
                .where(
                    CertificateScope.certificate_version_id
                    == source_version.id
                )
                .order_by(
                    CertificateScope.sort_order.asc(),
                    CertificateScope.created_at.asc(),
                    CertificateScope.id.asc(),
                )
                .execution_options(populate_existing=True)
            )
        )
        scopes = [
            {
                "scope_key": scope.scope_key,
                "scope_text": scope.scope_text,
                "language_code": scope.language_code,
                "sort_order": scope.sort_order,
            }
            for scope in source_scopes
        ]

        successor, successor_version, created_scopes = (
            self._create_certificate_candidate(
                session,
                site=site,
                case=None,
                certificate_type=source_certificate.certificate_type,
                issuance_basis="administrative_no_inspection",
                production_line_id=source_identity["production_line_id"],
                line_code=source_identity["production_line_code"],
                certificate_number=None,
                issue_date=None,
                expiry_date=None,
                scopes=scopes,
                applicable_standard=source_version.applicable_standard,
                issuing_authority=source_version.issuing_authority,
            )
        )
        issued_link = ChangeRequestIssuedArtifact(
            change_request_id=row.id,
            source_affected_artifact_id=source_link.id,
            certificate_id=successor.id,
        )
        session.add(issued_link)
        row.row_version += 1
        actor = self._get_or_create_app_user(session, user)
        session.flush()

        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request",
            entity_id=row.id,
            action="change_request.certificate_successor.issue",
            payload=self._build_stage_payload(
                change_request_id=row.id,
                source_affected_artifact_id=source_link.id,
                source_certificate_id=source_certificate.id,
                issued_artifact_link_id=issued_link.id,
                successor_certificate_id=successor.id,
                reason=reason,
            ),
            before=None,
            after={
                "source_affected_artifact_id": source_link.id,
                "source_certificate_id": source_certificate.id,
                "issued_artifact_link_id": issued_link.id,
                "successor_certificate_id": successor.id,
                "successor_latest_flag": successor.latest_flag,
                "successor_certificate_number": successor_version.certificate_number,
                "successor_issue_date": successor_version.issue_date,
                "successor_expiry_date": successor_version.expiry_date,
                "successor_applicable_standard": successor_version.applicable_standard,
                "successor_issuing_authority": successor_version.issuing_authority,
                "successor_scopes": self._serialize_certificate_scopes(
                    created_scopes
                ),
            },
            reason=reason,
        )
        session.flush()
        return {
            "change_request_id": row.id,
            "row_version": row.row_version,
            "state": row.state.value,
            "source_affected_artifact_id": source_link.id,
            "issued_artifact_link_id": issued_link.id,
            "certificate_id": successor.id,
            "audit_event_id": audit.id,
        }

    def issue_change_request_business_eligibility_successor(
        self,
        session: Session,
        *,
        change_request_id: str,
        source_affected_artifact_id: str,
        expected_version: int,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_EDIT_PERMISSION, CERTIFICATE_ISSUE_PERMISSION})
        # This issuance can flush the entire Session, including unsubmitted
        # CAPA drafts for a different Case. Fence before the owner SELECT.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change request successor issuance")
        row = self._get_change_request(session, change_request_id)
        # The Change Request owns successor issuance. Serialize against its
        # committed root before checking the optimistic token or writing artifacts.
        session.refresh(row, with_for_update=True)
        self._assert_expected_version(row, expected_version, label="change_request")
        if row.state not in CHANGE_REQUEST_EDITABLE_STATES:
            raise HTTPException(
                status_code=409,
                detail="Change request successors are read-only in the current state.",
            )
        # The root lock protects this Change Request, but cannot refresh an
        # affected-link identity already cached by this Session. Re-read the
        # committed source FK before deciding which artifact may be issued.
        source_link = session.scalars(
            select(ChangeRequestAffectedArtifact).where(
                ChangeRequestAffectedArtifact.id == source_affected_artifact_id
            ).execution_options(populate_existing=True)
        ).one_or_none()
        if source_link is None:
            raise HTTPException(
                status_code=404,
                detail="Change request affected artifact link not found.",
            )
        if source_link.change_request_id != row.id:
            raise HTTPException(
                status_code=409,
                detail="Affected artifact link belongs to a different change request.",
            )
        if source_link.business_eligibility_certificate_id is None:
            raise HTTPException(
                status_code=422,
                detail="Affected artifact does not reference a business eligibility certificate.",
            )

        # A Change Request row lock does not serialize concurrent Site
        # reparenting. Lock the Site before reading/copying the source DDK so
        # a Company change cannot interleave with successor issuance.
        # Project persisted Site/Company scalars: populate_existing would
        # overwrite an operator's dirty Site draft; plain ORM SELECT could
        # reuse a stale Company from the long-lived identity map.
        with session.no_autoflush:
            site = self._get_site(session, row.site_id)
            persisted_site = session.execute(
                select(Site.id, Site.company_id)
                .where(Site.id == row.site_id)
                .with_for_update(of=Site)
            ).one_or_none()
            if persisted_site is None:
                raise HTTPException(status_code=404, detail="Site not found.")
            if site.company_id != persisted_site.company_id:
                raise HTTPException(
                    status_code=409,
                    detail="Change request Site/Company owner changed; reload canonical Site.",
                )
        self._validate_change_request_artifact_target(
            session,
            site=site,
            certificate_id=None,
            business_eligibility_certificate_id=source_link.business_eligibility_certificate_id,
        )
        source_certificate = self._get_business_eligibility(
            session,
            source_link.business_eligibility_certificate_id,
        )
        # Match BusinessEligibility latest-version writers' root lock. The
        # source version and certificate links must belong to one committed
        # aggregate state, not separate reads across a concurrent write.
        session.refresh(source_certificate, with_for_update=True)
        self._validate_change_request_artifact_target(
            session,
            site=site,
            certificate_id=None,
            business_eligibility_certificate_id=source_certificate.id,
        )
        source_version = self._load_latest_business_eligibility_version(
            session,
            source_certificate.id,
        )
        # Reload child version values before copying this source snapshot.
        session.refresh(source_version)
        source_links = list(
            session.scalars(
                select(BusinessEligibilityCertificateLink)
                .where(
                    BusinessEligibilityCertificateLink.business_eligibility_version_id
                    == source_version.id
                )
                .order_by(
                    BusinessEligibilityCertificateLink.created_at.asc(),
                    BusinessEligibilityCertificateLink.id.asc(),
                )
                .execution_options(populate_existing=True)
            )
        )
        linked_certificates = [
            {
                "certificate_id": link.certificate_id,
                "link_role": link.link_role,
            }
            for link in source_links
        ]
        version_values = {
            field_name: getattr(source_version, field_name)
            for field_name in BUSINESS_ELIGIBILITY_SUCCESSOR_COPY_FIELDS
        }
        version_values["current_status_text"] = None

        successor, successor_version, created_links = (
            self._create_business_eligibility_candidate(
                session,
                site=site,
                version_values=version_values,
                linked_certificates=linked_certificates,
            )
        )
        issued_link = ChangeRequestIssuedArtifact(
            change_request_id=row.id,
            source_affected_artifact_id=source_link.id,
            business_eligibility_certificate_id=successor.id,
        )
        session.add(issued_link)
        row.row_version += 1
        actor = self._get_or_create_app_user(session, user)
        session.flush()

        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request",
            entity_id=row.id,
            action="change_request.business_eligibility_successor.issue",
            payload=self._build_stage_payload(
                change_request_id=row.id,
                source_affected_artifact_id=source_link.id,
                source_business_eligibility_certificate_id=source_certificate.id,
                issued_artifact_link_id=issued_link.id,
                successor_business_eligibility_certificate_id=successor.id,
                reason=reason,
            ),
            before=None,
            after={
                "source_affected_artifact_id": source_link.id,
                "source_business_eligibility_certificate_id": source_certificate.id,
                "issued_artifact_link_id": issued_link.id,
                "successor_business_eligibility_certificate_id": successor.id,
                "successor_latest_flag": successor.latest_flag,
                "successor_certificate_number": successor_version.certificate_number,
                "successor_issued_on": successor_version.issued_on,
                "successor_expires_on": successor_version.expires_on,
                "successor_current_status_text": successor_version.current_status_text,
                "successor_linked_certificates": self._serialize_business_eligibility_links(
                    created_links
                ),
            },
            reason=reason,
        )
        session.flush()
        return {
            "change_request_id": row.id,
            "row_version": row.row_version,
            "state": row.state.value,
            "source_affected_artifact_id": source_link.id,
            "issued_artifact_link_id": issued_link.id,
            "business_eligibility_certificate_id": successor.id,
            "audit_event_id": audit.id,
        }

    def update_change_request(
        self,
        session: Session,
        *,
        change_request_id: str,
        expected_version: int,
        scope_label: str | None,
        description: str | None,
        submitted_on: date | None,
        requester_name: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_EDIT_PERMISSION})
        # The initial owner SELECT/refresh can autoflush a foreign Case draft.
        # Reject independent writes before acquiring the canonical root.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change request header update")
        row = self._get_change_request(session, change_request_id)
        # Serialize header writes and refresh any cached aggregate root before
        # validating the optimistic token from the caller.
        session.refresh(row, with_for_update=True)
        self._assert_expected_version(row, expected_version, label="change_request")
        if row.state not in CHANGE_REQUEST_EDITABLE_STATES:
            raise HTTPException(status_code=409, detail="Change request header is read-only in the current state.")
        provided = self._provided_fields(fields_set, {"scope_label", "description", "submitted_on", "requester_name"})
        before = {name: getattr(row, name) for name in ("scope_label", "description", "submitted_on", "requester_name")}
        self._assign_provided(row, {
            "scope_label": scope_label,
            "description": description,
            "submitted_on": submitted_on,
            "requester_name": requester_name,
        }, provided)
        actor = self._get_or_create_app_user(session, user)
        session.flush()
        after = {name: getattr(row, name) for name in ("scope_label", "description", "submitted_on", "requester_name")}
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request",
            entity_id=row.id,
            action="change_request.update",
            payload=self._build_stage_payload(change_request_id=row.id, reason=reason),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_change_request_mutation(row, audit_event_id=audit.id)

    def create_change_request_detail(
        self,
        session: Session,
        *,
        change_request_id: str,
        expected_version: int,
        classification_id: int | None,
        classification_label: str | None,
        approval_status: str | None,
        old_value: str | None,
        new_value: str | None,
        note: str | None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_EDIT_PERMISSION})
        # Creating a detail may flush another Case's pending operator intent.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change request detail creation")
        row = self._get_change_request(session, change_request_id)
        # The Change Request owns the detail mutation token. Refresh and lock
        # its committed version before any detail or audit write.
        session.refresh(row, with_for_update=True)
        self._assert_expected_version(row, expected_version, label="change_request")
        if row.state not in CHANGE_REQUEST_EDITABLE_STATES:
            raise HTTPException(status_code=409, detail="Change request details are read-only in the current state.")
        detail = ChangeRequestDetail(
            change_request_id=row.id,
            classification_id=classification_id,
            classification_label=classification_label,
            approval_status=approval_status,
            old_value=old_value,
            new_value=new_value,
            note=note,
        )
        session.add(detail)
        session.flush()
        row.row_version += 1
        actor = self._get_or_create_app_user(session, user)
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request_detail",
            entity_id=detail.id,
            action="change_request_detail.create",
            payload=self._build_stage_payload(change_request_id=row.id, change_detail_id=detail.id, reason=reason),
            before=None,
            after={
                "classification_id": detail.classification_id,
                "classification_label": detail.classification_label,
                "approval_status": detail.approval_status,
                "old_value": detail.old_value,
                "new_value": detail.new_value,
                "note": detail.note,
            },
            reason=reason,
        )
        session.flush()
        return self._serialize_change_request_mutation(row, audit_event_id=audit.id, change_detail_id=detail.id)

    def update_change_request_detail(
        self,
        session: Session,
        *,
        change_detail_id: str,
        expected_version: int,
        classification_id: int | None,
        classification_label: str | None,
        approval_status: str | None,
        old_value: str | None,
        new_value: str | None,
        note: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_EDIT_PERMISSION})
        # The initial detail/parent owner reads may autoflush another Case's
        # pending operator draft. Fence before identity access and mutation.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change request detail update")
        detail = session.get(ChangeRequestDetail, change_detail_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Change request detail not found.")
        row = self._get_change_request(session, detail.change_request_id)
        # A cached parent must not accept a stale token or reject a fresh one.
        # Serialize changes against the committed Change Request owner.
        session.refresh(row, with_for_update=True)
        self._assert_expected_version(row, expected_version, label="change_request")
        if row.state not in CHANGE_REQUEST_EDITABLE_STATES:
            raise HTTPException(status_code=409, detail="Change request details are read-only in the current state.")
        # The detail was looked up before acquiring the parent owner lock.
        # Refresh the child after that lock: an existing Session identity can
        # otherwise hold a pre-commit snapshot and record a false audit BEFORE.
        session.refresh(detail)
        if detail.change_request_id != row.id:
            raise HTTPException(status_code=409, detail="Change request detail owner changed during update.")
        provided = self._provided_fields(fields_set, {"classification_id", "classification_label", "approval_status", "old_value", "new_value", "note"})
        before = {name: getattr(detail, name) for name in ("classification_id", "classification_label", "approval_status", "old_value", "new_value", "note")}
        self._assign_provided(detail, {
            "classification_id": classification_id,
            "classification_label": classification_label,
            "approval_status": approval_status,
            "old_value": old_value,
            "new_value": new_value,
            "note": note,
        }, provided)
        row.row_version += 1
        actor = self._get_or_create_app_user(session, user)
        session.flush()
        after = {name: getattr(detail, name) for name in ("classification_id", "classification_label", "approval_status", "old_value", "new_value", "note")}
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request_detail",
            entity_id=detail.id,
            action="change_request_detail.update",
            payload=self._build_stage_payload(change_request_id=row.id, change_detail_id=detail.id, reason=reason),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_change_request_mutation(row, audit_event_id=audit.id, change_detail_id=detail.id)

    def upsert_change_approval(
        self,
        session: Session,
        *,
        change_request_id: str,
        expected_version: int,
        handled_on: date | None,
        handled_by_name: str | None,
        result_label: str | None,
        effective_on: date | None,
        approval_reference: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {CHANGE_REQUEST_APPROVE_PERMISSION})
        # The initial FOR UPDATE owner SELECT may autoflush foreign operator
        # drafts before the approval root can even be admitted.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change approval upsert")
        # Serialize approval create-vs-create on the Change Request owner.
        # Lock before reading the optional approval; otherwise two writers
        # can both see no approval and attempt a duplicate INSERT.
        row = session.scalars(
            select(ChangeRequest).where(ChangeRequest.id == change_request_id)
            .with_for_update(of=ChangeRequest)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Change request not found.")
        self._assert_expected_version(row, expected_version, label="change_request")
        if row.state not in CHANGE_APPROVAL_EDITABLE_STATES:
            raise HTTPException(status_code=409, detail="Change approval is read-only in the current state.")
        # A preloaded approval identity can be stale even though the parent
        # token is current. Rehydrate its committed fields under the owner lock
        # so partial writes and audit snapshots use the same canonical state.
        approval = session.scalar(
            select(ChangeApproval)
            .where(ChangeApproval.change_request_id == row.id)
            .execution_options(populate_existing=True)
        )
        created = approval is None
        if approval is None:
            approval = ChangeApproval(change_request_id=row.id)
            session.add(approval)
            session.flush()
        provided = self._provided_fields(fields_set, {"handled_on", "handled_by_name", "result_label", "effective_on", "approval_reference"})
        before = None if created else {name: getattr(approval, name) for name in ("handled_on", "handled_by_name", "result_label", "effective_on", "approval_reference")}
        self._assign_provided(approval, {
            "handled_on": handled_on,
            "handled_by_name": handled_by_name,
            "result_label": result_label,
            "effective_on": effective_on,
            "approval_reference": approval_reference,
        }, provided)
        row.row_version += 1
        actor = self._get_or_create_app_user(session, user)
        session.flush()
        after = {name: getattr(approval, name) for name in ("handled_on", "handled_by_name", "result_label", "effective_on", "approval_reference")}
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_approval",
            entity_id=approval.id,
            action="change_approval.create" if created else "change_approval.update",
            payload=self._build_stage_payload(change_request_id=row.id, change_approval_id=approval.id, reason=reason),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_change_request_mutation(row, audit_event_id=audit.id, change_approval_id=approval.id)

    def transition_change_request(
        self,
        session: Session,
        *,
        change_request_id: str,
        target_state: str,
        expected_version: int,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        try:
            permission_target = ChangeRequestState(target_state)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Unsupported change request state: {target_state}") from exc
        require_permissions(user, {change_request_transition_permission(permission_target)})
        # The owner read and transition/audit flush must be isolated from
        # independent uncommitted changes on foreign Cases and Sites.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="change request transition")
        row = self._get_change_request(session, change_request_id)
        # Transition gates must use the committed owner state and version,
        # never the Session's stale ChangeRequest identity.
        session.refresh(row, with_for_update=True)
        self._assert_expected_version(row, expected_version, label="change_request")
        try:
            parsed_target = ChangeRequestState(target_state)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Unsupported change request state: {target_state}") from exc
        transition_reason = change_request_transition_eligibility_reason(current_state=row.state, target_state=parsed_target)
        if transition_reason == "already_in_target_state":
            raise HTTPException(status_code=409, detail="Change request is already in the requested state.")
        if transition_reason is not None:
            raise HTTPException(status_code=409, detail=f"Transition from {row.state.value} to {parsed_target.value} is not allowed.")
        previous = row.state
        row.state = parsed_target
        actor = self._get_or_create_app_user(session, user)
        session.flush()
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="change_request",
            entity_id=row.id,
            action="change_request.transition",
            payload=self._build_stage_payload(
                change_request_id=row.id,
                previous_state=previous.value,
                target_state=parsed_target.value,
                reason=reason,
            ),
            before={"state": previous.value},
            after={"state": parsed_target.value},
            reason=reason,
        )
        session.flush()
        return self._serialize_change_request_mutation(row, audit_event_id=audit.id)

    def _serialize_capa_cycle(self, row: CapaCycle, *, audit_event_id: str | None = None) -> dict[str, Any]:
        return {
            "capa_cycle_id": row.id,
            "case_id": row.case_id,
            "row_version": row.row_version,
            "round_no": row.round_no,
            "requested_on": row.requested_on,
            "incoming_reference": row.incoming_reference,
            "submitted_on": row.submitted_on,
            "assessed_on": row.assessed_on,
            "assessor_user_id": row.assessor_user_id,
            "assessor_name": row.assessor_name,
            "result": row.result,
            "status": row.status,
            "notes": row.notes,
            "audit_event_id": audit_event_id,
        }

    def _list_case_capa_cycles(self, session: Session, case_id: str) -> list[CapaCycle]:
        return list(
            session.scalars(
                select(CapaCycle)
                .where(CapaCycle.case_id == case_id)
                .order_by(CapaCycle.round_no.asc(), CapaCycle.created_at.asc())
            )
        )

    def _latest_case_capa_cycle(self, session: Session, case_id: str) -> CapaCycle | None:
        return session.scalars(
            select(CapaCycle)
            .where(CapaCycle.case_id == case_id)
            .order_by(CapaCycle.round_no.desc(), CapaCycle.created_at.desc())
            # The Case lock serializes writers, but SQLAlchemy can otherwise
            # reuse a stale child status already present in this Session.
            .execution_options(populate_existing=True)
        ).first()

    def _next_capa_round_no(self, session: Session, case_id: str) -> int:
        latest = self._latest_case_capa_cycle(session, case_id)
        return 1 if latest is None else latest.round_no + 1

    def _assert_case_allows_capa_request(self, row: Case) -> None:
        if row.state != CaseState.INSPECTION_COMPLETED:
            raise HTTPException(
                status_code=409,
                detail="CAPA cycles can only be requested while the case remains in inspection_completed.",
            )

    def _assert_case_has_no_open_capa_cycle(self, session: Session, case_id: str) -> None:
        latest = self._latest_case_capa_cycle(session, case_id)
        if latest is None:
            return
        if latest.status not in {CAPA_REJECTED_STATUS}:
            raise HTTPException(
                status_code=409,
                detail="A new CAPA cycle cannot be created while the latest cycle is still open or already accepted.",
            )

    def _assert_case_can_advance_without_pending_capa(self, session: Session, case_id: str) -> None:
        case = self._get_case(session, case_id)
        self._assert_case_certificate_eligibility(
            session,
            case=case,
            allow_states={CaseState.INSPECTION_COMPLETED},
            blocked_detail="Case cannot advance to awaiting_certificate_decision while CAPA remains required or unaccepted.",
        )

    def _assert_latest_capa_cycle(self, session: Session, row: CapaCycle) -> None:
        latest = self._latest_case_capa_cycle(session, row.case_id)
        if latest is None or latest.id != row.id:
            raise HTTPException(status_code=409, detail="Only the latest CAPA cycle can be changed; earlier cycles are historical.")

    def transition_case(
        self,
        session: Session,
        *,
        case_id: str,
        target_state: str,
        expected_version: int | None = None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, str | None]:
        require_permissions(user, {"case.edit"})
        # _lock_case uses populate_existing and a SELECT that may autoflush
        # a reused operator Session. Refuse a dirty Case draft before it can
        # be persisted or overwritten as part of a state transition.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before transitioning.",
                )
            # CAPA creation/assessment uses the Case owner lock. Acquire it
            # before reading eligibility; an uncommitted new cycle cannot be
            # treated as absent.
            row = self._lock_case(session, case_id)
            self._assert_expected_version(row, expected_version, label="case")
            # After this block the latest CAPA SELECT may autoflush new
            # objects. Refuse an in-memory unsubmitted round for this Case
            # before it can be persisted as a transition side effect.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == row.id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before Case transition.",
                    )
                # The persisted decision SELECT below cannot see a staged
                # legal refusal. Reject before CAPA/decision queries may
                # autoflush that separate operator intent.
                if (
                    isinstance(pending, CaseCertificateNonissuanceDecision)
                    and pending.case_id == row.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Non-issuance decision has uncommitted changes; resolve draft before Case transition.",
                    )
            # The next CAPA/decision SELECT and eventual transition/audit flush
            # operate on the entire Session, not only this Case. Reject any
            # other staged/dirty/deleted owner after the same-Case domain
            # diagnostics and before the first autoflush-capable query.
            self._assert_mutation_session_clean(session, operation="Case transition")
        try:
            parsed_target_state = CaseState(target_state)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Unsupported case state: {target_state}") from exc

        previous_state = row.state
        if parsed_target_state == previous_state:
            raise HTTPException(status_code=409, detail="Case is already in the requested state.")

        latest = self._latest_case_capa_cycle(session, row.id)
        decision_recorded = session.scalar(
            select(CaseCertificateNonissuanceDecision.id)
            .where(CaseCertificateNonissuanceDecision.case_id == row.id)
        ) is not None
        transition_reason = case_transition_eligibility_reason(
            current_state=previous_state,
            target_state=parsed_target_state,
            latest_capa_status=None if latest is None else latest.status,
            nonissuance_decision_recorded=decision_recorded,
        )
        if transition_reason == "nonissuance_decision_recorded":
            raise HTTPException(
                status_code=409,
                detail="Case has an explicit non-issuance decision; terminal lifecycle is not yet defined.",
            )
        if transition_reason == "transition_not_allowed":
            raise HTTPException(status_code=409, detail=f"Transition from {previous_state.value} to {parsed_target_state.value} is not allowed.")
        if transition_reason == "latest_capa_not_accepted":
            raise HTTPException(status_code=409, detail="Case cannot transition while CAPA remains required or unaccepted.")

        actor = self._get_or_create_app_user(session, user)
        before = {"state": previous_state.value}
        row.state = parsed_target_state
        after = {"state": parsed_target_state.value}

        # A workflow transition is an audit fact, not evidence that any
        # underlying business milestone occurred. The owning mutation writes
        # its own InspectionEvent when and only when that fact is recorded.
        inspection_event = None
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="case",
            entity_id=row.id,
            action="case.transition",
            payload={
                "previous_state": previous_state.value,
                "current_state": parsed_target_state.value,
                "reason": reason,
                "inspection_event_id": None if inspection_event is None else inspection_event.id,
            },
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()

        return {
            "case_id": row.id,
            "previous_state": previous_state.value,
            "current_state": parsed_target_state.value,
            "row_version": row.row_version,
            "audit_event_id": audit_event.id,
            "inspection_event_id": None if inspection_event is None else inspection_event.id,
        }

    def create_inspection_case(
        self,
        session: Session,
        *,
        site_id: str,
        gxp_type: str,
        line_code: str | None,
        production_line_id: str | None = None,
        applicable_standard: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        source_case_id: str | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {"case.edit"})
        # Reassessment admission starts by locking the Site. An ORM lock query
        # can autoflush a separate Case's unsubmitted CAPA in this Session.
        # Fence material drafts before any canonical owner read or write.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="reassessment Case creation")
        locked_site = self._lock_site(session, site_id)
        normalized_gxp_type, normalized_line_code, line = self._validate_create_inspection_case_context(
            session,
            site_id=locked_site.id,
            gxp_type=gxp_type,
            line_code=line_code,
            production_line_id=production_line_id,
        )
        normalized_inspection_type = REASSESSMENT_INSPECTION_TYPE
        normalized_applicable_standard = str(applicable_standard or "").strip() or None
        existing_case = self._find_open_context_case(
            session,
            site_id=locked_site.id,
            gxp_type=normalized_gxp_type,
            line_code=normalized_line_code,
            production_line_id=production_line_id,
        )
        if existing_case is not None:
            raise HTTPException(
                status_code=409,
                detail="An open inspection case already exists for the selected facility/GxP/line context.",
            )
        actor = self._get_or_create_app_user(session, user)
        case = Case(
            site_id=locked_site.id,
            gxp_type=normalized_gxp_type,
            production_line_id=None if line is None else line.id,
            scope_code=normalized_line_code,
            applicable_standard=normalized_applicable_standard,
            inspection_type=normalized_inspection_type,
            state=CaseState.DRAFT,
            opened_year=None,
            legacy_inspection_id=None,
            legacy_inspection_code=None,
        )
        session.add(case)
        session.flush()
        if source_case_id:
            # Evaluation Scope edits lock the source Case owner. Hold that same
            # lock across identity checks and the complete scope snapshot copy.
            # Site locking alone does not serialize source Case mutations.
            source_case = self._lock_case(session, source_case_id)
            if source_case.production_line_id != case.production_line_id:
                raise HTTPException(
                    status_code=422,
                    detail="source_case_id does not match the selected canonical ProductionLine identity.",
                )
            if case.production_line_id is None and self._normalize_line_code(source_case.scope_code) is not None:
                raise HTTPException(
                    status_code=422,
                    detail="A facility-wide reassessment cannot use a legacy-unlinked source case.",
                )
            self._copy_evaluation_scope_for_reassessment(session, source_case_id=source_case_id, target_case=case)
        after = {
            "case_id": case.id,
            "site_id": case.site_id,
            "gxp_type": case.gxp_type,
            "line_code": case.scope_code,
            "production_line_id": case.production_line_id,
            "inspection_type": case.inspection_type,
            "applicable_standard": case.applicable_standard,
            "state": case.state.value,
            "row_version": case.row_version,
            "legacy_inspection_id": case.legacy_inspection_id,
            "legacy_inspection_code": case.legacy_inspection_code,
        }
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="case",
            entity_id=case.id,
            action="case.create_reassessment_case",
            payload={
                "site_id": case.site_id,
                "gxp_type": case.gxp_type,
                "line_code": case.scope_code,
                "inspection_type": case.inspection_type,
                "applicable_standard": case.applicable_standard,
                "state": case.state.value,
                "reason": reason,
            },
            before=None,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "case_id": case.id,
            "site_id": case.site_id,
            "gxp_type": case.gxp_type,
            "line_code": case.scope_code,
            "production_line_id": case.production_line_id,
            "inspection_type": case.inspection_type,
            "applicable_standard": case.applicable_standard,
            "state": case.state.value,
            "row_version": case.row_version,
            "legacy_inspection_id": case.legacy_inspection_id,
            "legacy_inspection_code": case.legacy_inspection_code,
            "audit_event_id": audit_event.id,
        }

    def _copy_evaluation_scope_for_reassessment(self, session: Session, *, source_case_id: str, target_case: Case) -> None:
        source_case = self._get_case(session, source_case_id)
        same_line_identity = (
            source_case.production_line_id == target_case.production_line_id
            if source_case.production_line_id is not None or target_case.production_line_id is not None
            else self._normalize_line_code(source_case.scope_code) == self._normalize_line_code(target_case.scope_code)
        )
        if (
            source_case.site_id != target_case.site_id
            or source_case.gxp_type != target_case.gxp_type
            or not same_line_identity
        ):
            raise HTTPException(status_code=422, detail="Selected source case does not match the reassessment facility/GxP/line context.")
        # The source Case lock serializes writes, but it does not expire ORM
        # objects that this Session loaded before another writer committed.
        # Re-read every copied level from PostgreSQL after acquiring the lock.
        source_scope = session.scalar(
            select(CaseEvaluationScope).where(CaseEvaluationScope.case_id == source_case.id)
            .execution_options(populate_existing=True)
        )
        if source_scope is None:
            return
        copied = CaseEvaluationScope(
            case_id=target_case.id,
            taxonomy_version_id=source_scope.taxonomy_version_id,
            source_classification=source_scope.source_classification,
            raw_legacy_value=source_scope.raw_legacy_value,
            rendered_prose=source_scope.rendered_prose,
            limitation_text=source_scope.limitation_text,
        )
        session.add(copied)
        session.flush()
        source_blocks = list(session.scalars(select(CaseEvaluationScopeBlock).where(CaseEvaluationScopeBlock.case_evaluation_scope_id == source_scope.id).order_by(CaseEvaluationScopeBlock.ordinal.asc()).execution_options(populate_existing=True)))
        for source_block in source_blocks:
            copied_block = CaseEvaluationScopeBlock(case_evaluation_scope_id=copied.id, ordinal=source_block.ordinal, name=source_block.name, note=source_block.note, raw_block_value=source_block.raw_block_value)
            session.add(copied_block)
            session.flush()
            for source_selection in session.scalars(select(CaseEvaluationScopeSelection).where(CaseEvaluationScopeSelection.block_id == source_block.id).order_by(CaseEvaluationScopeSelection.source_order.asc()).execution_options(populate_existing=True)):
                session.add(CaseEvaluationScopeSelection(block_id=copied_block.id, taxonomy_node_id=source_selection.taxonomy_node_id, source_order=source_selection.source_order, custom_description=source_selection.custom_description, node_key_snapshot=source_selection.node_key_snapshot, taxonomy_description_snapshot=source_selection.taxonomy_description_snapshot))
            for source_entry in session.scalars(select(CaseEvaluationScopeUnkeyedEntry).where(CaseEvaluationScopeUnkeyedEntry.block_id == source_block.id).order_by(CaseEvaluationScopeUnkeyedEntry.source_order.asc()).execution_options(populate_existing=True)):
                session.add(CaseEvaluationScopeUnkeyedEntry(block_id=copied_block.id, source_order=source_entry.source_order, text=source_entry.text))
        session.flush()

    def upsert_evaluation_scope(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int,
        limitation_text: str | None,
        blocks: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {"case.edit"})
        # The Case lock and subsequent scope populate_existing may autoflush
        # a separate operator draft or overwrite a dirty cached Scope. Fence
        # the entire Session before either canonical owner read, including
        # pending block/selection replacement intents across aggregates.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="evaluation-scope update")
        # Case closure is a parent-owner transition; the ORM identity might
        # still hold a nonterminal snapshot from an earlier Session read.
        case = self._lock_case(session, case_id)
        self._assert_case_not_terminal(case, operation="evaluation-scope edit")
        scope = session.scalar(
            select(CaseEvaluationScope).where(CaseEvaluationScope.case_id == case.id)
            .execution_options(populate_existing=True)
        )
        if scope is None:
            raise HTTPException(status_code=409, detail="Case has no canonical evaluation scope to edit.")
        if scope.source_classification != "STRUCTURED_VALID" or scope.taxonomy_version_id is None:
            raise HTTPException(status_code=409, detail="Historical prose-only evaluation scope is read-only.")
        if session.get(EvaluationScopeTaxonomyVersion, scope.taxonomy_version_id) is None:
            raise HTTPException(status_code=409, detail="Evaluation scope taxonomy version is no longer available.")
        self._assert_expected_version(scope, expected_version, label="evaluation scope")
        if not blocks:
            raise HTTPException(status_code=422, detail="Evaluation scope requires at least one scope block.")
        if len(blocks) > 50:
            raise HTTPException(status_code=422, detail="Evaluation scope has too many blocks.")
        if len(limitation_text or "") > 10000:
            raise HTTPException(status_code=422, detail="Evaluation scope limitation is too long.")

        existing_block_ids = list(
            session.scalars(
                select(CaseEvaluationScopeBlock.id).where(
                    CaseEvaluationScopeBlock.case_evaluation_scope_id == scope.id
                )
            )
        )
        if existing_block_ids and session.scalar(
            select(func.count())
            .select_from(CaseEvaluationScopeUnkeyedEntry)
            .where(CaseEvaluationScopeUnkeyedEntry.block_id.in_(existing_block_ids))
        ):
            raise HTTPException(
                status_code=409,
                detail="Evaluation scope has imported unkeyed entries and remains read-only until their VBA mutation contract is proven.",
            )

        taxonomy_nodes = {
            row.id: row
            for row in session.scalars(
                select(EvaluationScopeTaxonomyNode).where(
                    EvaluationScopeTaxonomyNode.taxonomy_version_id == scope.taxonomy_version_id,
                    EvaluationScopeTaxonomyNode.gxp_type == case.gxp_type,
                )
            )
        }

        def validate_ancestor_chain(node: EvaluationScopeTaxonomyNode) -> None:
            # Tree state is presentation-only. Resolve ancestry from the persisted taxonomy so a
            # forged frontend parent/child relationship cannot change the aggregate's semantics.
            current = node
            visited: set[str] = set()
            while current.parent_node_id is not None:
                if current.id in visited:
                    raise HTTPException(status_code=422, detail="Evaluation scope taxonomy contains a parent cycle.")
                visited.add(current.id)
                parent = taxonomy_nodes.get(current.parent_node_id)
                if parent is None:
                    raise HTTPException(status_code=422, detail="Selected taxonomy node has no valid ancestor in the case taxonomy.")
                current = parent
        for ordinal, block in enumerate(blocks, start=1):
            if len(str(block.get("name") or "")) > 2000 or len(str(block.get("note") or "")) > 5000:
                raise HTTPException(status_code=422, detail="Evaluation scope block name or note is too long.")
            selections = block.get("selections", [])
            if not selections:
                raise HTTPException(status_code=422, detail=f"Evaluation scope block {ordinal} requires at least one selected node.")
            seen: set[str] = set()
            for selection in selections:
                node_id = str(selection.get("taxonomy_node_id") or "")
                if node_id in seen:
                    raise HTTPException(status_code=422, detail=f"Evaluation scope block {ordinal} contains a duplicate selected node.")
                seen.add(node_id)
                node = taxonomy_nodes.get(node_id)
                if node is None:
                    raise HTTPException(status_code=422, detail="Selected taxonomy node does not belong to the case GxP taxonomy version.")
                validate_ancestor_chain(node)
                if len(str(selection.get("custom_description") or "")) > 10000:
                    raise HTTPException(status_code=422, detail="Evaluation scope custom description is too long.")

        actor = self._get_or_create_app_user(session, user)
        before = {
            "row_version": scope.row_version,
            "block_count": len(existing_block_ids),
            "selection_count": session.scalar(
                select(func.count())
                .select_from(CaseEvaluationScopeSelection)
                .where(CaseEvaluationScopeSelection.block_id.in_(existing_block_ids))
            ) if existing_block_ids else 0,
        }
        if existing_block_ids:
            session.execute(delete(CaseEvaluationScopeSelection).where(CaseEvaluationScopeSelection.block_id.in_(existing_block_ids)))
            session.execute(delete(CaseEvaluationScopeBlock).where(CaseEvaluationScopeBlock.id.in_(existing_block_ids)))
        scope.limitation_text = str(limitation_text) if limitation_text is not None else None
        # VersionedMixin protects aggregate replacement; force a new version even when only children changed.
        scope.row_version += 1
        session.flush()
        selection_count = 0
        for ordinal, block_payload in enumerate(blocks, start=1):
            block = CaseEvaluationScopeBlock(
                case_evaluation_scope_id=scope.id,
                ordinal=ordinal,
                name=str(block_payload.get("name") or "") or None,
                note=str(block_payload.get("note") or "") or None,
                raw_block_value=None,
            )
            session.add(block)
            session.flush()
            for source_order, selection in enumerate(block_payload["selections"], start=1):
                node = taxonomy_nodes[str(selection["taxonomy_node_id"])]
                session.add(
                    CaseEvaluationScopeSelection(
                        block_id=block.id,
                        taxonomy_node_id=node.id,
                        source_order=source_order,
                        custom_description=str(selection.get("custom_description") or ""),
                        node_key_snapshot=node.node_key,
                        taxonomy_description_snapshot=node.description,
                    )
                )
                selection_count += 1
        session.flush()
        after = {"row_version": scope.row_version, "block_count": len(blocks), "selection_count": selection_count}
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="case_evaluation_scope",
            entity_id=scope.id,
            action="case.evaluation_scope.update",
            payload={"case_id": case.id, "old_row_version": before["row_version"], "new_row_version": scope.row_version, **after},
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {"case_id": case.id, "evaluation_scope_id": scope.id, "row_version": scope.row_version, "audit_event_id": audit_event.id}

    def list_capa_cycles(
        self,
        session: Session,
        *,
        case_id: str,
    ) -> list[dict[str, Any]]:
        self._get_case(session, case_id)
        return [self._serialize_capa_cycle(row) for row in self._list_case_capa_cycles(session, case_id)]

    def create_capa_cycle(
        self,
        session: Session,
        *,
        case_id: str,
        expected_case_version: int | None = None,
        requested_on,
        incoming_reference: str | None = None,
        notes: str | None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {"capa.edit"})
        # Serialize CAPA round allocation against its owning Case. A unique
        # (case_id, round_no) constraint alone lets competing creates race all
        # the way to INSERT instead of rejecting at the business gate.
        # Case is the mutation owner. Admission must not flush unrelated
        # operator drafts or refresh an edited cached Case via populate_existing.
        # Keep the Case FOR UPDATE lock for concurrent round allocation.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before CAPA creation.",
                )
            row = session.scalars(
                select(Case).where(Case.id == case_id)
                .with_for_update(of=Case)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if row is None:
                raise HTTPException(status_code=404, detail="Case not found.")
            self._assert_case_not_terminal(row, operation="CAPA create")
            self._assert_expected_version(row, expected_case_version, label="case")
            self._assert_case_allows_capa_request(row)
            # A reused Session may carry an unsubmitted outcome mutation.
            # Neither the committed final-evaluation query nor the subsequent
            # CAPA actor/INSERT flush may persist that separate operator draft.
            for pending in tuple(session.new):
                if isinstance(pending, InspectionOutcome) and pending.case_id == row.id:
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before CAPA creation.",
                    )
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionOutcome):
                    continue
                original_cases = inspect(cached).attrs.case_id.history.deleted
                if (
                    (cached.case_id == row.id or row.id in original_cases)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before CAPA creation.",
                    )
            # A separate writer may have finalized the InspectionOutcome while
            # retaining inspection_completed until an explicit Case transition.
            # Both mutations serialize on Case; after acquiring that lock, read
            # the committed final evaluation and refuse a new CAPA round.
            if session.scalar(
                select(InspectionOutcome.final_evaluation)
                .where(InspectionOutcome.case_id == row.id)
            ) is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Inspection final evaluation is already recorded; CAPA creation is no longer allowed.",
                )
            # The first actor/round-allocation SELECT outside this admission
            # block will autoflush the entire Session. An operator may already
            # have staged a CAPA round for this Case without submitting it.
            # Never persist that separate draft as a side effect of creation.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == row.id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before CAPA creation.",
                    )
            # Latest-round lookup refreshes the cached CapaCycle identity.
            # Refuse a locally edited cycle before that refresh, including a
            # rejected historical round from which a new round is allowed.
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, CapaCycle)
                    and cached.case_id == row.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before CAPA creation.",
                    )
            # A CAPA create also flushes the entire caller Session while
            # allocating a new round. Never commit an independent staged
            # PCT/CT round or overwrite its locally edited operator draft.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, InspectionApprovalSubmission)
                    and pending.case_id == row.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before CAPA creation.",
                    )
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionApprovalSubmission):
                    continue
                original_cases = inspect(cached).attrs.case_id.history.deleted
                if (
                    (cached.case_id == row.id or row.id in original_cases)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before CAPA creation.",
                    )
            # An operator's separately staged non-issuance decision or
            # certificate candidate is a legal intent, not a CAPA create
            # side effect. Refuse both before round allocation and audit
            # can flush the entire reused Session.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, CaseCertificateNonissuanceDecision)
                    and pending.case_id == row.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Non-issuance decision has uncommitted changes; resolve draft before CAPA creation.",
                    )
                if isinstance(pending, Certificate) and pending.case_id == row.id:
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate has uncommitted changes; resolve draft before CAPA creation.",
                    )
            self._assert_capa_has_no_dirty_legal_intents(
                session, case_id=row.id, operation="creation",
            )
            self._assert_capa_has_no_pending_certificate_versions(
                session, case_id=row.id, operation="creation",
            )
            self._assert_case_has_no_open_capa_cycle(session, row.id)
            self._assert_mutation_session_clean(session, operation="CAPA creation")
        actor = self._get_or_create_app_user(session, user)
        capa_cycle = CapaCycle(
            case_id=row.id,
            round_no=self._next_capa_round_no(session, row.id),
            requested_on=requested_on,
            incoming_reference=incoming_reference,
            submitted_on=None,
            assessed_on=None,
            assessor_user_id=None,
            assessor_name=None,
            result=None,
            status="requested",
            notes=notes,
        )
        session.add(capa_cycle)
        session.flush()
        after = self._serialize_capa_cycle(capa_cycle)
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="capa_cycle",
            entity_id=capa_cycle.id,
            action="capa_cycle.create",
            payload={
                "case_id": row.id,
                "round_no": capa_cycle.round_no,
                "status": capa_cycle.status,
                "reason": reason,
            },
            before=None,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_capa_cycle(capa_cycle, audit_event_id=audit_event.id)

    def update_capa_cycle(
        self,
        session: Session,
        *,
        capa_cycle_id: str,
        expected_version: int,
        requested_on,
        incoming_reference: str | None = None,
        notes: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {"capa.edit"})
        row = self._lock_capa_parent_then_refresh(
            session, capa_cycle_id=capa_cycle_id, operation="CAPA update",
        )
        # The read-only parent admission allows unrelated Session drafts;
        # the actual mutation must fence them before its first autoflush.
        self._assert_mutation_session_clean(session, operation="CAPA update")
        self._assert_latest_capa_cycle(session, row)
        self._assert_expected_version(row, expected_version, label="capa_cycle")
        if row.status not in {"requested", CAPA_REJECTED_STATUS}:
            raise HTTPException(
                status_code=409,
                detail="CAPA cycle can only be updated while requested or rejected.",
            )
        actor = self._get_or_create_app_user(session, user)
        provided = self._provided_fields(fields_set, {"requested_on", "incoming_reference", "notes"})
        before = self._snapshot_fields(row, ["requested_on", "incoming_reference", "notes", "status"])
        self._assign_provided(
            row,
            {"requested_on": requested_on, "incoming_reference": incoming_reference, "notes": notes},
            provided,
        )
        after = self._snapshot_fields(row, ["requested_on", "incoming_reference", "notes", "status"])
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="capa_cycle",
            entity_id=row.id,
            action="capa_cycle.update",
            payload={"reason": reason},
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_capa_cycle(row, audit_event_id=audit_event.id)

    def submit_capa_cycle(
        self,
        session: Session,
        *,
        capa_cycle_id: str,
        expected_version: int,
        submitted_on,
        notes: str | None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {"capa.edit"})
        row = self._lock_capa_parent_then_refresh(
            session, capa_cycle_id=capa_cycle_id, operation="CAPA submit",
        )
        # The read-only parent admission allows unrelated Session drafts;
        # the actual mutation must fence them before its first autoflush.
        self._assert_mutation_session_clean(session, operation="CAPA submit")
        self._assert_latest_capa_cycle(session, row)
        self._assert_expected_version(row, expected_version, label="capa_cycle")
        if row.status not in {"requested", CAPA_REJECTED_STATUS}:
            raise HTTPException(status_code=409, detail="CAPA cycle cannot be submitted from its current status.")
        actor = self._get_or_create_app_user(session, user)
        before = self._snapshot_fields(row, ["submitted_on", "status", "notes"])
        row.submitted_on = submitted_on
        row.notes = notes
        row.status = "submitted"
        after = self._snapshot_fields(row, ["submitted_on", "status", "notes"])
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="capa_cycle",
            entity_id=row.id,
            action="capa_cycle.submit",
            payload={"reason": reason},
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_capa_cycle(row, audit_event_id=audit_event.id)

    def assess_capa_cycle(
        self,
        session: Session,
        *,
        capa_cycle_id: str,
        expected_version: int,
        assessed_on,
        assessor_name: str | None,
        result: str,
        notes: str | None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        require_permissions(user, {"capa.assess"})
        row = self._lock_capa_parent_then_refresh(
            session, capa_cycle_id=capa_cycle_id, operation="CAPA assess",
        )
        # The read-only parent admission allows unrelated Session drafts;
        # the actual mutation must fence them before its first autoflush.
        self._assert_mutation_session_clean(session, operation="CAPA assess")
        self._assert_latest_capa_cycle(session, row)
        self._assert_expected_version(row, expected_version, label="capa_cycle")
        normalized_result = (result or "").strip().lower()
        if normalized_result not in {CAPA_ACCEPTED_STATUS, CAPA_REJECTED_STATUS}:
            raise HTTPException(status_code=422, detail="CAPA assessment result must be accepted or rejected.")
        if row.status != "submitted":
            raise HTTPException(status_code=409, detail="Only submitted CAPA cycles can be assessed.")
        actor = self._get_or_create_app_user(session, user)
        resolved_assessor_name = actor.display_name or actor.username
        before = self._snapshot_fields(row, ["assessed_on", "assessor_user_id", "assessor_name", "result", "status", "notes"])
        row.assessed_on = assessed_on
        row.assessor_user_id = actor.id
        row.assessor_name = resolved_assessor_name
        row.result = normalized_result
        row.status = normalized_result
        row.notes = notes
        after = self._snapshot_fields(row, ["assessed_on", "assessor_user_id", "assessor_name", "result", "status", "notes"])
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="capa_cycle",
            entity_id=row.id,
            action="capa_cycle.assess",
            payload={
                "reason": reason,
                "assessor_name_input": assessor_name,
                "assessor_name_resolved": resolved_assessor_name,
                "assessor_user_id": actor.id,
            },
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_capa_cycle(row, audit_event_id=audit_event.id)

    def upsert_case_application(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int | None = None,
        submitted_on,
        dossier_code: str | None,
        dossier_reference: str | None,
        applicant_name: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {"case.edit"})
        provided = self._provided_fields(
            fields_set,
            {"submitted_on", "dossier_code", "applicant_name"},
        )
        if (fields_set is not None and "dossier_reference" in provided) or (
            fields_set is None and dossier_reference is not None
        ):
            raise HTTPException(status_code=422, detail="dossier_reference is a read-only compatibility field.")
        # SQLAlchemy can autoflush every Case/Site's pending drafts on the
        # first Case lock. Fence actual Session changes before owner retrieval;
        # a no-op dirty marker is not an independent write intent.
        with session.no_autoflush:
            self._assert_mutation_session_clean(
                session, operation="application update",
            )
        # The Case lock must refresh the ORM identity before terminal-state
        # eligibility; a SELECT of Case.id alone leaves an older cached state.
        row = self._lock_case(session, case_id)
        self._assert_case_not_terminal(row, operation="application update")
        stage = session.scalars(
            select(CaseApplication).where(CaseApplication.case_id == row.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).first()
        if stage is None:
            if expected_version is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Case application does not exist for the supplied expected_version.",
                )
        elif expected_version is None:
            raise HTTPException(
                status_code=409,
                detail="Case application already exists; expected_version is required to update it.",
            )
        else:
            self._assert_expected_version(stage, expected_version, label="case_application")
        actor = self._get_or_create_app_user(session, user)
        if stage is None:
            stage = CaseApplication(case_id=row.id)
            session.add(stage)
            session.flush()
        before = self._snapshot_fields(
            stage,
            ["submitted_on", "dossier_code", "dossier_reference", "applicant_name"],
        )
        self._assign_provided(
            stage,
            {
                "submitted_on": submitted_on,
                "dossier_code": dossier_code,
                "applicant_name": applicant_name,
            },
            provided,
        )
        after = self._snapshot_fields(
            stage,
            ["submitted_on", "dossier_code", "dossier_reference", "applicant_name"],
        )
        inspection_event = self._write_inspection_event(
            session,
            case_id=row.id,
            event_type=(
                InspectionEventType.APPLICATION_SUBMITTED
                if "submitted_on" in provided and before["submitted_on"] is None and stage.submitted_on is not None
                else None
            ),
            payload=self._build_stage_payload(
                stage="case_application",
                submitted_on=None if submitted_on is None else submitted_on.isoformat(),
                dossier_code=dossier_code,
                applicant_name=applicant_name,
                reason=reason,
            ),
        )
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="case_application",
            entity_id=row.id,
            action="case_application.upsert",
            payload=self._build_stage_payload(
                submitted_on=None if submitted_on is None else submitted_on.isoformat(),
                dossier_code=dossier_code,
                dossier_reference=dossier_reference,
                applicant_name=applicant_name,
                reason=reason,
                inspection_event_id=None if inspection_event is None else inspection_event.id,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "case_id": row.id,
            "row_version": stage.row_version,
            "submitted_on": stage.submitted_on,
            "dossier_code": stage.dossier_code,
            "dossier_reference": stage.dossier_reference,
            "applicant_name": stage.applicant_name,
            "audit_event_id": audit_event.id,
            "inspection_event_id": None if inspection_event is None else inspection_event.id,
        }

    def upsert_case_assessment(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int | None = None,
        assessed_on,
        assessor_name: str | None,
        assessment_result: str | None,
        notes: str | None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {"case.edit"})
        provided = self._provided_fields(fields_set, {"assessed_on", "assessor_name", "assessment_result", "notes"})
        # Resolve the persisted owner only after excluding foreign pending
        # writes: the Case FOR UPDATE lookup otherwise autoflushes the Session.
        with session.no_autoflush:
            self._assert_mutation_session_clean(
                session, operation="assessment update",
            )
        # Serialize null-token create/update on a freshly locked Case owner.
        row = self._lock_case(session, case_id)
        self._assert_case_not_terminal(row, operation="assessment update")
        stage = session.scalars(
            select(CaseAssessment).where(CaseAssessment.case_id == row.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).first()
        if stage is None:
            if expected_version is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Case assessment does not exist for the supplied expected_version.",
                )
        elif expected_version is None:
            raise HTTPException(
                status_code=409,
                detail="Case assessment already exists; expected_version is required to update it.",
            )
        else:
            self._assert_expected_version(stage, expected_version, label="case_assessment")
        actor = self._get_or_create_app_user(session, user)
        if stage is None:
            stage = CaseAssessment(case_id=row.id)
            session.add(stage)
            session.flush()
        before = self._snapshot_fields(
            stage,
            ["assessed_on", "assessor_name", "assessment_result", "notes"],
        )
        self._assign_provided(
            stage,
            {
                "assessed_on": assessed_on,
                "assessor_name": assessor_name,
                "assessment_result": assessment_result,
                "notes": notes,
            },
            provided,
        )
        after = self._snapshot_fields(
            stage,
            ["assessed_on", "assessor_name", "assessment_result", "notes"],
        )
        milestone_changed = any(
            before.get(field_name) != after.get(field_name)
            for field_name in ("assessed_on", "assessor_name", "assessment_result")
        )
        inspection_event = self._write_inspection_event(
            session,
            case_id=row.id,
            event_type=InspectionEventType.ASSESSMENT_COMPLETED if stage.assessed_on is not None and milestone_changed else None,
            payload=self._build_stage_payload(
                stage="case_assessment",
                assessed_on=None if stage.assessed_on is None else stage.assessed_on.isoformat(),
                assessor_name=stage.assessor_name,
                assessment_result=stage.assessment_result,
                reason=reason,
            ),
        )
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="case_assessment",
            entity_id=row.id,
            action="case_assessment.upsert",
            payload=self._build_stage_payload(
                assessed_on=None if assessed_on is None else assessed_on.isoformat(),
                assessor_name=assessor_name,
                assessment_result=assessment_result,
                notes=notes,
                reason=reason,
                inspection_event_id=None if inspection_event is None else inspection_event.id,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "case_id": row.id,
            "row_version": stage.row_version,
            "assessed_on": stage.assessed_on,
            "assessor_name": stage.assessor_name,
            "assessment_result": stage.assessment_result,
            "notes": stage.notes,
            "audit_event_id": audit_event.id,
            "inspection_event_id": None if inspection_event is None else inspection_event.id,
        }

    def upsert_inspection_plan(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int | None = None,
        plan_start_on,
        plan_end_on,
        planning_sheet_name: str | None,
        decision_document_hint: str | None,
        decision_reference: str | None = None,
        decision_date: date | None = None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        provided = self._provided_fields(
            fields_set,
            {"plan_start_on", "plan_end_on", "planning_sheet_name", "decision_document_hint", "decision_reference", "decision_date"},
        )
        # Legacy service callers omit fields_set and pass default None for
        # compatibility decision projections. Only non-None supplied values
        # constitute an attempted decision write at this internal boundary.
        # HTTP callers retain explicit-null detection via model_fields_set.
        if fields_set is None:
            if decision_reference is None:
                provided.discard("decision_reference")
            if decision_date is None:
                provided.discard("decision_date")
        # Process B owns all legal decision source atoms. Plan PATCH is schedule only.
        # Reject even explicit null: a legacy compatibility scalar cannot be used
        # to clear/reissue a persisted InspectionDecision or forge DECISION_ISSUED.
        if {"decision_reference", "decision_date"} & provided:
            raise HTTPException(
                status_code=422,
                detail="Decision reference/date are read-only compatibility projections; record an issued QDKT through its decision owner.",
            )
        if (fields_set is not None and "decision_document_hint" in provided) or (
            fields_set is None and decision_document_hint is not None
        ):
            raise HTTPException(status_code=422, detail="decision_document_hint is a read-only compatibility field.")
        # Read persisted parent/plan under one SELECT-only admission. Cached
        # operator drafts must not autoflush or be discarded by refresh.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before inspection plan update.",
                )
            row = self._lock_case(session, case_id)
            self._assert_case_not_terminal(row, operation="inspection plan update")
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, InspectionPlan)
                    and cached.case_id == row.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection plan has uncommitted changes; resolve draft before update.",
                    )
            stage = session.scalars(
                select(InspectionPlan).where(InspectionPlan.case_id == row.id)
                .with_for_update().execution_options(populate_existing=True)
            ).first()
        if stage is None:
            if expected_version is not None:
                raise HTTPException(status_code=409, detail="Inspection plan does not exist for supplied expected_version.")
        elif expected_version is None:
            raise HTTPException(status_code=409, detail="Inspection plan already exists; expected_version is required.")
        else:
            self._assert_expected_version(stage, expected_version, label="inspection_plan")
        # Validate the effective schedule, including untouched canonical
        # values during a partial PATCH. Historical inconsistent schedules
        # remain readable and metadata-only edits are not silently rewritten.
        if {"plan_start_on", "plan_end_on"} & provided:
            effective_start = plan_start_on if "plan_start_on" in provided else (None if stage is None else stage.plan_start_on)
            effective_end = plan_end_on if "plan_end_on" in provided else (None if stage is None else stage.plan_end_on)
            if effective_end is not None and effective_start is None:
                raise HTTPException(status_code=422, detail="Inspection plan end date requires a start date.")
            if effective_start is not None and effective_end is not None and effective_start > effective_end:
                raise HTTPException(status_code=422, detail="Inspection plan start date must not be after its end date.")
        # The SELECT-only admission preserves 404/409/422 precedence, including
        # invalid schedule dates, without flushing foreign operator drafts.
        # Fence the whole Session only at the actual mutation boundary.
        with session.no_autoflush:
            self._assert_mutation_session_clean(
                session, operation="inspection plan update",
            )
        actor = self._get_or_create_app_user(session, user)
        if stage is None:
            stage = InspectionPlan(case_id=row.id)
            session.add(stage)
            session.flush()
        before = self._snapshot_fields(
            stage,
            ["plan_start_on", "plan_end_on", "planning_sheet_name", "decision_reference", "decision_date"],
        )
        self._assign_provided(
            stage,
            {
                "plan_start_on": plan_start_on,
                "plan_end_on": plan_end_on,
                "planning_sheet_name": planning_sheet_name,
            },
            provided,
        )
        after = self._snapshot_fields(
            stage,
            ["plan_start_on", "plan_end_on", "planning_sheet_name", "decision_reference", "decision_date"],
        )
        has_stage_changes = before != after
        plan_event = self._write_inspection_event(
            session,
            case_id=row.id,
            event_type=InspectionEventType.PLAN_CREATED
            if (
                (before["plan_start_on"] is None and before["plan_end_on"] is None)
                and (stage.plan_start_on is not None or stage.plan_end_on is not None)
            )
            else None,
            payload=self._build_stage_payload(
                stage="inspection_plan",
                plan_start_on=None if stage.plan_start_on is None else stage.plan_start_on.isoformat(),
                plan_end_on=None if stage.plan_end_on is None else stage.plan_end_on.isoformat(),
                planning_sheet_name=stage.planning_sheet_name,
                decision_reference=stage.decision_reference,
                decision_date=None if stage.decision_date is None else stage.decision_date.isoformat(),
                reason=reason,
            ),
        )
        inspection_event = plan_event
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="inspection_plan",
            entity_id=row.id,
            action="inspection_plan.upsert",
            payload=self._build_stage_payload(
                plan_start_on=None if plan_start_on is None else plan_start_on.isoformat(),
                plan_end_on=None if plan_end_on is None else plan_end_on.isoformat(),
                planning_sheet_name=planning_sheet_name,
                decision_reference=decision_reference,
                decision_date=None if decision_date is None else decision_date.isoformat(),
                reason=reason,
                inspection_event_id=None if inspection_event is None else inspection_event.id,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "case_id": row.id,
            "row_version": stage.row_version,
            "plan_start_on": stage.plan_start_on,
            "plan_end_on": stage.plan_end_on,
            "planning_sheet_name": stage.planning_sheet_name,
            "decision_document_hint": stage.decision_document_hint,
            "decision_reference": stage.decision_reference,
            "decision_date": stage.decision_date,
            "audit_event_id": audit_event.id,
            "inspection_event_id": None if inspection_event is None else inspection_event.id,
        }

    def upsert_inspection_outcome(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int | None = None,
        inspected_on,
        inspected_to_on,
        decision_reference: str | None,
        bbkt_reference: str | None,
        outcome_result: str | None,
        minutes_recorded_on: date | None = None,
        minutes_recorded_time=None,
        compliance_due_on: date | None = None,
        reason: str | None,
        user: AuthenticatedUser,
        fields_set: set[str] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        provided = self._provided_fields(
            fields_set,
            {
                "inspected_on", "inspected_to_on", "decision_reference", "bbkt_reference",
                "outcome_result", "minutes_recorded_on", "minutes_recorded_time", "compliance_due_on",
            },
        )
        if (fields_set is not None and {"decision_reference", "bbkt_reference"} & provided) or (
            fields_set is None and (decision_reference is not None or bbkt_reference is not None)
        ):
            raise HTTPException(status_code=422, detail="decision_reference and bbkt_reference are read-only compatibility fields.")
        # Admission is read-only until persisted Case/Outcome ownership and
        # expected_version have been checked. Never autoflush or overwrite
        # dirty operator drafts via populate_existing.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before inspection outcome update.",
                )
            row = self._lock_case(session, case_id)
            self._assert_case_not_terminal(row, operation="inspection outcome update")
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, InspectionOutcome)
                    and cached.case_id == row.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before update.",
                    )
        if "inspected_to_on" in provided and "inspected_on" in provided and inspected_on is None and inspected_to_on is not None:
            raise HTTPException(status_code=422, detail="Inspection outcome end date requires a start date.")
        if "inspected_on" in provided and "inspected_to_on" in provided and inspected_on is not None and inspected_to_on is not None and inspected_on > inspected_to_on:
            raise HTTPException(status_code=422, detail="Inspection outcome start date must not be after its end date.")
        with session.no_autoflush:
            stage = session.scalars(
                select(InspectionOutcome).where(InspectionOutcome.case_id == row.id)
                .with_for_update().execution_options(populate_existing=True)
            ).first()
        if stage is None:
            if expected_version is not None:
                raise HTTPException(status_code=409, detail="Inspection outcome does not exist for supplied expected_version.")
        elif expected_version is None:
            raise HTTPException(status_code=409, detail="Inspection outcome already exists; expected_version is required.")
        else:
            self._assert_expected_version(stage, expected_version, label="inspection_outcome")
        new_stage = stage is None
        if new_stage:
            # Stay transient while validating request fields. An invalid
            # compatibility date or minutes time must not INSERT an Outcome
            # (nor autoflush unrelated operator drafts) before HTTP 422.
            stage = InspectionOutcome(case_id=row.id, inspection_period_state=None)
        has_compatibility_period = "inspected_on" in provided or "inspected_to_on" in provided
        effective_start = inspected_on if "inspected_on" in provided else stage.inspected_on
        effective_end = inspected_to_on if "inspected_to_on" in provided else stage.inspected_to_on
        if effective_start is None and effective_end is not None:
            raise HTTPException(status_code=422, detail="Inspection outcome end date requires a start date.")
        if effective_start is not None and effective_end is not None and effective_start > effective_end:
            raise HTTPException(status_code=422, detail="Inspection outcome start date must not be after its end date.")
        canonical_end = effective_end or effective_start
        if has_compatibility_period and stage.inspection_period_state not in {None, "KNOWN"}:
            raise HTTPException(
                status_code=409,
                detail="Inspection outcome has a source-owned non-KNOWN period state and requires a state-aware mutation contract.",
            )
        with session.no_autoflush:
            if new_stage:
                period_segments = []
            else:
                for cached in tuple(session.dirty):
                    if (
                        isinstance(cached, InspectionPeriodSegment)
                        and cached.inspection_outcome_id == stage.id
                        and session.is_modified(cached, include_collections=False)
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail="Inspection period segment has uncommitted changes; resolve draft before outcome update.",
                        )
                period_segments = list(
                    session.scalars(
                        select(InspectionPeriodSegment)
                        .where(InspectionPeriodSegment.inspection_outcome_id == stage.id)
                        .order_by(InspectionPeriodSegment.ordinal)
                        .execution_options(populate_existing=True)
                    )
                )
        if has_compatibility_period and len(period_segments) > 1:
            raise HTTPException(
                status_code=409,
                detail="Inspection outcome has multiple canonical period segments and cannot be changed by the compatibility endpoint.",
            )
        if has_compatibility_period and len(period_segments) == 1 and period_segments[0].ordinal != 1:
            raise HTTPException(
                status_code=409,
                detail="Inspection outcome has an invalid canonical single-segment ordinal.",
            )
        effective_minutes_on = (
            minutes_recorded_on if "minutes_recorded_on" in provided
            else stage.minutes_recorded_on
        )
        effective_minutes_time = (
            minutes_recorded_time if "minutes_recorded_time" in provided
            else stage.minutes_recorded_time
        )
        if effective_minutes_time is not None and effective_minutes_on is None:
            raise HTTPException(status_code=422, detail="Minutes time requires a minutes date.")
        # Preserve validation errors above; only an admitted outcome mutation
        # may flush pending operator intents from any Case/Site in this Session.
        with session.no_autoflush:
            self._assert_mutation_session_clean(
                session, operation="inspection outcome update",
            )
        if new_stage:
            # Only an admitted create may participate in SQL writes and audit.
            session.add(stage)
            session.flush()
        actor = self._get_or_create_app_user(session, user)
        before = self._snapshot_fields(
            stage,
            ["inspected_on", "inspected_to_on", "inspection_period_state", "outcome_result", "minutes_recorded_on", "minutes_recorded_time", "compliance_due_on"],
        )
        if has_compatibility_period:
            # The compatibility endpoint owns exactly one canonical segment.
            # A missing end date is the proven one-day representation.
            if effective_start is None:
                for segment in period_segments:
                    session.delete(segment)
                stage.inspected_on = None
                stage.inspected_to_on = None
                stage.inspection_period_state = "KNOWN"
            elif not period_segments:
                session.add(
                    InspectionPeriodSegment(
                        inspection_outcome_id=stage.id,
                        ordinal=1,
                        started_on=effective_start,
                        ended_on=canonical_end,
                    )
                )
            else:
                period_segments[0].started_on = effective_start
                period_segments[0].ended_on = canonical_end
            stage.inspected_on = effective_start
            stage.inspected_to_on = canonical_end
            stage.inspection_period_state = "KNOWN"
        self._assign_provided(
            stage,
            {
                "outcome_result": outcome_result,
                "minutes_recorded_on": minutes_recorded_on,
                "minutes_recorded_time": minutes_recorded_time,
                "compliance_due_on": compliance_due_on,
            },
            provided,
        )
        after = self._snapshot_fields(
            stage,
            ["inspected_on", "inspected_to_on", "inspection_period_state", "outcome_result", "minutes_recorded_on", "minutes_recorded_time", "compliance_due_on"],
        )
        has_stage_changes = before != after
        inspection_event = self._write_inspection_event(
            session,
            case_id=row.id,
            event_type=(
                InspectionEventType.OUTCOME_RECORDED
                if "outcome_result" in provided and before["outcome_result"] is None and stage.outcome_result is not None
                else None
            ),
            payload=self._build_stage_payload(
                stage="inspection_outcome",
                inspected_on=None if stage.inspected_on is None else stage.inspected_on.isoformat(),
                inspected_to_on=None if stage.inspected_to_on is None else stage.inspected_to_on.isoformat(),
                outcome_result=stage.outcome_result,
                minutes_recorded_on=None if stage.minutes_recorded_on is None else stage.minutes_recorded_on.isoformat(),
                minutes_recorded_time=None if stage.minutes_recorded_time is None else stage.minutes_recorded_time.isoformat(),
                compliance_due_on=None if stage.compliance_due_on is None else stage.compliance_due_on.isoformat(),
                reason=reason,
            ),
        )
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="inspection_outcome",
            entity_id=row.id,
            action="inspection_outcome.upsert",
            payload=self._build_stage_payload(
                inspected_on=None if inspected_on is None else inspected_on.isoformat(),
                inspected_to_on=None if canonical_end is None else canonical_end.isoformat(),
                outcome_result=outcome_result,
                minutes_recorded_on=None if minutes_recorded_on is None else minutes_recorded_on.isoformat(),
                minutes_recorded_time=None if minutes_recorded_time is None else minutes_recorded_time.isoformat(),
                compliance_due_on=None if compliance_due_on is None else compliance_due_on.isoformat(),
                reason=reason,
                inspection_event_id=None if inspection_event is None else inspection_event.id,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "case_id": row.id,
            "row_version": stage.row_version,
            "inspected_on": stage.inspected_on,
            "inspected_to_on": stage.inspected_to_on,
            "inspection_period_state": stage.inspection_period_state,
            "decision_reference": stage.decision_reference,
            "bbkt_reference": stage.bbkt_reference,
            "outcome_result": stage.outcome_result,
            "final_evaluation": stage.final_evaluation,
            "minutes_recorded_on": stage.minutes_recorded_on,
            "minutes_recorded_time": stage.minutes_recorded_time,
            "compliance_due_on": stage.compliance_due_on,
            "audit_event_id": audit_event.id,
            "inspection_event_id": None if inspection_event is None else inspection_event.id,
        }

    def upsert_inspection_period_segments(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int | None,
        segments: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Replace an explicitly user-entered, ordered actual visit sequence."""
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        # The authoritative replace-all admission is SELECT-only. Reused
        # Sessions may hold an unrelated pending Company and locally edited
        # Case/Outcome/Segment rows. Do not autoflush or overwrite those drafts.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before period replacement.",
                )
            case = self._lock_case(session, case_id)
            self._assert_case_not_terminal(case, operation="inspection period update")
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, InspectionOutcome)
                    and cached.case_id == case.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before period replacement.",
                    )
            outcome = session.scalar(
                select(InspectionOutcome).where(InspectionOutcome.case_id == case.id)
                .execution_options(populate_existing=True)
            )
            readiness = inspection_period_edit_readiness(
                outcome=outcome, terminal_case=False,
            )
            if not readiness["available"]:
                raise HTTPException(
                    status_code=409,
                    detail="Inspection outcome period is source-owned or unclassified and cannot be replaced by runtime segments.",
                )
            if outcome is None:
                if expected_version is not None:
                    raise HTTPException(status_code=409, detail="Inspection period initialization requires a null expected_version.")
            else:
                if expected_version is None:
                    raise HTTPException(status_code=409, detail="Existing inspection outcome requires an expected_version.")
                self._assert_expected_version(outcome, expected_version, label="inspection_outcome")
            normalized = sorted(segments, key=lambda item: item["ordinal"])
            if not normalized:
                raise HTTPException(status_code=422, detail="Inspection period requires at least one ordered segment.")
            expected_ordinals = list(range(1, len(normalized) + 1))
            actual_ordinals = [item["ordinal"] for item in normalized]
            if actual_ordinals != expected_ordinals:
                raise HTTPException(status_code=422, detail="Inspection period segments must use contiguous ordinals starting at 1.")
            for item in normalized:
                if item["started_on"] > item["ended_on"]:
                    raise HTTPException(status_code=422, detail="Inspection period segment start date must not be after end date.")
            # Ordinals are the actual visit sequence, not just a sortable
            # presentation key. Never persist overlapping or reverse-ordered
            # visits: each interval must start strictly after the prior end.
            # This is admission-only, before deleting/creating any segments
            # or flushing unrelated operator drafts.
            for prior, current in zip(normalized, normalized[1:]):
                if current["started_on"] <= prior["ended_on"]:
                    raise HTTPException(
                        status_code=422,
                        detail="Inspection period segments must be strictly ordered and non-overlapping.",
                    )
            if outcome is None:
                existing = []
            else:
                for cached in tuple(session.dirty):
                    if (
                        isinstance(cached, InspectionPeriodSegment)
                        and cached.inspection_outcome_id == outcome.id
                        and session.is_modified(cached, include_collections=False)
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail="Inspection period segment has uncommitted changes; resolve draft before replacement.",
                        )
                existing = list(session.scalars(
                    select(InspectionPeriodSegment)
                    .where(InspectionPeriodSegment.inspection_outcome_id == outcome.id)
                    .order_by(InspectionPeriodSegment.ordinal)
                    .execution_options(populate_existing=True)
                ))
            # Replace-all flushes the entire reused Session, not just this
            # Case's period graph. Refuse independent operator drafts first.
            self._assert_mutation_session_clean(session, operation="inspection period replacement")
        if outcome is None:
            outcome = InspectionOutcome(case_id=case.id, inspection_period_state="KNOWN")
            session.add(outcome)
            session.flush()
        before = {
            "inspection_period_state": outcome.inspection_period_state,
            "segments": [
                {"ordinal": item.ordinal, "started_on": item.started_on, "ended_on": item.ended_on}
                for item in existing
            ],
        }
        for item in existing:
            session.delete(item)
        # A replace-all may reuse ordinal 1..N. SQLAlchemy can otherwise
        # INSERT before DELETE during the next implicit flush and violate
        # the unique (inspection_outcome_id, ordinal) constraint.
        # Keep both stages in this same transaction; audit BEFORE is captured.
        session.flush()
        for item in normalized:
            session.add(InspectionPeriodSegment(
                inspection_outcome_id=outcome.id,
                ordinal=item["ordinal"],
                started_on=item["started_on"],
                ended_on=item["ended_on"],
            ))
        if len(normalized) == 1:
            outcome.inspected_on = normalized[0]["started_on"]
            outcome.inspected_to_on = normalized[0]["ended_on"]
        else:
            # A multi-segment visit must never be represented as a fabricated envelope.
            outcome.inspected_on = None
            outcome.inspected_to_on = None
        outcome.inspection_period_state = "KNOWN"
        outcome.row_version += 1
        actor = self._get_or_create_app_user(session, user)
        session.flush()
        after = {
            "inspection_period_state": outcome.inspection_period_state,
            "segments": [
                {"ordinal": item.ordinal, "started_on": item.started_on, "ended_on": item.ended_on}
                for item in session.scalars(
                    select(InspectionPeriodSegment)
                    .where(InspectionPeriodSegment.inspection_outcome_id == outcome.id)
                    .order_by(InspectionPeriodSegment.ordinal)
                )
            ],
        }
        inspection_event = self._write_inspection_event(
            session,
            case_id=case.id,
            event_type=InspectionEventType.INSPECTION_EXECUTED if not before["segments"] else None,
            payload={"stage": "inspection_period", "segments": after["segments"], "reason": reason},
        )
        audit = self._write_audit_event(
            session,
            actor=actor,
            entity_type="inspection_outcome",
            entity_id=outcome.id,
            action="inspection_period_segments.replace",
            payload={"reason": reason, "inspection_event_id": None if inspection_event is None else inspection_event.id},
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return self._serialize_inspection_outcome(
            outcome,
            audit_event_id=audit.id,
            inspection_event_id=None if inspection_event is None else inspection_event.id,
        )

    def _serialize_approval_submission(self, row: InspectionApprovalSubmission) -> dict[str, Any]:
        return {
            "approval_submission_id": row.id, "case_id": row.case_id, "row_version": row.row_version,
            "stage": row.stage, "round_no": row.round_no, "reference": row.reference,
            "submitted_on": row.submitted_on, "submitted_time": row.submitted_time,
            "completed_on": row.completed_on, "completed_time": row.completed_time,
            "pct_submission_id": row.pct_submission_id,
        }

    def _serialize_inspection_outcome(self, row: InspectionOutcome, *, audit_event_id: str | None, inspection_event_id: str | None) -> dict[str, Any]:
        return {
            "case_id": row.case_id, "row_version": row.row_version, "inspected_on": row.inspected_on,
            "inspected_to_on": row.inspected_to_on, "inspection_period_state": row.inspection_period_state,
            "decision_reference": row.decision_reference, "bbkt_reference": row.bbkt_reference,
            "outcome_result": row.outcome_result, "final_evaluation": row.final_evaluation,
            "minutes_recorded_on": row.minutes_recorded_on, "minutes_recorded_time": row.minutes_recorded_time,
            "compliance_due_on": row.compliance_due_on, "audit_event_id": audit_event_id,
            "inspection_event_id": inspection_event_id,
        }

    def finalize_inspection_outcome(self, session: Session, *, case_id: str, expected_version: int, final_evaluation: str, reason: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        # Case transitions write the owning row. Serialize terminal-state
        # eligibility before finalizing an outcome and creating an audit fact.
        # Enforce HTTP-equivalent RBAC at the canonical mutation owner
        # before checking resource identity, locks, version or audit.
        if INSPECTION_EDIT_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: inspection.edit.")
        # Before the intentional evaluation/audit write, every owner check
        # must be SELECT-only. Do not autoflush unrelated drafts or discard
        # cached Case/Outcome edits with populate_existing.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before final evaluation.",
                )
            row = self._lock_case(session, case_id)
            self._assert_case_not_terminal(row, operation="inspection final evaluation")
            if row.state not in FINAL_EVALUATION_ELIGIBLE_CASE_STATES:
                raise HTTPException(
                    status_code=409,
                    detail="Case state is not eligible for inspection final evaluation.",
                )
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, InspectionOutcome)
                    and cached.case_id == row.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection outcome has uncommitted changes; resolve draft before final evaluation.",
                    )
            stage = session.scalars(
                select(InspectionOutcome).where(InspectionOutcome.case_id == row.id)
                .execution_options(populate_existing=True)
            ).first()
            if stage is None:
                raise HTTPException(status_code=422, detail="Inspection outcome must exist before final evaluation.")
            self._assert_expected_version(stage, expected_version, label="inspection_outcome")
            if stage.final_evaluation is not None:
                if stage.final_evaluation == final_evaluation:
                    return self._serialize_inspection_outcome(stage, audit_event_id=None, inspection_event_id=None)
                raise HTTPException(status_code=409, detail="Inspection final evaluation is immutable once set.")
            if not str(final_evaluation).strip():
                raise HTTPException(status_code=422, detail="Inspection final evaluation is required.")
            # Finalization must not treat a pending, unsubmitted CAPA round
            # as absent from the latest-cycle gate. The later actor/audit
            # flush would otherwise insert it alongside a final evaluation.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == row.id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before final evaluation.",
                    )
            # The CAPA eligibility check refreshes the latest cycle with
            # populate_existing. Refuse any dirty CAPA draft for this Case
            # before that refresh or a successful finalization/audit flush.
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, CapaCycle)
                    and cached.case_id == row.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before final evaluation.",
                    )
            self._assert_latest_capa_accepted_if_present(
                session, row.id,
                blocked_detail="Latest CAPA cycle must be accepted before final evaluation.",
            )
            # A successful evaluation/audit flush is Session-wide. Do not
            # accidentally save an unrelated Case/Site operator draft.
            self._assert_mutation_session_clean(session, operation="inspection final evaluation")
        before = self._snapshot_fields(stage, ["outcome_result", "final_evaluation"])
        stage.final_evaluation = final_evaluation
        actor = self._get_or_create_app_user(session, user)
        audit = self._write_audit_event(session, actor=actor, entity_type="inspection_outcome", entity_id=stage.id, action="inspection_outcome.finalize", payload=self._build_stage_payload(final_evaluation=final_evaluation, reason=reason), before=before, after=self._snapshot_fields(stage, ["outcome_result", "final_evaluation"]), reason=reason)
        session.flush()
        return self._serialize_inspection_outcome(stage, audit_event_id=audit.id, inspection_event_id=None)

    def _assert_approval_has_no_pending_inspection_outcome(
        self, session: Session, *, case_id: str, operation: str,
    ) -> None:
        """Reject a separate unsubmitted outcome before PCT/CT mutation flush.

        Caller holds the Case lock and session.no_autoflush. Check original
        owner for locally reparented dirty outcomes, not just cached case_id.
        """
        for pending in tuple(session.new):
            if isinstance(pending, InspectionOutcome) and pending.case_id == case_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"Inspection outcome has uncommitted changes; resolve draft before approval {operation}.",
                )
        for cached in tuple(session.dirty):
            if not isinstance(cached, InspectionOutcome):
                continue
            original_cases = inspect(cached).attrs.case_id.history.deleted
            if (
                (cached.case_id == case_id or case_id in original_cases)
                and session.is_modified(cached, include_collections=False)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Inspection outcome has uncommitted changes; resolve draft before approval {operation}.",
                )

    def _assert_approval_has_no_pending_certificate(
        self, session: Session, *, case_id: str, operation: str,
    ) -> None:
        """A PCT/CT flush may not insert a separately staged Certificate."""
        for pending in tuple(session.new):
            if isinstance(pending, Certificate) and pending.case_id == case_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"Certificate has uncommitted changes; resolve draft before approval {operation}.",
                )

    def create_approval_submission(self, session: Session, *, case_id: str, stage: str, reference: str | None, submitted_on: date | None, submitted_time, pct_submission_id: str | None, reason: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        # Enforce HTTP-equivalent RBAC at the canonical mutation owner
        # before checking resource identity, locks, version or audit.
        if INSPECTION_EDIT_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: inspection.edit.")
        try:
            normalized_stage = validate_approval_stage(stage)
        except InspectionContractViolation as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            validate_time_requires_date(value_date=submitted_on, value_time=submitted_time, label="Approval submission")
        except InspectionContractViolation as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        # Pre-insert admission must not autoflush unrelated operator drafts.
        # populate_existing is required for committed ownership, but must
        # never silently discard a locally dirty Case or PCT parent.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before approval creation.",
                )
            # Lock and refresh the Case owner before terminal eligibility.
            row = self._lock_case(session, case_id)
            self._assert_case_not_terminal(row, operation="approval submission creation")
            if normalized_stage == "PCT" and pct_submission_id is not None:
                raise HTTPException(status_code=422, detail="PCT submission must not set pct_submission_id.")
            if normalized_stage == "CT":
                if pct_submission_id is None:
                    raise HTTPException(status_code=422, detail="CT submission requires pct_submission_id.")
                cached_parent = session.get(InspectionApprovalSubmission, pct_submission_id)
                if cached_parent is not None and session.is_modified(
                    cached_parent, include_collections=False,
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="PCT parent has uncommitted changes; resolve draft before CT creation.",
                    )
                # The Case lock fences concurrent mutations, but a cached
                # PCT still needs a committed, refreshed parent snapshot.
                parent = session.scalars(
                    select(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.id == pct_submission_id)
                    .execution_options(populate_existing=True)
                ).one_or_none()
                if parent is None:
                    raise HTTPException(status_code=404, detail="PCT approval submission not found.")
                try:
                    validate_ct_parent(child_case_id=row.id, parent_case_id=parent.case_id, parent_stage=parent.stage, parent_completed_on=parent.completed_on)
                except InspectionContractViolation as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
            self._assert_approval_has_no_pending_inspection_outcome(
                session, case_id=row.id, operation="creation",
            )
            self._assert_approval_has_no_pending_certificate(
                session, case_id=row.id, operation="creation",
            )
            # This approval creation may flush the caller's whole Session.
            # A separate unsubmitted CAPA round for this Case is an operator
            # draft, not an implicit side effect of the PCT/CT mutation.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == row.id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before approval creation.",
                    )
            # PCT/CT is independent from a legal refusal. Do not implicitly
            # insert an unsubmitted same-Case non-issuance decision at flush.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, CaseCertificateNonissuanceDecision)
                    and pending.case_id == row.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Non-issuance decision has uncommitted changes; resolve draft before approval creation.",
                    )
            # The post-admission INSERT flushes pending objects as well as
            # dirty ones. A separately staged round for this same Case must
            # not be silently inserted as a side effect of this mutation.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, InspectionApprovalSubmission)
                    and pending.case_id == row.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before creating another round.",
                    )
            # The post-admission INSERT also flushes dirty objects in the
            # reused Session. Do not persist edits to an earlier PCT/CT
            # round while allocating a new canonical round.
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionApprovalSubmission):
                    continue
                # Include the persisted owner when an operator has edited
                # case_id locally; current cached FK alone is not trustworthy.
                original_owners = inspect(cached).attrs.case_id.history.deleted
                if (
                    (cached.case_id == row.id or row.id in original_owners)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before creating another round.",
                    )
            rounds = list(session.scalars(select(InspectionApprovalSubmission.round_no).where(InspectionApprovalSubmission.case_id == row.id, InspectionApprovalSubmission.stage == normalized_stage)))
            try:
                round_no = next_approval_round(rounds)
            except InspectionContractViolation as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            self._assert_mutation_session_clean(session, operation="approval creation")
        submission = InspectionApprovalSubmission(case_id=row.id, stage=normalized_stage, round_no=round_no, reference=reference, submitted_on=submitted_on, submitted_time=submitted_time, pct_submission_id=pct_submission_id)
        session.add(submission)
        session.flush()
        actor = self._get_or_create_app_user(session, user)
        self._write_audit_event(session, actor=actor, entity_type="inspection_approval_submission", entity_id=submission.id, action="inspection_approval_submission.create", payload=self._serialize_approval_submission(submission), before={}, after=self._serialize_approval_submission(submission), reason=reason)
        session.flush()
        return self._serialize_approval_submission(submission)

    def complete_approval_submission(self, session: Session, *, approval_submission_id: str, expected_version: int, completed_on: date, completed_time, reason: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        # Enforce HTTP-equivalent RBAC at the canonical mutation owner
        # before checking resource identity, locks, version or audit.
        if INSPECTION_EDIT_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: inspection.edit.")
        # Parent admission must not autoflush unrelated operator drafts.
        # A cached approval draft must never be replaced by populate_existing.
        # The deliberate completion/audit flush happens only after admission.
        with session.no_autoflush:
            row = session.get(InspectionApprovalSubmission, approval_submission_id)
            if row is None:
                raise HTTPException(status_code=404, detail="Approval submission not found.")
            if session.is_modified(row, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Approval submission has uncommitted changes; resolve draft before completion.",
                )
            # _lock_case refreshes a cached Case via populate_existing.
            # Refuse the operator's uncommitted parent draft before that refresh.
            cached_case = session.get(Case, row.case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before approval completion.",
                )
            # Lock and refresh the persisted Case before terminal-state checks.
            parent = self._lock_case(session, row.case_id)
            self._assert_case_not_terminal(parent, operation="approval submission completion")
            row = session.scalars(
                select(InspectionApprovalSubmission)
                .where(InspectionApprovalSubmission.id == approval_submission_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if row is None:
                raise HTTPException(status_code=404, detail="Approval submission not found.")
            # A cached owner may predate another committed writer's reparent.
            if row.case_id != parent.id:
                raise HTTPException(status_code=409, detail="Approval submission Case owner changed; reload canonical submission.")
            self._assert_expected_version(row, expected_version, label="approval_submission")
            self._assert_approval_has_no_pending_inspection_outcome(
                session, case_id=parent.id, operation="completion",
            )
            self._assert_approval_has_no_pending_certificate(
                session, case_id=parent.id, operation="completion",
            )
            # This approval completion may flush the caller's whole Session.
            # A separate unsubmitted CAPA round for this Case is an operator
            # draft, not an implicit side effect of the PCT/CT mutation.
            for pending in tuple(session.new):
                if isinstance(pending, CapaCycle) and pending.case_id == parent.id:
                    raise HTTPException(
                        status_code=409,
                        detail="CAPA cycle has uncommitted changes; resolve draft before approval completion.",
                    )
            # Completion flush must not turn a separate legal refusal draft
            # into a recorded decision as a side effect of PCT/CT completion.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, CaseCertificateNonissuanceDecision)
                    and pending.case_id == parent.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Non-issuance decision has uncommitted changes; resolve draft before approval completion.",
                    )
            # A completion flush also writes other pending/dirty PCT/CT rows.
            # Do not persist a staged sibling round as an accidental side effect.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, InspectionApprovalSubmission)
                    and pending.case_id == parent.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before completion.",
                    )
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionApprovalSubmission):
                    continue
                original_cases = inspect(cached).attrs.case_id.history.deleted
                if (
                    (cached.case_id == parent.id or parent.id in original_cases)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval submission has uncommitted changes; resolve draft before completion.",
                    )
            # Completion will flush the whole Session, not just this round.
            # Protect append-only binding drafts that already belong to the
            # round or are being locally reparented into/out of it.
            for pending in tuple(session.new):
                if (
                    isinstance(pending, InspectionApprovalDocumentLink)
                    and pending.approval_submission_id == row.id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval document link has uncommitted changes; resolve draft before completion.",
                    )
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionApprovalDocumentLink):
                    continue
                original_round_ids = inspect(cached).attrs.approval_submission_id.history.deleted
                if (
                    (cached.approval_submission_id == row.id or row.id in original_round_ids)
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval document link has uncommitted changes; resolve draft before completion.",
                    )
            self._assert_mutation_session_clean(session, operation="approval completion")
        try:
            validate_approval_completion(
                existing_completed_on=row.completed_on,
                existing_completed_time=row.completed_time,
                submitted_on=row.submitted_on,
                submitted_time=row.submitted_time,
                completed_on=completed_on,
                completed_time=completed_time,
            )
        except InspectionContractViolation as exc:
            raise HTTPException(status_code=409 if row.completed_on is not None else 422, detail=str(exc)) from exc
        before = self._serialize_approval_submission(row)
        row.completed_on, row.completed_time = completed_on, completed_time
        actor = self._get_or_create_app_user(session, user)
        self._write_audit_event(session, actor=actor, entity_type="inspection_approval_submission", entity_id=row.id, action="inspection_approval_submission.complete", payload=self._build_stage_payload(completed_on=completed_on.isoformat(), completed_time=None if completed_time is None else completed_time.isoformat(), reason=reason), before=before, after=self._serialize_approval_submission(row), reason=reason)
        session.flush()
        return self._serialize_approval_submission(row)

    def get_approval_document_bindings(
        self,
        session: Session,
        *,
        approval_submission_id: str,
    ) -> dict[str, Any]:
        """Canonical scoped recovery GET, never a second POST or issuance proof.

        Read persisted scalar values under no_autoflush. This must not flush
        unrelated drafts or overwrite dirty/cached ORM instances while an
        operator resolves an unknown-outcome approval-document binding.
        """
        # One joined scalar query gives recovery a coherent committed
        # submission/version/link/document snapshot under READ COMMITTED.
        # Separate owner and link SELECTs could straddle a concurrent
        # commit, returning a mixed receipt to an unknown-outcome caller.
        # No ORM identity refresh and no autoflush of operator drafts.
        with session.no_autoflush:
            snapshot = session.execute(
                select(
                    InspectionApprovalSubmission.id,
                    InspectionApprovalSubmission.case_id,
                    InspectionApprovalSubmission.stage,
                    InspectionApprovalSubmission.round_no,
                    InspectionApprovalSubmission.row_version,
                    InspectionApprovalDocumentLink.id,
                    InspectionApprovalDocumentLink.document_id,
                    Document.id,
                    Document.case_id,
                    Document.family_code,
                    Document.capa_cycle_id,
                    Document.certificate_id,
                    Document.business_eligibility_certificate_id,
                    Document.change_request_id,
                )
                .outerjoin(
                    InspectionApprovalDocumentLink,
                    InspectionApprovalDocumentLink.approval_submission_id
                    == InspectionApprovalSubmission.id,
                )
                .outerjoin(
                    Document, Document.id == InspectionApprovalDocumentLink.document_id,
                )
                .where(InspectionApprovalSubmission.id == approval_submission_id)
                .order_by(
                    InspectionApprovalDocumentLink.created_at.asc(),
                    InspectionApprovalDocumentLink.id.asc(),
                )
            ).all()
        if not snapshot:
            raise HTTPException(status_code=404, detail="Approval submission not found.")
        submission_id, case_id, stage, round_no, row_version = snapshot[0][:5]
        if stage not in {"PCT", "CT"}:
            raise HTTPException(status_code=409, detail="Unrecognized approval stage.")
        expected_family = "INSPECTION_PT_PCT" if stage == "PCT" else "INSPECTION_PT_CT"
        links = [source[5:] for source in snapshot if source[5] is not None]
        result_links: list[dict[str, Any]] = []
        for (
            binding_id, document_id, persisted_document_id, document_case_id,
            family_code, capa_cycle_id, certificate_id,
            business_eligibility_certificate_id, change_request_id,
        ) in links:
            if (
                persisted_document_id is None
                or persisted_document_id != document_id
                or document_case_id != case_id
                or family_code != expected_family
                or any(parent is not None for parent in (
                    capa_cycle_id, certificate_id,
                    business_eligibility_certificate_id, change_request_id,
                ))
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Approval document link violates canonical Case/stage ownership.",
                )
            result_links.append({
                "approval_submission_id": submission_id,
                "document_id": persisted_document_id,
                "binding_id": binding_id,
                "stage": stage,
                "round_no": round_no,
            })
        return {
            "approval_submission_id": submission_id,
            "case_id": case_id,
            "stage": stage,
            "round_no": round_no,
            "row_version": row_version,
            "links": result_links,
        }

    def bind_approval_document(
        self,
        session: Session,
        *,
        approval_submission_id: str,
        document_id: str,
        expected_version: int,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Bind one Case document to one canonical approval round, append-only.

        Binding never marks a document as signed, issued, current or approved.
        The owning Case lock fences concurrent CT/PCT and document-binding
        mutations; the submission token fences stale UI selections.
        """
        # Enforce HTTP-equivalent RBAC at the canonical mutation owner
        # before checking resource identity, locks, version or audit.
        if not APPROVAL_DOCUMENT_BIND_PERMISSIONS.issubset(user.permissions):
            raise HTTPException(status_code=403, detail="Missing required permissions: inspection.edit, document.read.")
        # Admission is read-only until all canonical owners and the version
        # have passed. Do not flush unrelated drafts or refresh a dirty PCT/CT.
        with session.no_autoflush:
            identity = session.get(InspectionApprovalSubmission, approval_submission_id)
            if identity is None:
                raise HTTPException(status_code=404, detail="Approval submission not found.")
            if session.is_modified(identity, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Approval submission has uncommitted changes; resolve draft before binding.",
                )
            # Case FOR UPDATE uses populate_existing: a cached dirty Case
            # must not be refreshed or silently included in a binding flush.
            cached_case = session.get(Case, identity.case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before approval document binding.",
                )
            case = self._lock_case(session, identity.case_id)
            self._assert_case_not_terminal(case, operation="approval document binding")
            submission = session.scalars(
                select(InspectionApprovalSubmission)
                .where(InspectionApprovalSubmission.id == approval_submission_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if submission is None:
                raise HTTPException(status_code=404, detail="Approval submission not found.")
            if submission.case_id != case.id:
                raise HTTPException(status_code=409, detail="Approval submission Case owner changed; reload.")
            self._assert_expected_version(submission, expected_version, label="approval_submission")
        # Lock the exact source Document after the owning Case. A concurrent
        # document-owner update must finish before we validate its Case/family;
        # otherwise an uncommitted reparent could be missed and a newly
        # persisted approval link would immediately become cross-Case.
        with session.no_autoflush:
            cached_document = session.get(Document, document_id)
            if cached_document is not None and session.is_modified(
                cached_document, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Document has uncommitted changes; resolve draft before binding.",
                )
            document = session.scalars(
                select(Document).where(Document.id == document_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).one_or_none()
            if document is None:
                raise HTTPException(status_code=404, detail="Document not found.")
        expected_family = "INSPECTION_PT_PCT" if submission.stage == "PCT" else "INSPECTION_PT_CT"
        if submission.stage not in {"PCT", "CT"}:
            raise HTTPException(status_code=409, detail="Unrecognized approval stage.")
        if document.case_id != case.id or any(
            parent is not None
            for parent in (
                document.capa_cycle_id,
                document.certificate_id,
                document.business_eligibility_certificate_id,
                document.change_request_id,
            )
        ):
            raise HTTPException(status_code=422, detail="Document must belong exclusively to the approval Case.")
        if document.family_code != expected_family:
            raise HTTPException(status_code=422, detail="Document family does not match approval stage.")
        # Idempotent lookup uses populate_existing. Protect a cached dirty
        # append-only link before that refresh; a pending link for this same
        # Document must not be accidentally inserted by the new bind flush.
        with session.no_autoflush:
            for cached in tuple(session.dirty):
                if not isinstance(cached, InspectionApprovalDocumentLink):
                    continue
                previous_document_ids = inspect(cached).attrs.document_id.history.deleted
                previous_round_ids = inspect(cached).attrs.approval_submission_id.history.deleted
                if (
                    (
                        cached.document_id == document.id
                        or document.id in previous_document_ids
                        or cached.approval_submission_id == submission.id
                        or submission.id in previous_round_ids
                    )
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval document link has uncommitted changes; resolve draft before binding.",
                    )
            for pending in tuple(session.new):
                if (
                    isinstance(pending, InspectionApprovalDocumentLink)
                    and (
                        pending.document_id == document.id
                        or pending.approval_submission_id == submission.id
                    )
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Approval document link has uncommitted changes; resolve draft before binding.",
                    )
        # Idempotent lookup is also part of admission, before any new link.
        with session.no_autoflush:
            bound = session.scalars(
                select(InspectionApprovalDocumentLink)
                .where(InspectionApprovalDocumentLink.document_id == document.id)
                .execution_options(populate_existing=True)
            ).one_or_none()
        if bound is not None:
            if bound.approval_submission_id != submission.id:
                raise HTTPException(status_code=409, detail="Document already bound to another approval submission.")
            return {
                "approval_submission_id": submission.id,
                "document_id": document.id,
                "binding_id": bound.id,
                "created": False,
                "row_version": submission.row_version,
            }
        # Creating a new binding and audit flushes the entire Session, not
        # only the selected PCT/CT. Fence independent foreign Case/Site drafts
        # after idempotency admission, before any owner version/write.
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="approval document binding")
        binding = InspectionApprovalDocumentLink(
            approval_submission_id=submission.id, document_id=document.id,
        )
        session.add(binding)
        # Updating the versioned owner fences concurrent stale bindings.
        submission.row_version += 1
        session.flush()
        actor = self._get_or_create_app_user(session, user)
        self._write_audit_event(
            session,
            actor=actor,
            entity_type="inspection_approval_document_link",
            entity_id=binding.id,
            action="inspection_approval_document_link.create",
            payload=self._build_stage_payload(
                case_id=case.id,
                approval_submission_id=submission.id,
                document_id=document.id,
                stage=submission.stage,
                round_no=submission.round_no,
                reason=reason,
            ),
            before={},
            after={
                "approval_submission_id": submission.id,
                "document_id": document.id,
                "binding_id": binding.id,
            },
            reason=reason,
        )
        session.flush()
        return {
            "approval_submission_id": submission.id,
            "document_id": document.id,
            "binding_id": binding.id,
            "created": True,
            "row_version": submission.row_version,
        }

    def get_inspection_team_copy_preview(
        self,
        session: Session,
        *,
        case_id: str,
        source_case_id: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Read-only operator review before cross-Case team reuse.

        This is an advisory projection, not a reservation or write capability.
        Every actual copy must still revalidate both owners and versions.
        Read persisted columns without refreshing/overwriting tracked drafts.
        """
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})

        def case_identity(owner_id: str) -> dict[str, Any] | None:
            row = session.execute(
                select(
                    Case.id, Case.site_id, Case.gxp_type, Case.state,
                    Site.site_name, Company.legal_name,
                )
                .join(Site, Case.site_id == Site.id)
                .join(Company, Site.company_id == Company.id)
                .where(Case.id == owner_id)
            ).one_or_none()
            if row is None:
                return None
            return {
                "case_id": row[0], "site_id": row[1],
                "gxp_type": row[2], "case_state": row[3].value,
                "site_name": row[4], "company_legal_name": row[5],
            }

        with session.no_autoflush:
            target = case_identity(case_id)
            if target is None:
                raise HTTPException(status_code=404, detail="Target Case not found.")
            source = case_identity(source_case_id)
            source_team = None if source is None else session.execute(
                select(InspectionTeam.id, InspectionTeam.row_version)
                .where(InspectionTeam.case_id == source_case_id)
            ).one_or_none()
            target_team = session.execute(
                select(InspectionTeam.id, InspectionTeam.row_version)
                .where(InspectionTeam.case_id == case_id)
            ).one_or_none()
            members: list[dict[str, Any]] = []
            source_identity_state = None
            if source_team is not None:
                rows = session.execute(
                    select(
                        InspectionTeamMember.id,
                        InspectionTeamMember.inspector_profile_id,
                        InspectionTeamMember.person_id,
                        InspectionTeamMember.participant_catalog_id,
                        InspectionTeamMember.identity_kind,
                        InspectionTeamMember.display_name,
                        InspectionTeamMember.role_code,
                        InspectionTeamMember.role_label,
                        InspectionTeamMember.sort_order,
                    )
                    .where(InspectionTeamMember.team_id == source_team[0])
                    .order_by(InspectionTeamMember.sort_order, InspectionTeamMember.id)
                ).all()
                # No ORM IdentityMap member refresh: form previews must never
                # overwrite an unrelated operator's cached member edits.
                from types import SimpleNamespace
                projected = [
                    SimpleNamespace(
                        id=row[0], inspector_profile_id=row[1], person_id=row[2],
                        participant_catalog_id=row[3], identity_kind=row[4],
                        display_name=row[5], role_code=row[6],
                        role_label=row[7], sort_order=row[8],
                    ) for row in rows
                ]
                source_identity_state = inspection_team_existing_identity_state(
                    session, members=projected,
                )
                source_structure_valid = False
                if source_identity_state["round_trip_safe"]:
                    try:
                        self._validate_team_members([
                            {
                                "inspector_profile_id": member.inspector_profile_id,
                                "person_id": member.person_id,
                                "participant_catalog_id": member.participant_catalog_id,
                                "identity_kind": member.identity_kind,
                                "role_code": member.role_code,
                                "sort_order": member.sort_order,
                            }
                            for member in projected
                        ])
                        source_structure_valid = True
                    except HTTPException:
                        # An imported role/order defect is not a reusable roster.
                        # Give the operator a stable reason, not an illusory
                        # enabled action that only fails on POST.
                        source_structure_valid = False
                members = [
                    {
                        "member_id": member.id,
                        "inspector_profile_id": member.inspector_profile_id,
                        "person_id": member.person_id,
                        "participant_catalog_id": member.participant_catalog_id,
                        "identity_kind": member.identity_kind,
                        "role_code": member.role_code,
                        "role_label": member.role_label,
                        "sort_order": member.sort_order,
                        "display_name": (
                            source_identity_state["member_states"][member.id]["display_name"]
                            or member.display_name
                        ),
                        "identity_status": source_identity_state["member_states"][member.id]["identity_status"],
                    }
                    for member in projected
                ]
            target_identity_state = None
            if target_team is not None:
                persisted_target_members = session.execute(
                    select(
                        InspectionTeamMember.id,
                        InspectionTeamMember.inspector_profile_id,
                        InspectionTeamMember.person_id,
                        InspectionTeamMember.participant_catalog_id,
                        InspectionTeamMember.identity_kind,
                        InspectionTeamMember.display_name,
                        InspectionTeamMember.role_code,
                        InspectionTeamMember.role_label,
                        InspectionTeamMember.sort_order,
                    ).where(InspectionTeamMember.team_id == target_team[0])
                ).all()
                from types import SimpleNamespace
                target_identity_state = inspection_team_existing_identity_state(
                    session, members=[
                        SimpleNamespace(
                            id=row[0], inspector_profile_id=row[1], person_id=row[2],
                            participant_catalog_id=row[3], identity_kind=row[4],
                            display_name=row[5], role_code=row[6],
                            role_label=row[7], sort_order=row[8],
                        ) for row in persisted_target_members
                    ],
                )

            reason = None
            if source_case_id == case_id:
                reason = "source_and_target_case_same"
            elif target["case_state"] in {
                CaseState.CLOSED.value, CaseState.CANCELLED.value,
            }:
                reason = "target_case_terminal"
            elif source is None:
                reason = "source_case_not_found"
            elif source_team is None:
                reason = "source_team_not_found"
            elif not source_identity_state["round_trip_safe"]:
                reason = source_identity_state["blocked_reason_code"] or "unresolved_member_identity"
            elif not source_structure_valid:
                reason = "source_team_structure_invalid"
            elif target_identity_state is not None and not target_identity_state["round_trip_safe"]:
                reason = target_identity_state["blocked_reason_code"] or "target_team_identity_unresolved"
            return {
                "target_case": target,
                "source_case": source,
                "source_team_id": None if source_team is None else source_team[0],
                "target_team_id": None if target_team is None else target_team[0],
                "expected_source_version": (
                    source_team[1] if source_team is not None and
                    source_identity_state["round_trip_safe"] and source_structure_valid
                    else None
                ),
                "expected_target_version": None if target_team is None else target_team[1],
                "copy_available": reason is None,
                "blocked_reason_code": reason,
                "members": members,
                "legal_issuance_verified": False,
                "qdkt_render_available": False,
            }

    def copy_inspection_team_from_case(
        self,
        session: Session,
        *,
        case_id: str,
        source_case_id: str,
        expected_source_version: int,
        expected_target_version: int | None,
        reason: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Reuse selected members without transferring any historical team identity.

        Case locking is deterministic to avoid cyclic A-to-B and B-to-A copy
        deadlocks. Both Cases and the source team are read as persisted owners.
        The existing upsert owns validation, replacement, versioning and audit.
        """
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        if case_id == source_case_id:
            raise HTTPException(status_code=422, detail="Source and target Cases must differ.")
        normalized_reason = self._facility_master_required_text(
            reason, field="reason", limit=10000,
        )
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="inspection team reuse")
            ids = sorted({case_id, source_case_id})
            locked = session.scalars(
                select(Case).where(Case.id.in_(ids)).order_by(Case.id.asc())
                .with_for_update(of=Case).execution_options(populate_existing=True)
            ).all()
            if len(locked) != 2 or {item.id for item in locked} != set(ids):
                raise HTTPException(status_code=404, detail="Source or target Case not found.")
            target = next(item for item in locked if item.id == case_id)
            self._assert_case_not_terminal(target, operation="inspection team reuse")
            source_team = session.scalar(
                select(InspectionTeam).where(InspectionTeam.case_id == source_case_id)
                .execution_options(populate_existing=True)
            )
            if source_team is None:
                raise HTTPException(status_code=409, detail="Source Case has no reusable inspection team.")
            self._assert_expected_version(
                source_team, expected_source_version, label="source_inspection_team",
            )
            existing = session.scalar(
                select(InspectionTeam).where(InspectionTeam.case_id == case_id)
                .execution_options(populate_existing=True)
            )
            if existing is None:
                if expected_target_version is not None:
                    raise HTTPException(status_code=409, detail="Target team has not been initialized.")
            else:
                if expected_target_version is None:
                    raise HTTPException(status_code=409, detail="Target inspection team expected_version required.")
                self._assert_expected_version(
                    existing, expected_target_version, label="target_inspection_team",
                )
            source_members = session.scalars(
                select(InspectionTeamMember).where(InspectionTeamMember.team_id == source_team.id)
                .order_by(InspectionTeamMember.sort_order.asc(), InspectionTeamMember.id.asc())
                .execution_options(populate_existing=True)
            ).all()
            if not source_members:
                raise HTTPException(status_code=409, detail="Source inspection team has no reusable members.")
            source_state = inspection_team_existing_identity_state(
                session, members=source_members,
            )
            if not source_state["round_trip_safe"]:
                raise HTTPException(
                    status_code=409,
                    detail="Source inspection team identity is not safe for canonical reuse.",
                )
            member_inputs = [
                {
                    "inspector_profile_id": member.inspector_profile_id,
                    "person_id": member.person_id,
                    "identity_kind": member.identity_kind,
                    "participant_catalog_id": member.participant_catalog_id,
                    "role_code": member.role_code,
                    "role_label": member.role_label,
                    "sort_order": member.sort_order,
                }
                for member in source_members
            ]
            source = {
                "source_case_id": source_case_id,
                "source_team_id": source_team.id,
                "source_team_version": source_team.row_version,
            }
        result = self.upsert_inspection_team(
            session, case_id=case_id, members=member_inputs,
            reason=normalized_reason, user=user,
            expected_version=expected_target_version, copy_source=source,
        )
        return {**result, **source}

    def audit_qdkt_issued_pdf_binary(
        self, session: Session, *, case_id: str, decision_id: str,
        storage, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Authenticated read-only actual-byte audit, no persisted new proof."""
        from dataclasses import asdict
        from backend.app.document.inspection_qd_kt_issued_pdf_binary_audit import (
            QdKtIssuedPdfBinaryAuditBlocked, audit_case_issued_pdf_binary_readonly,
        )
        require_permissions(user, {"inspection.edit", "document.read"})
        bound = self.get_qdkt_issued_pdf_binding(
            session, case_id=case_id, decision_id=decision_id, user=user,
        )
        with session.no_autoflush:
            try:
                evidence = audit_case_issued_pdf_binary_readonly(
                    session, storage, case_id=case_id, decision_id=decision_id,
                )
            except QdKtIssuedPdfBinaryAuditBlocked as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if (
                evidence.binding_id != bound["binding_id"]
                or evidence.document_version_id != bound["document_version_id"]
                or evidence.verified_sha256 != bound["recorded_checksum_sha256"]
            ):
                raise HTTPException(
                    status_code=409, detail="QDKT_ISSUED_BINARY_SOURCE_CHANGED",
                )
            # Recheck the existing Process B attestation owner once again:
            # a valid binary hash cannot revive an invalid decision record.
            final_bound = self.get_qdkt_issued_pdf_binding(
                session, case_id=case_id, decision_id=decision_id, user=user,
            )
            if final_bound != bound:
                raise HTTPException(
                    status_code=409, detail="QDKT_ISSUED_BINARY_SOURCE_CHANGED",
                )
            return asdict(evidence)

    def get_qdkt_issued_pdf_binding(
        self, session: Session, *, case_id: str, decision_id: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Exact Case/decision readback; no automatic version substitution."""
        from backend.app.db.models.phase1 import QdKtIssuedDocumentBinding
        from backend.app.document.inspection_qd_kt_issued_document_binding import (
            QdKtIssuedDocumentBlocked, require_exact_qdkt_issued_pdf_version,
        )
        from backend.app.document.inspection_qd_kt_issued_pdf_binding_audit_integrity import (
            QdKtIssuedPdfBindingAuditBlocked,
            require_qdkt_issued_pdf_binding_audit_integrity,
        )
        require_permissions(user, {"inspection.edit", "document.read"})
        # Verify decision/roster/attestation first. A source-only legacy row is
        # not enough evidence to bind an external issued-decision document.
        decision = self.get_qdkt_issued_decision(
            session, case_id=case_id, decision_id=decision_id, user=user,
        )
        if not decision["operator_attestation_recorded"]:
            raise HTTPException(status_code=409, detail="QDKT_ATTESTATION_REQUIRED")
        with session.no_autoflush:
            rows = session.execute(select(
                QdKtIssuedDocumentBinding.id,
                QdKtIssuedDocumentBinding.document_version_id,
                QdKtIssuedDocumentBinding.recorded_checksum_sha256,
                QdKtIssuedDocumentBinding.linked_by_user_id,
                QdKtIssuedDocumentBinding.reason,
                AuditEvent.id, AuditEvent.actor_type, AuditEvent.actor_user_id,
                AuditEvent.reason, AuditEvent.payload_redacted,
            ).outerjoin(AuditEvent, and_(
                AuditEvent.entity_type == "qdkt_issued_document_binding",
                AuditEvent.entity_id == cast(QdKtIssuedDocumentBinding.id, String(64)),
                AuditEvent.action == "qdkt_issued_pdf_version.bind",
            )).where(
                QdKtIssuedDocumentBinding.inspection_decision_id == decision_id,
            )).all()
            if not rows:
                raise HTTPException(status_code=404, detail="QDKT_ISSUED_PDF_BINDING_NOT_FOUND")
            binding_ids = {row[0] for row in rows}
            if len(binding_ids) != 1:
                raise HTTPException(status_code=409, detail="QDKT_ISSUED_PDF_BINDING_AMBIGUOUS")
            if len(rows) != 1:
                raise HTTPException(status_code=409, detail="QDKT_ISSUED_PDF_AUDIT_AMBIGUOUS")
            (
                binding_id, version_id, stored_checksum, linked_by_user_id,
                binding_reason, audit_id, actor_type, actor_id,
                audit_reason, audit_payload,
            ) = rows[0]
            if audit_id is None:
                raise HTTPException(status_code=409, detail="QDKT_ISSUED_PDF_AUDIT_MISSING")
            try:
                require_qdkt_issued_pdf_binding_audit_integrity(
                    binding_id=binding_id, case_id=case_id,
                    decision_id=decision_id, document_version_id=version_id,
                    recorded_checksum_sha256=stored_checksum,
                    binding_actor_id=linked_by_user_id,
                    binding_reason=binding_reason,
                    evidence=(audit_id, actor_type, actor_id,
                              audit_reason, audit_payload),
                )
            except QdKtIssuedPdfBindingAuditBlocked as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            try:
                source = require_exact_qdkt_issued_pdf_version(
                    session, case_id=case_id, document_version_id=version_id,
                )
            except QdKtIssuedDocumentBlocked as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if source["recorded_checksum_sha256"] != stored_checksum:
                raise HTTPException(status_code=409, detail="QDKT_ISSUED_PDF_SOURCE_DRIFT")
            return {
                "binding_id": binding_id, "case_id": case_id,
                "decision_id": decision_id, **source,
                "source_kind": "OPERATOR_LINKED_PDF_VERSION",
                "binary_checksum_verified": False,
                "independent_signature_verified": False,
                "legal_issuance_verified": False,
                "ready_to_render": False,
            }

    def bind_qdkt_issued_pdf_version(
        self, session: Session, *, case_id: str, decision_id: str,
        binding_id: str, document_version_id: str, reason: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Append one metadata link; no upload, PDF inspection or legal approval."""
        from uuid import UUID
        from backend.app.db.models.phase1 import QdKtIssuedDocumentBinding
        from backend.app.document.inspection_qd_kt_issued_document_binding import (
            QdKtIssuedDocumentBlocked, require_exact_qdkt_issued_pdf_version,
        )
        require_permissions(user, {"inspection.edit", "document.read", "document.write"})
        try:
            parsed = UUID(binding_id)
            if parsed.version != 4 or str(parsed) != binding_id:
                raise ValueError()
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=422, detail="Invalid QDKT issued PDF binding ID.") from exc
        if type(reason) is not str or not reason.strip() or reason != reason.strip() or len(reason) > 1000:
            raise HTTPException(status_code=422, detail="QDKT issued PDF reason required.")
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="QDKT issued PDF binding")
            case = self._lock_case(session, case_id)
            self._assert_case_not_terminal(case, operation="QDKT issued PDF binding")
            decision = self.get_qdkt_issued_decision(
                session, case_id=case_id, decision_id=decision_id, user=user,
            )
            if not decision["operator_attestation_recorded"]:
                raise HTTPException(status_code=409, detail="QDKT_ATTESTATION_REQUIRED")
            already = session.execute(select(
                QdKtIssuedDocumentBinding.id,
                QdKtIssuedDocumentBinding.document_version_id,
            ).where(
                (QdKtIssuedDocumentBinding.inspection_decision_id == decision_id)
                | (QdKtIssuedDocumentBinding.id == binding_id)
                | (QdKtIssuedDocumentBinding.document_version_id == document_version_id)
            )).all()
            if already:
                raise HTTPException(
                    status_code=409,
                    detail="QDKT_ISSUED_PDF_BINDING_EXISTS_READ_BACK",
                )
            try:
                source = require_exact_qdkt_issued_pdf_version(
                    session, case_id=case_id, document_version_id=document_version_id,
                )
            except QdKtIssuedDocumentBlocked as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        # Atomic link plus audit. Any caught downstream exception must not
        # leave a partial binding if the caller commits its outer Session.
        with session.begin_nested():
            actor = self._get_or_create_app_user(session, user)
            binding = QdKtIssuedDocumentBinding(
                id=binding_id, inspection_decision_id=decision_id,
                document_version_id=document_version_id,
                recorded_checksum_sha256=source["recorded_checksum_sha256"],
                linked_by_user_id=actor.id, reason=reason,
            )
            session.add(binding)
            session.flush()
            self._write_audit_event(
                session, actor=actor, entity_type="qdkt_issued_document_binding",
                entity_id=binding_id, action="qdkt_issued_pdf_version.bind",
                payload={
                    "case_id": case_id, "decision_id": decision_id,
                    "document_version_id": document_version_id,
                    "recorded_checksum_sha256": source["recorded_checksum_sha256"],
                    "binary_checksum_verified": False,
                    "independent_signature_verified": False,
                },
                reason=reason,
            )
        return {
            "binding_id": binding_id, "case_id": case_id,
            "decision_id": decision_id, **source,
            "source_kind": "OPERATOR_LINKED_PDF_VERSION",
            "binary_checksum_verified": False,
            "independent_signature_verified": False,
            "legal_issuance_verified": False,
            "ready_to_render": False,
        }

    def get_qdkt_issued_decision(
        self, session: Session, *, case_id: str, decision_id: str,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Canonical Case-scoped readback of persisted decision and frozen roster.

        A historical source row or operator attestation is not independently
        verified legal issuance. Querying scalars leaves Session drafts intact.
        """
        from backend.app.db.models.phase1 import QdKtIssuedRoster, QdKtIssuedRosterMember
        from backend.app.document.inspection_qd_kt_issued_roster_persistence import (
            require_qdkt_issued_roster_readback_integrity,
            QdKtIssuedRosterReadBlocked,
        )
        from backend.app.document.inspection_qd_kt_attestation_integrity import (
            QdKtAttestationBlocked, require_qdkt_attestation_integrity,
        )
        require_permissions(user, {"inspection.edit", "document.read"})
        with session.no_autoflush:
            rows = session.execute(select(
                Case.id, InspectionPlan.id, InspectionDecision.id,
                InspectionDecision.ordinal, InspectionDecision.reference,
                InspectionDecision.decision_on, InspectionDecision.legacy_raw,
                InspectionDecision.relation_type, InspectionDecision.related_decision_id,
                QdKtIssuedRoster.id, QdKtIssuedRoster.roster_source,
                QdKtIssuedRoster.roster_sha256,
                QdKtIssuedRosterMember.position,
                QdKtIssuedRosterMember.source_member_id,
                QdKtIssuedRosterMember.display_name,
                QdKtIssuedRosterMember.role_code,
                QdKtIssuedRosterMember.job_title,
                QdKtIssuedRoster.confirmed_by_user_id,
                AuditEvent.id, AuditEvent.actor_type, AuditEvent.actor_user_id,
                AuditEvent.reason, AuditEvent.payload_redacted, AuditEvent.new_values_json,
            ).join(InspectionPlan, InspectionPlan.case_id == Case.id)
             .join(InspectionDecision, InspectionDecision.inspection_plan_id == InspectionPlan.id)
             .outerjoin(QdKtIssuedRoster, QdKtIssuedRoster.inspection_decision_id == InspectionDecision.id)
             .outerjoin(QdKtIssuedRosterMember, QdKtIssuedRosterMember.issued_roster_id == QdKtIssuedRoster.id)
             .outerjoin(AuditEvent, and_(
                 AuditEvent.entity_type == "inspection_decision",
                 AuditEvent.entity_id == cast(InspectionDecision.id, String(64)),
                 AuditEvent.action == "qdkt_issued_decision.record",
             ))
             .where(Case.id == case_id, InspectionDecision.id == decision_id)
             .order_by(QdKtIssuedRosterMember.position)).all()
            if not rows:
                raise HTTPException(status_code=404, detail="Decision not found for Case.")
            first = rows[0]
            audit_ids = {row[18] for row in rows if row[18] is not None}
            if len(audit_ids) > 1:
                raise HTTPException(status_code=409, detail="QDKT_ATTESTATION_AMBIGUOUS")
            recorded = bool(audit_ids)
            if first[9] is None:
                # Historical source-only decisions may legitimately have no
                # roster, but a Process B audit may not silently lose its
                # decision-owned confirmed roster.
                if recorded:
                    raise HTTPException(
                        status_code=409,
                        detail="QDKT_ISSUED_ROSTER_MISSING",
                    )
            else:
                # A decision-owned confirmed roster is a Process B evidence
                # atom, not merely historical source text. Losing its matching
                # audit must fail closed rather than downgrade the record into
                # an apparently unverified-but-healthy historical row.
                if not recorded:
                    raise HTTPException(
                        status_code=409,
                        detail="QDKT_ATTESTATION_MISSING",
                    )
                try:
                    require_qdkt_issued_roster_readback_integrity(
                        roster_sha256=first[11],
                        members=tuple(row[12:17] for row in rows),
                    )
                except QdKtIssuedRosterReadBlocked as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
            if recorded:
                try:
                    require_qdkt_attestation_integrity(
                        evidence=tuple(first[18:24]), case_id=first[0],
                        plan_id=first[1], roster_id=first[9],
                        roster_actor_id=first[17], roster_source=first[10],
                        reference=first[4], decision_on=first[5],
                        relation_type=first[7], related_decision_id=first[8],
                    )
                except QdKtAttestationBlocked as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
            return {
                "case_id": first[0], "inspection_plan_id": first[1],
                "decision_id": first[2], "ordinal": first[3],
                "reference": first[4], "decision_on": first[5],
                # Process B persists INITIAL as SQL NULL. For a verified
                # operator-attested row, recover the original canonical
                # request meaning; never reclassify unverified legacy NULLs.
                "source_text": first[6],
                "relation_type": "INITIAL" if recorded and first[7] is None else first[7],
                "related_decision_id": first[8], "roster_id": first[9],
                "roster_source": first[10], "roster_sha256": first[11],
                "members": [{
                    "position": row[12], "source_member_id": row[13],
                    "display_name": row[14], "role_code": row[15],
                    "job_title": row[16],
                } for row in rows if row[12] is not None],
                "operator_attestation_recorded": recorded,
                "legal_issuance_verified": False, "ready_to_render": False,
            }

    def record_qdkt_issued_decision(
        self, session: Session, *, case_id: str, decision_id: str,
        expected_plan_version: int, reference: str, decision_on: date,
        source_text: str, relation_type: str, related_decision_id: str | None,
        external_approval_confirmed: bool, approval_basis: str,
        team_confirmed: bool, roster_source: str,
        draft_id: str | None, draft_team_id: str | None,
        draft_team_revision: int | None, acknowledged_changes: bool,
        members: list[dict[str, Any]], reason: str, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """Record operator-attested, previously approved QĐKT; never create a draft.

        Only the caller attests external approval. The system does not
        independently verify signatures or permit document rendering.
        """
        from uuid import UUID
        from backend.app.document.inspection_qd_kt_issued_roster_persistence import (
            stage_qdkt_issued_roster,
        )
        from backend.app.document.inspection_qd_kt_issued_team_choice import IssuedTeamChoice
        from backend.app.document.inspection_qd_kt_team_snapshot_review import TeamMemberAtDraft
        from backend.app.document.inspection_qd_kt_decision_source import (
            QdKtSourceDecision, QdKtDecisionSourceBlocked, require_ordered_qdkt_recording_predecessor,
        )

        require_permissions(user, {"inspection.edit", "document.write"})
        try:
            parsed = UUID(decision_id)
            if parsed.version != 4 or str(parsed) != decision_id:
                raise ValueError()
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=422, detail="Invalid QDKT decision ID.") from exc
        if (
            type(expected_plan_version) is not int or expected_plan_version < 1
            or type(decision_on) is not date
            or relation_type not in ("INITIAL", "REPLACES", "AMENDS")
            or external_approval_confirmed is not True
            or team_confirmed is not True
            or not all(type(value) is str and value.strip() == value and value.strip()
                       for value in (reference, source_text, approval_basis, reason))
            or len(reference) > 255 or len(source_text) > 4000
            or len(approval_basis) > 1000 or len(reason) > 1000
            or not isinstance(members, list) or not members
        ):
            raise HTTPException(status_code=422, detail="Incomplete externally approved QDKT source.")
        with session.no_autoflush:
            self._assert_mutation_session_clean(session, operation="QDKT issued decision recording")
            case = self._lock_case(session, case_id)
            self._assert_case_not_terminal(case, operation="QDKT issued decision recording")
            if case.gxp_type not in SUPPORTED_CASE_GXP_TYPES:
                raise HTTPException(status_code=409, detail="Unsupported Case GxP type.")
            plan = session.scalars(select(InspectionPlan).where(
                InspectionPlan.case_id == case.id,
            ).with_for_update().execution_options(populate_existing=True)).one_or_none()
            if plan is None:
                raise HTTPException(status_code=409, detail="Inspection plan must exist.")
            self._assert_expected_version(plan, expected_plan_version, label="inspection_plan")
            existing_plan_id = session.scalar(select(InspectionDecision.inspection_plan_id).where(
                InspectionDecision.id == decision_id
            ))
            if existing_plan_id is not None:
                if existing_plan_id != plan.id:
                    raise HTTPException(status_code=404, detail="Decision not found for Case.")
                raise HTTPException(status_code=409, detail="Decision identity exists; read back before retrying.")
            persisted = session.execute(select(
                InspectionDecision.id, InspectionDecision.ordinal,
                InspectionDecision.reference, InspectionDecision.decision_on,
                InspectionDecision.legacy_raw, InspectionDecision.relation_type,
                InspectionDecision.related_decision_id,
            ).where(InspectionDecision.inspection_plan_id == plan.id)
             .order_by(InspectionDecision.ordinal)).all()
            prior = None
            if persisted:
                try:
                    prior = require_ordered_qdkt_recording_predecessor(
                        QdKtSourceDecision(*row) for row in persisted
                    )
                except QdKtDecisionSourceBlocked as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
                if (
                    plan.decision_reference != prior.reference
                    or plan.decision_date != prior.decision_on
                    or plan.decision_legacy_raw != prior.legacy_raw
                ):
                    raise HTTPException(status_code=409, detail="Decision projection differs from persisted source.")
                if relation_type not in ("REPLACES", "AMENDS") or related_decision_id != prior.id:
                    raise HTTPException(status_code=409, detail="Replacement or amendment must identify latest recorded decision.")
                if decision_on < prior.decision_on:
                    raise HTTPException(status_code=409, detail="Successor decision date precedes its source.")
            else:
                if any(value is not None for value in (
                    plan.decision_reference, plan.decision_date, plan.decision_legacy_raw,
                )):
                    raise HTTPException(status_code=409, detail="Legacy decision projection has no verified source.")
                if relation_type != "INITIAL" or related_decision_id is not None:
                    raise HTTPException(status_code=409, detail="Initial decision must have no prior decision.")
            if any(row[2] == reference for row in persisted):
                raise HTTPException(status_code=409, detail="Duplicate QDKT reference for Case.")
            try:
                final_members = tuple(TeamMemberAtDraft(
                    inspector_id=item["source_member_id"],
                    display_name=item["display_name"],
                    role=item["role_code"],
                    job_title=item["job_title"],
                ) for item in members)
                choice = IssuedTeamChoice(
                    case_id=case.id, decision_reference=reference,
                    issued_on=decision_on,
                    member_ids=tuple(member.inspector_id for member in final_members),
                    confirmed_by_user=team_confirmed, roster_source=roster_source,
                    draft_id=draft_id, draft_team_id=draft_team_id,
                    draft_team_revision=draft_team_revision,
                    acknowledged_changes=acknowledged_changes,
                )
                # Validate before any mutation; the staging helper repeats
                # persisted snapshot/hash checks after source row creation.
                from backend.app.document.inspection_qd_kt_team_snapshot_review import (
                    validate_members,
                )
                validate_members(final_members)
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        # The draft-roster check can fail after the decision INSERT. Savepoint
        # rollback must remove *all* Process B atoms even if a direct caller
        # catches HTTPException and later commits its outer Session.
        # No independent Session or upstream transaction is committed here.
        with session.begin_nested():
            actor = self._get_or_create_app_user(session, user)
            decision = InspectionDecision(
                id=decision_id, inspection_plan_id=plan.id,
                ordinal=len(persisted) + 1, reference=reference,
                decision_on=decision_on, legacy_raw=source_text,
                relation_type=None if relation_type == "INITIAL" else relation_type,
                related_decision_id=related_decision_id,
            )
            session.add(decision)
            session.flush()
            try:
                roster = stage_qdkt_issued_roster(
                    session, decision_id=decision.id, choice=choice,
                    final_members=final_members, actor_user_id=actor.id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            plan.decision_reference = decision.reference
            plan.decision_date = decision.decision_on
            plan.decision_legacy_raw = decision.legacy_raw
            session.flush()
            inspection_event = self._write_inspection_event(
                session, case_id=case.id,
                event_type=InspectionEventType.DECISION_ISSUED,
                payload={
                    "decision_id": decision.id,
                    "inspection_plan_id": plan.id,
                    "source_kind": "OPERATOR_ATTESTED_EXTERNAL_APPROVAL",
                    "independently_verified": False,
                },
            )
            audit = self._write_audit_event(
                session, actor=actor, entity_type="inspection_decision",
                entity_id=decision.id, action="qdkt_issued_decision.record",
                payload={
                    "case_id": case.id, "inspection_plan_id": plan.id,
                    "roster_id": roster.id, "approval_basis": approval_basis,
                    "external_approval_confirmed": True,
                    "signed_document_independently_verified": False,
                },
                after={
                    "reference": reference, "decision_on": decision_on.isoformat(),
                    "relation_type": relation_type, "related_decision_id": related_decision_id,
                    "roster_source": roster.roster_source,
                },
                reason=reason,
            )
            return {
                "decision_id": decision.id, "case_id": case.id,
                "inspection_plan_id": plan.id, "ordinal": decision.ordinal,
                "reference": decision.reference, "decision_on": decision.decision_on,
                "relation_type": relation_type, "related_decision_id": related_decision_id,
                "roster_id": roster.id, "roster_source": roster.roster_source,
                "plan_row_version": plan.row_version,
                "inspection_event_id": inspection_event.id, "audit_event_id": audit.id,
                "legal_issuance_verified": False, "ready_to_render": False,
            }

    @staticmethod
    def _qdkt_preparation_payload(row, members) -> dict[str, Any]:
        return {
            "preparation_id": row.id, "case_id": row.case_id,
            "purpose": row.purpose, "notes": row.notes,
            "row_version": row.row_version, "status": row.status,
            "members": members,
            "legal_issuance_verified": False, "ready_to_render": False,
        }

    def get_qdkt_preparation(self, session: Session, *, case_id: str,
                             preparation_id: str,
                             user: AuthenticatedUser) -> dict[str, Any]:
        """Exact UUID/Case-scoped canonical readback for unknown PUT outcome.

        A single scalar statement binds the preparation and its member rows
        to one PostgreSQL MVCC snapshot. No autoflush, identity-map refresh,
        fallback to a previous Case or implicit roster recapture.
        """
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        with session.no_autoflush:
            rows = session.execute(
                select(
                    Case.id, QdKtPreparation.id, QdKtPreparation.purpose,
                    QdKtPreparation.notes, QdKtPreparation.row_version,
                    QdKtPreparation.status,
                    QdKtPreparationMember.source_team_id,
                    QdKtPreparationMember.source_team_revision,
                    QdKtPreparationMember.source_member_id,
                    QdKtPreparationMember.sort_order,
                    QdKtPreparationMember.role_code,
                    QdKtPreparationMember.display_name,
                )
                .join(QdKtPreparation, QdKtPreparation.case_id == Case.id)
                .outerjoin(QdKtPreparationMember,
                           QdKtPreparationMember.preparation_id == QdKtPreparation.id)
                .where(Case.id == case_id, QdKtPreparation.id == preparation_id)
                .order_by(QdKtPreparationMember.sort_order)
            ).all()
            if not rows:
                raise HTTPException(status_code=404, detail="Preparation not found for Case.")
            first = rows[0]
            return {
                "case_id": first[0], "preparation_id": first[1],
                "purpose": first[2], "notes": first[3],
                "row_version": first[4], "status": first[5],
                "members": [
                    dict(zip(
                        ("source_team_id", "source_team_revision",
                         "source_member_id", "sort_order", "role_code",
                         "display_name"), row[6:12],
                    ))
                    for row in rows if row[8] is not None
                ],
                "legal_issuance_verified": False,
                "ready_to_render": False,
            }

    def list_qdkt_preparations(self, session: Session, *, case_id: str,
                               user: AuthenticatedUser) -> list[dict[str, Any]]:
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        with session.no_autoflush:
            rows = session.execute(
                select(Case.id, QdKtPreparation.id, QdKtPreparation.purpose,
                       QdKtPreparation.notes, QdKtPreparation.row_version,
                       QdKtPreparation.status, QdKtPreparationMember.source_team_id,
                       QdKtPreparationMember.source_team_revision,
                       QdKtPreparationMember.source_member_id,
                       QdKtPreparationMember.sort_order, QdKtPreparationMember.role_code,
                       QdKtPreparationMember.display_name)
                .outerjoin(QdKtPreparation, QdKtPreparation.case_id == Case.id)
                .outerjoin(QdKtPreparationMember, QdKtPreparationMember.preparation_id == QdKtPreparation.id)
                .where(Case.id == case_id)
                .order_by(QdKtPreparation.created_at, QdKtPreparation.id, QdKtPreparationMember.sort_order)
            ).all()
            if not rows:
                raise HTTPException(status_code=404, detail="Case not found.")
            result = {}
            for row in rows:
                if row[1] is None:
                    continue
                item = result.setdefault(row[1], {
                    "case_id": row[0], "preparation_id": row[1], "purpose": row[2],
                    "notes": row[3], "row_version": row[4], "status": row[5],
                    "members": [], "legal_issuance_verified": False, "ready_to_render": False,
                })
                if row[8] is not None:
                    item["members"].append(dict(zip(
                        ("source_team_id", "source_team_revision", "source_member_id",
                         "sort_order", "role_code", "display_name"), row[6:12])))
            return list(result.values())

    @staticmethod
    def _qdkt_preparation_members(session, preparation_id):
        fields = ("source_team_id", "source_team_revision", "source_member_id",
                  "sort_order", "role_code", "display_name")
        return [dict(zip(fields, row)) for row in session.execute(
            select(*(getattr(QdKtPreparationMember, field) for field in fields))
            .where(QdKtPreparationMember.preparation_id == preparation_id)
            .order_by(QdKtPreparationMember.sort_order)
        ).all()]

    def _lock_qdkt_preparation(self, session, *, case_id, preparation_id, expected_version):
        self._assert_mutation_session_clean(session, operation="QDKT preparation")
        case = self._lock_case(session, case_id)
        self._assert_case_not_terminal(case, operation="QDKT preparation")
        row = session.scalars(select(QdKtPreparation).where(
            QdKtPreparation.id == preparation_id, QdKtPreparation.case_id == case.id
        ).execution_options(populate_existing=True)).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Preparation not found.")
        self._assert_expected_version(row, expected_version, label="qdkt_preparation")
        if row.status != "PREPARING":
            raise HTTPException(status_code=409, detail="Preparation is cancelled.")
        return row

    def change_qdkt_preparation(self, session: Session, *, case_id: str,
                                preparation_id: str, expected_version: int,
                                reason: str, user: AuthenticatedUser,
                                expected_team_id: str | None = None,
                                expected_team_revision: int | None = None,
                                cancel: bool = False) -> dict[str, Any]:
        from backend.app.document.inspection_qd_kt_current_case_team import read_qdkt_current_case_team
        from backend.app.document.inspection_qd_kt_team_source import QdKtTeamSourceBlocked
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        if (type(expected_version) is not int or expected_version < 1
                or type(reason) is not str or not reason.strip() or len(reason) > 1000
                or type(cancel) is not bool
                or (cancel and (expected_team_id is not None or expected_team_revision is not None))
                or (not cancel and (not expected_team_id or type(expected_team_revision) is not int
                                    or expected_team_revision < 1))):
            raise HTTPException(status_code=422, detail="Invalid preparation operation.")
        with session.no_autoflush:
            row = self._lock_qdkt_preparation(session, case_id=case_id,
                preparation_id=preparation_id, expected_version=expected_version)
            previous = self._qdkt_preparation_members(session, row.id)
            before = self._qdkt_preparation_payload(row, previous)
            if not cancel:
                # Case lock serializes canonical team replacement with capture.
                try:
                    team = read_qdkt_current_case_team(session, case_id=case_id)
                except QdKtTeamSourceBlocked as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
                if team["team_id"] != expected_team_id or team["team_revision"] != expected_team_revision:
                    raise HTTPException(status_code=409, detail="Inspection team changed; review current roster.")
                members = [{
                    "source_team_id": team["team_id"], "source_team_revision": team["team_revision"],
                    "source_member_id": member["member_id"], "sort_order": member["sort_order"],
                    "role_code": member["role_code"], "display_name": member["display_name"],
                } for member in team["members"]]
                if members == previous:
                    return before
            else:
                members = previous
        actor = self._get_or_create_app_user(session, user)
        if cancel:
            row.status = "CANCELLED"
        else:
            session.execute(delete(QdKtPreparationMember).where(QdKtPreparationMember.preparation_id == row.id))
            session.add_all([QdKtPreparationMember(preparation_id=row.id, **member) for member in members])
            row.row_version += 1
        session.flush()
        after = self._qdkt_preparation_payload(row, members)
        self._write_audit_event(
            session, actor=actor, entity_type="qdkt_preparation", entity_id=row.id,
            action="qdkt_preparation.cancel" if cancel else "qdkt_preparation.capture_team",
            payload={"case_id": case_id, "preparation_id": row.id},
            before=before, after=after, reason=reason.strip(),
        )
        return after

    def save_qdkt_preparation(
        self, session: Session, *, case_id: str, preparation_id: str,
        purpose: str, notes: str, expected_version: int | None,
        reason: str, user: AuthenticatedUser,
    ) -> dict[str, Any]:
        from uuid import UUID
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        try:
            key = UUID(preparation_id)
            if key.version != 4 or str(key) != preparation_id:
                raise ValueError()
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=422, detail="Invalid preparation identity.") from exc
        if (
            purpose not in ("INITIAL", "AMENDMENT", "REPLACEMENT")
            or type(notes) is not str or len(notes) > 4000
            or type(reason) is not str or not reason.strip() or len(reason) > 1000
            or (expected_version is not None and
                (type(expected_version) is not int or expected_version < 1))
        ):
            raise HTTPException(status_code=422, detail="Invalid preparation input.")
        with session.no_autoflush:
            # Check before refreshing any cached owner or flushing unrelated work.
            self._assert_mutation_session_clean(session, operation="QDKT preparation")
            case = self._lock_case(session, case_id)
            self._assert_case_not_terminal(case, operation="QDKT preparation")
            if case.gxp_type not in SUPPORTED_CASE_GXP_TYPES:
                raise HTTPException(status_code=409, detail="Unsupported Case GxP type.")
            existing = session.scalars(
                select(QdKtPreparation).where(QdKtPreparation.id == preparation_id)
                .execution_options(populate_existing=True)
            ).one_or_none()
            if existing is not None and existing.case_id != case.id:
                raise HTTPException(status_code=404, detail="Preparation not found.")
            if existing is None and expected_version is not None:
                raise HTTPException(status_code=409, detail="Preparation version not found.")
            if existing is not None and expected_version is None:
                # No silent overwrite or duplicate create on uncertain outcome.
                raise HTTPException(status_code=409, detail="Preparation already exists; read back before editing.")
            if existing is not None:
                self._assert_expected_version(existing, expected_version, label="qdkt_preparation")
                if existing.status != "PREPARING":
                    raise HTTPException(status_code=409, detail="Preparation is cancelled.")
            members = [] if existing is None else self._qdkt_preparation_members(session, existing.id)
        before = None if existing is None else self._qdkt_preparation_payload(existing, members)
        if existing is not None and existing.purpose == purpose and existing.notes == notes:
            return before
        actor = self._get_or_create_app_user(session, user)
        if existing is None:
            existing = QdKtPreparation(id=preparation_id, case_id=case.id,
                                       created_by_user_id=actor.id, purpose=purpose, notes=notes)
            session.add(existing)
        else:
            existing.purpose = purpose
            existing.notes = notes
        session.flush()
        after = self._qdkt_preparation_payload(existing, members)
        self._write_audit_event(
            session, actor=actor, entity_type="qdkt_preparation",
            entity_id=existing.id, action="qdkt_preparation.save",
            payload={"case_id": case.id, "preparation_id": existing.id},
            before=before, after=after, reason=reason.strip(),
        )
        return after

    def upsert_inspection_team(
        self,
        session: Session,
        *,
        case_id: str,
        members: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
        expected_version: int | None = None,
        display_text: str | None = None,
        copy_source: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        require_permissions(user, {INSPECTION_EDIT_PERMISSION})
        # Reject legacy display-text edits before any owner reads.
        if display_text is not None:
            raise HTTPException(
                status_code=422,
                detail="Inspection team display_text is a legacy snapshot and cannot be edited with members.",
            )
        # Admission must not autoflush unrelated drafts, or silently replace
        # cached Case/Team/Member edits via populate_existing.
        with session.no_autoflush:
            cached_case = session.get(Case, case_id)
            if cached_case is not None and session.is_modified(
                cached_case, include_collections=False,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Case has uncommitted changes; resolve draft before inspection team update.",
                )
            # The Case owner lock prevents replacing members after closure.
            row = self._lock_case(session, case_id)
            self._assert_case_not_terminal(row, operation="inspection team update")
            for cached in tuple(session.dirty):
                if (
                    isinstance(cached, InspectionTeam)
                    and cached.case_id == row.id
                    and session.is_modified(cached, include_collections=False)
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Inspection team has uncommitted changes; resolve draft before replacement.",
                    )
            existing_team = session.scalar(
                select(InspectionTeam).where(InspectionTeam.case_id == row.id)
                .execution_options(populate_existing=True)
            )
            if existing_team is not None:
                for cached in tuple(session.dirty):
                    if (
                        isinstance(cached, InspectionTeamMember)
                        and cached.team_id == existing_team.id
                        and session.is_modified(cached, include_collections=False)
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail="Inspection team member has uncommitted changes; resolve draft before replacement.",
                        )
            existing_members = [] if existing_team is None else list(
                session.scalars(
                    select(InspectionTeamMember)
                    .where(InspectionTeamMember.team_id == existing_team.id)
                    .order_by(InspectionTeamMember.sort_order.asc(), InspectionTeamMember.id.asc())
                    # Refresh only clean cached member identities after Case lock.
                    .execution_options(populate_existing=True)
                )
            )
            if existing_team is not None:
                existing_identity_state = inspection_team_existing_identity_state(
                    session,
                    members=existing_members,
                )
                if not existing_identity_state["round_trip_safe"]:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Inspection team {existing_identity_state['blocked_reason_code']} "
                            "and cannot be replaced by normal runtime editing."
                        ),
                    )
            self._validate_team_members(members)
            self._validate_team_member_identities(session, members)
            # Team/member replace-all flushes the whole reused Session.
            # Independent Case CAPA or other operator drafts must be committed
            # separately, not as a side effect of updating this team.
            self._assert_mutation_session_clean(session, operation="inspection team replacement")
        actor = self._get_or_create_app_user(session, user)

        team = existing_team
        if team is None:
            if expected_version is not None:
                raise HTTPException(status_code=409, detail="Inspection team initialization requires a null expected_version.")
            team = InspectionTeam(case_id=row.id)
            session.add(team)
            session.flush()
        else:
            if expected_version is None:
                raise HTTPException(status_code=409, detail="Existing inspection team requires an expected_version.")
            self._assert_expected_version(team, expected_version, label="inspection_team")
        before = {
            "display_text": team.display_text,
            "members": [
                self._team_member_payload(member)
                for member in sorted(existing_members, key=lambda item: item.sort_order)
            ],
        }

        for member in existing_members:
            session.delete(member)
        session.flush()

        created_members: list[InspectionTeamMember] = []
        for item in members:
            member = InspectionTeamMember(
                team_id=team.id,
                inspector_profile_id=item.get("inspector_profile_id"),
                person_id=item.get("person_id"),
                role_code=str(item.get("role_code")),
                role_label=item.get("role_label"),
                sort_order=int(item.get("sort_order", 0)),
                identity_kind=item.get("identity_kind"),
                participant_catalog_id=item.get("participant_catalog_id"),
                # Display snapshots are owned by canonical identity/catalog,
                # never by a client-provided string.
                display_name=self._team_member_display_name(session, item),
            )
            session.add(member)
            created_members.append(member)
        # Replacing child rows does not dirty the versioned aggregate itself.
        # Advance its token so a later stale replace-all request fails closed.
        team.row_version += 1
        session.flush()
        after = {
            "display_text": team.display_text,
            "members": [
                self._team_member_payload(member)
                for member in sorted(created_members, key=lambda item: item.sort_order)
            ],
        }

        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="inspection_team",
            entity_id=team.id,
            action="inspection_team.copy_from_case" if copy_source is not None else "inspection_team.upsert",
            payload=self._build_stage_payload(
                **({} if copy_source is None else copy_source),
                case_id=row.id,
                display_text=team.display_text,
                member_count=len(created_members),
                members=[
                    {
                        "id": member.id,
                        "inspector_profile_id": member.inspector_profile_id,
                        "person_id": member.person_id,
                        "role_code": member.role_code,
                        "role_label": member.role_label,
                        "sort_order": member.sort_order,
                    }
                    for member in created_members
                ],
                reason=reason,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()

        return {
            "case_id": row.id,
            "team_id": team.id,
            "row_version": team.row_version,
            "display_text": team.display_text,
            "members": [
                {
                    "id": member.id,
                    "inspector_profile_id": member.inspector_profile_id,
                    "person_id": member.person_id,
                    "role_code": member.role_code,
                    "role_label": member.role_label,
                    "sort_order": member.sort_order,
                }
                for member in sorted(created_members, key=lambda item: item.sort_order)
            ],
            "audit_event_id": audit_event.id,
        }

    @staticmethod
    def _assert_certificate_date_order(*, issue_date: date | None, expiry_date: date | None) -> None:
        # Unknown dates remain permitted for drafts and legacy provenance.
        # Explicit new dates must represent a chronologically valid period.
        if issue_date is not None and expiry_date is not None and expiry_date < issue_date:
            raise HTTPException(status_code=422, detail="Certificate expiry_date cannot precede issue_date.")

    def _create_certificate_candidate(
        self,
        session: Session,
        *,
        site: Site,
        case: Case | None,
        certificate_type: str,
        issuance_basis: str,
        production_line_id: str | None,
        line_code: str | None,
        certificate_number: str | None,
        issue_date,
        expiry_date,
        scopes: list[dict[str, Any]],
        applicable_standard: str | None = None,
        issuing_authority: str | None = None,
    ) -> tuple[Certificate, CertificateVersion, list[CertificateScope]]:
        self._assert_certificate_date_order(issue_date=issue_date, expiry_date=expiry_date)
        certificate = Certificate(
            site_id=site.id,
            case_id=None if case is None else case.id,
            certificate_type=certificate_type,
            issuance_basis=issuance_basis,
            production_line_id=production_line_id,
            line_code=line_code,
            latest_flag=False,
            latest_legacy_certificate_id=None,
        )
        session.add(certificate)
        session.flush()

        version = CertificateVersion(
            certificate_id=certificate.id,
            version_no=1,
            issue_date=issue_date,
            expiry_date=expiry_date,
            certificate_number=certificate_number,
            applicable_standard=applicable_standard,
            issuing_authority=issuing_authority,
            is_latest_version=True,
        )
        session.add(version)
        session.flush()
        created_scopes = self._replace_certificate_scopes(
            session,
            certificate_version_id=version.id,
            scopes=scopes,
        )
        return certificate, version, created_scopes

    @staticmethod
    def _assert_mutation_session_clean(
        session: Session, *, operation: str,
    ) -> None:
        """Fence residual independent intents before an owner Session flush.

        SQLAlchemy's flush writes every pending row in the Session, even
        across unrelated Case/Site aggregates. The caller's no-autoflush
        admission must reject material drafts after domain-specific guards.
        A no-op ORM dirty marker alone is not an actual mutation.
        """
        if (
            session.new
            or session.deleted
            or any(
                session.is_modified(item, include_collections=True)
                for item in session.dirty
            )
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Session has uncommitted changes; resolve other drafts before {operation}.",
            )

    def _assert_certificate_mutation_has_no_pending_approvals(
        self, session: Session, *, case_id: str | None, operation: str,
    ) -> None:
        """A GCN mutation must not flush an independent unsubmitted PCT/CT intent.

        Called inside the caller's no_autoflush admission, after canonical
        Case owner resolution. Include the previous Case for a locally
        reparented approval draft rather than trusting only the new FK.
        """
        if case_id is None:
            return
        for pending in tuple(session.new):
            if (
                isinstance(pending, InspectionApprovalSubmission)
                and pending.case_id == case_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Approval submission has uncommitted changes; resolve draft before certificate {operation}.",
                )
        for cached in tuple(session.dirty):
            if not isinstance(cached, InspectionApprovalSubmission):
                continue
            original_cases = inspect(cached).attrs.case_id.history.deleted
            if (
                (cached.case_id == case_id or case_id in original_cases)
                and session.is_modified(cached, include_collections=False)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Approval submission has uncommitted changes; resolve draft before certificate {operation}.",
                )

    def _assert_certificate_mutation_has_no_pending_nonissuance(
        self, session: Session, *, case_id: str | None, operation: str,
    ) -> None:
        """Keep an independent legal refusal draft out of certificate writes."""
        if case_id is None:
            return
        for pending in tuple(session.new):
            if (
                isinstance(pending, CaseCertificateNonissuanceDecision)
                and pending.case_id == case_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Non-issuance decision has uncommitted changes; resolve draft before certificate {operation}.",
                )
        for pending in tuple(session.deleted):
            if (
                isinstance(pending, CaseCertificateNonissuanceDecision)
                and pending.case_id == case_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Non-issuance decision has uncommitted changes; resolve draft before certificate {operation}.",
                )
        for pending in tuple(session.dirty):
            if not isinstance(pending, CaseCertificateNonissuanceDecision):
                continue
            old_cases = inspect(pending).attrs.case_id.history.deleted
            if (
                (pending.case_id == case_id or case_id in old_cases)
                and session.is_modified(pending, include_collections=False)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Non-issuance decision has uncommitted changes; resolve draft before certificate {operation}.",
                )

    def _assert_certificate_promotion_has_no_pending_versions(
        self, session: Session, *, certificate_ids: set[str],
    ) -> None:
        """Fence uncommitted GCN version drafts in the promotion graph.

        The committed candidate and current peers are the only certificate
        aggregates whose flags may be changed by this promotion.
        """
        if not certificate_ids:
            return
        for pending in tuple(session.new) + tuple(session.deleted):
            if (
                isinstance(pending, CertificateVersion)
                and pending.certificate_id in certificate_ids
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate version has uncommitted changes; resolve draft before promotion.",
                )
        for cached in tuple(session.dirty):
            if not isinstance(cached, CertificateVersion):
                continue
            original_parents = inspect(cached).attrs.certificate_id.history.deleted
            if (
                session.is_modified(cached, include_collections=False)
                and (
                    cached.certificate_id in certificate_ids
                    or any(parent in certificate_ids for parent in original_parents)
                )
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate version has uncommitted changes; resolve draft before promotion.",
                )

    def _assert_certificate_mutation_has_no_pending_capa(
        self, session: Session, *, case_id: str | None, operation: str,
    ) -> None:
        """Do not flush a separately staged, edited or deleted CAPA round.

        Called inside bounded no_autoflush admission after canonical owner
        resolution. Match current and previous Case FK on dirty rows.
        """
        if case_id is None:
            return
        for pending in tuple(session.new):
            if isinstance(pending, CapaCycle) and pending.case_id == case_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"CAPA cycle has uncommitted changes; resolve draft before certificate {operation}.",
                )
        for deleted in tuple(session.deleted):
            if isinstance(deleted, CapaCycle) and deleted.case_id == case_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"CAPA cycle has uncommitted changes; resolve draft before certificate {operation}.",
                )
        for cached in tuple(session.dirty):
            if not isinstance(cached, CapaCycle):
                continue
            original_cases = inspect(cached).attrs.case_id.history.deleted
            if (
                (cached.case_id == case_id or case_id in original_cases)
                and session.is_modified(cached, include_collections=False)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"CAPA cycle has uncommitted changes; resolve draft before certificate {operation}.",
                )

    def issue_certificate(
        self,
        session: Session,
        *,
        site_id: str,
        case_id: str | None,
        certificate_type: str,
        issuance_basis: str,
        certificate_number: str | None,
        issue_date,
        expiry_date,
        scopes: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Enforce the same entitlement as the HTTP route at the mutation owner.
        # A direct service caller must not acquire a Site/Case lock, create an
        # actor, issue a certificate candidate, or write audit without it.
        if CERTIFICATE_ISSUE_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.issue.")
        self._assert_certificate_date_order(issue_date=issue_date, expiry_date=expiry_date)
        # An operator may reuse a Session with an unsaved Case draft.
        # _lock_case(populate_existing=True) would overwrite that cached draft;
        # even the preceding Site lookup must not autoflush unrelated drafts.
        # Reject before refreshing/locking the Case or writing any SQL.
        with session.no_autoflush:
            site = self._get_site(session, site_id)
            # Site is the issuance owner even for an administrative candidate.
            # Never flush an unsaved Site operator draft into an otherwise
            # unrelated certificate insert/audit.
            if session.is_modified(site, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Site has uncommitted changes; resolve draft before issuing certificate.",
                )
            if case_id is not None:
                cached_case = session.get(Case, case_id)
                if cached_case is not None and session.is_modified(cached_case, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Case has uncommitted changes; resolve draft before issuing certificate.",
                    )
            # All Case-backed certificate candidates depend on the current Case
            # state/CAPA gate, not only GMP inspection issuances. Lock that owner
            # before reading eligibility; a terminal transition cannot race with
            # a non-GMP certificate insert or audit.
            case = None if case_id is None else self._lock_case(session, case_id)
            self._assert_certificate_mutation_has_no_pending_approvals(
                session, case_id=None if case is None else case.id, operation="issuance",
            )
            # After admission, the GMP already-issued/Case eligibility
            # queries may autoflush all pending objects. A new, unsubmitted
            # CAPA for this Case cannot be silently persisted or ignored by
            # a separate certificate issuance mutation.
            if case is not None:
                self._assert_certificate_mutation_has_no_pending_capa(
                    session, case_id=case.id, operation="issuance",
                )
                self._assert_certificate_mutation_has_no_pending_nonissuance(
                    session, case_id=case.id, operation="issuance",
                )
            self._assert_mutation_session_clean(
                session, operation="issuance",
            )
        self._validate_certificate_case_link(
            site_id=site.id,
            case=case,
            certificate_type=certificate_type,
            issuance_basis=issuance_basis,
        )
        if case is not None:
            if certificate_type == "GMP" and issuance_basis == "inspection_case":
                if self._gmp_case_already_issued(session, case.id):
                    raise HTTPException(
                        status_code=409,
                        detail="GMP certificate already issued from this Case.",
                    )
            self._assert_case_certificate_eligibility(
                session,
                case=case,
                allow_states={CaseState.AWAITING_CERTIFICATE_DECISION, CaseState.CERTIFIED},
                blocked_detail="Case-backed certificate issuance is blocked until the latest CAPA cycle is accepted.",
            )
        actor = self._get_or_create_app_user(session, user)

        certificate, version, created_scopes = self._create_certificate_candidate(
            session,
            site=site,
            case=case,
            certificate_type=certificate_type,
            issuance_basis=issuance_basis,
            production_line_id=None if case is None else case.production_line_id,
            line_code=None if case is None else (case.scope_code or None),
            certificate_number=certificate_number,
            issue_date=issue_date,
            expiry_date=expiry_date,
            scopes=scopes,
        )
        after = {
            "site_id": certificate.site_id,
            "case_id": certificate.case_id,
            "certificate_type": certificate.certificate_type,
            **self._certificate_line_identity(session, certificate),
            "issuance_basis": certificate.issuance_basis,
            "latest_flag": certificate.latest_flag,
            "certificate_number": version.certificate_number,
            "issue_date": self._normalize_audit_value(version.issue_date),
            "expiry_date": self._normalize_audit_value(version.expiry_date),
            "scopes": self._serialize_certificate_scopes(created_scopes),
        }
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="certificate",
            entity_id=certificate.id,
            action="certificate.issue",
            payload=self._build_stage_payload(
                site_id=site.id,
                case_id=None if case is None else case.id,
                certificate_type=certificate_type,
                issuance_basis=issuance_basis,
                latest_flag=False,
                certificate_number=certificate_number,
                issue_date=None if issue_date is None else issue_date.isoformat(),
                expiry_date=None if expiry_date is None else expiry_date.isoformat(),
                scopes=self._serialize_certificate_scopes(created_scopes),
                reason=reason,
                inspection_event_id=None,
            ),
            before=None,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "certificate_id": certificate.id,
            "row_version": certificate.row_version,
            "site_id": certificate.site_id,
            "case_id": certificate.case_id,
            "certificate_type": certificate.certificate_type,
            **self._certificate_line_identity(session, certificate),
            "issuance_basis": certificate.issuance_basis,
            "latest_flag": certificate.latest_flag,
            "latest_version_id": version.id,
            "latest_version_no": version.version_no,
            "certificate_number": version.certificate_number,
            "issue_date": version.issue_date,
            "expiry_date": version.expiry_date,
            "scopes": self._serialize_certificate_scopes(created_scopes),
            "audit_event_id": audit_event.id,
            "inspection_event_id": None,
        }

    def upsert_certificate_latest_version(
        self,
        session: Session,
        *,
        certificate_id: str,
        expected_version: int | None = None,
        certificate_number: str | None,
        issue_date,
        expiry_date,
        scopes: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Match the HTTP route at the service mutation owner, before
        # resolving Site/Certificate identity, locking or writing audit.
        if CERTIFICATE_EDIT_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.edit.")
        self._assert_certificate_date_order(issue_date=issue_date, expiry_date=expiry_date)
        # A long-lived operator Session may cache unsaved Certificate/Version
        # edits. Refreshing either identity would discard that draft, while a
        # preliminary SELECT could autoflush it. Inspect both owners inside a
        # bounded no-autoflush admission before the first intentional write.
        with session.no_autoflush:
            certificate = self._get_certificate(session, certificate_id)
            if session.is_modified(certificate, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate has uncommitted changes; resolve draft before editing version.",
                )
            # Serialize edits on the aggregate root; the committed version
            # token remains authoritative even with stale cached identities.
            session.refresh(certificate, with_for_update=True)
            self._certificate_line_identity(session, certificate)
            self._assert_expected_version(certificate, expected_version, label="certificate")
            version = self._load_latest_certificate_version(session, certificate.id)
            if session.is_modified(version, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate version has uncommitted changes; resolve draft before editing.",
                )
            # Refresh child version before capturing committed audit before-state.
            session.refresh(version)
            self._assert_certificate_mutation_has_no_pending_approvals(
                session, case_id=certificate.case_id, operation="version editing",
            )
            self._assert_certificate_mutation_has_no_pending_capa(
                session, case_id=certificate.case_id, operation="version editing",
            )
            self._assert_certificate_mutation_has_no_pending_nonissuance(
                session, case_id=certificate.case_id, operation="version editing",
            )
            # Replacing scopes deletes persisted children. Guard their cached
            # dirty identities (and pending children of this Version) before
            # any actor/audit mutation or the replacement's first flush.
            scope_ids = session.scalars(
                select(CertificateScope.id).where(
                    CertificateScope.certificate_version_id == version.id
                )
            ).all()
            for scope_id in scope_ids:
                scope = session.get(CertificateScope, scope_id)
                if scope is not None and session.is_modified(scope, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate scope has uncommitted changes; resolve draft before editing version.",
                    )
            # Persisted scopes from a different Version can be reparented
            # locally into this Version. Their committed FK is outside the
            # persisted-ID query above, so inspect incoming dirty identities.
            if any(
                isinstance(item, CertificateScope)
                and item.certificate_version_id == version.id
                and session.is_modified(item, include_collections=False)
                for item in session.dirty
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate scope has uncommitted changes; resolve draft before editing version.",
                )
            if any(
                isinstance(item, CertificateScope)
                and item.certificate_version_id == version.id
                for item in session.new
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate scope has uncommitted changes; resolve draft before editing version.",
                )
            # A child explicitly marked for deletion is also an operator draft.
            # Do not let this unrelated mutation flush that DELETE.
            if any(
                isinstance(item, CertificateScope)
                and item.certificate_version_id == version.id
                for item in session.deleted
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate scope has uncommitted changes; resolve draft before editing version.",
                )
            self._assert_mutation_session_clean(
                session, operation="version editing",
            )
        actor = self._get_or_create_app_user(session, user)
        before = {
            "certificate_number": version.certificate_number,
            "issue_date": self._normalize_audit_value(version.issue_date),
            "expiry_date": self._normalize_audit_value(version.expiry_date),
            "scopes": self._serialize_certificate_scopes(
                list(session.scalars(select(CertificateScope).where(CertificateScope.certificate_version_id == version.id)))
            ),
        }
        version.certificate_number = certificate_number
        version.issue_date = issue_date
        version.expiry_date = expiry_date
        certificate.updated_at = datetime.now(timezone.utc)
        created_scopes = self._replace_certificate_scopes(
            session,
            certificate_version_id=version.id,
            scopes=scopes,
        )
        after = {
            "certificate_number": version.certificate_number,
            "issue_date": self._normalize_audit_value(version.issue_date),
            "expiry_date": self._normalize_audit_value(version.expiry_date),
            "scopes": self._serialize_certificate_scopes(created_scopes),
        }
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="certificate_version",
            entity_id=version.id,
            action="certificate.latest_version.upsert",
            payload=self._build_stage_payload(
                certificate_id=certificate.id,
                latest_version_no=version.version_no,
                certificate_number=certificate_number,
                issue_date=None if issue_date is None else issue_date.isoformat(),
                expiry_date=None if expiry_date is None else expiry_date.isoformat(),
                scopes=self._serialize_certificate_scopes(created_scopes),
                reason=reason,
                inspection_event_id=None,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "certificate_id": certificate.id,
            "row_version": certificate.row_version,
            "site_id": certificate.site_id,
            "case_id": certificate.case_id,
            "certificate_type": certificate.certificate_type,
            **self._certificate_line_identity(session, certificate),
            "issuance_basis": certificate.issuance_basis,
            "latest_flag": certificate.latest_flag,
            "latest_version_id": version.id,
            "latest_version_no": version.version_no,
            "certificate_number": version.certificate_number,
            "issue_date": version.issue_date,
            "expiry_date": version.expiry_date,
            "scopes": self._serialize_certificate_scopes(created_scopes),
            "audit_event_id": audit_event.id,
            "inspection_event_id": None,
        }

    def promote_certificate_current(
        self,
        session: Session,
        *,
        certificate_id: str,
        expected_version: int | None = None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Match the HTTP route at the service mutation owner, before
        # resolving Site/Certificate identity, locking or writing audit.
        if CERTIFICATE_APPROVE_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.approve.")
        # Reused operator Sessions may hold dirty Certificate, Site, Case or
        # Version identities; reject before refresh/populate_existing or writes.
        # Keep existing Site -> Case locking order and persisted-owner check.
        with session.no_autoflush:
            certificate = self._get_certificate(session, certificate_id)
            # The Site lock protects the single-current invariant. A cached
            # Certificate can predate a committed reassignment to another Site.
            # Refuse to lock/mutate against an outdated owner identity.
            owner_site_id = session.scalar(
                select(Certificate.site_id).where(Certificate.id == certificate_id)
            )
            if owner_site_id is None:
                raise HTTPException(status_code=404, detail="Certificate not found.")
            if certificate.site_id != owner_site_id:
                raise HTTPException(status_code=409, detail="Certificate Site owner changed; reload canonical certificate.")
            if session.is_modified(certificate, include_collections=False):
                raise HTTPException(status_code=409, detail="Certificate has uncommitted changes; resolve draft before promotion.")
            owning_site = self._lock_site(session, owner_site_id)
            if session.is_modified(owning_site, include_collections=False):
                raise HTTPException(status_code=409, detail="Site has uncommitted changes; resolve draft before certificate promotion.")
            session.refresh(certificate)
            if certificate.site_id != owner_site_id:
                raise HTTPException(status_code=409, detail="Certificate Site owner changed; reload canonical certificate.")
            # Case transitions lock their own aggregate. A Site lock alone does
            # not prevent a cancelled Case from being promoted via a cached identity.
            # Keep the order Site -> Case, as in reassessment creation.
            if certificate.case_id is not None:
                cached_case = session.get(Case, certificate.case_id)
                if cached_case is not None and session.is_modified(cached_case, include_collections=False):
                    raise HTTPException(status_code=409, detail="Case has uncommitted changes; resolve draft before certificate promotion.")
                try:
                    self._lock_case(session, certificate.case_id)
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
                    # Preserve the existing malformed-certificate link contract.
                    raise HTTPException(
                        status_code=409, detail="Certificate references an invalid linked Case."
                    ) from exc
            # Promotion is a separate legal intent: never flush pending
            # CAPA/PCT/CT/refusal drafts held by the same operator Session.
            # Reuse the Case-bound certificate mutation guards before queries
            # or the later actor/audit write can trigger any autoflush.
            self._assert_certificate_mutation_has_no_pending_approvals(
                session, case_id=certificate.case_id, operation="promotion",
            )
            self._assert_certificate_mutation_has_no_pending_capa(
                session, case_id=certificate.case_id, operation="promotion",
            )
            self._assert_certificate_mutation_has_no_pending_nonissuance(
                session, case_id=certificate.case_id, operation="promotion",
            )
            self._assert_expected_version(certificate, expected_version, label="certificate")
            candidate_version = self._load_latest_certificate_version(session, certificate.id)
            # A cached dirty Version must not be replaced by committed values.
            if session.is_modified(candidate_version, include_collections=False):
                raise HTTPException(status_code=409, detail="Certificate version has uncommitted changes; resolve draft before promotion.")
            # The Site owner lock refreshes the aggregate root, not an already-cached
            # Version identity. Re-read committed version fields before promotion.
            session.refresh(candidate_version)
            # The blocker and the demotion both load DB-current peers with
            # populate_existing=True, and inspect peer Version, Case and Line.
            # Reject cached operator drafts before any of those refreshes.
            current_peer_ids = session.scalars(
                select(Certificate.id).where(
                    self._certificate_context_clause(session, certificate),
                    Certificate.latest_flag.is_(True),
                )
            ).all()
            self._assert_certificate_promotion_has_no_pending_versions(
                session, certificate_ids={certificate.id, *current_peer_ids},
            )
            for peer_id in current_peer_ids:
                peer = session.get(Certificate, peer_id)
                if peer is None:
                    continue
                if session.is_modified(peer, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Current certificate has uncommitted changes; resolve draft before promotion.",
                    )
                peer_version = self._load_latest_certificate_version(session, peer_id)
                if session.is_modified(peer_version, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Current certificate version has uncommitted changes; resolve draft before promotion.",
                    )
                if peer.case_id is not None:
                    peer_case = session.get(Case, peer.case_id)
                    if peer_case is not None and session.is_modified(peer_case, include_collections=False):
                        raise HTTPException(
                            status_code=409,
                            detail="Current certificate Case has uncommitted changes; resolve draft before promotion.",
                        )
                if peer.production_line_id is not None:
                    peer_line = session.get(ProductionLine, peer.production_line_id)
                    if peer_line is not None and session.is_modified(peer_line, include_collections=False):
                        raise HTTPException(
                            status_code=409,
                            detail="Current certificate ProductionLine has uncommitted changes; resolve draft before promotion.",
                        )
            # Promotion does not edit any scopes, but its final flush would
            # persist unsubmitted edits even on nonlatest historical versions.
            # Guard the entire affected Certificate aggregate, not only the
            # latest version displayed on the promotion screen.
            affected_certificate_ids = {certificate.id, *current_peer_ids}
            affected_version_ids = set(session.scalars(
                select(CertificateVersion.id).where(
                    CertificateVersion.certificate_id.in_(affected_certificate_ids)
                )
            ).all())
            persisted_scope_ids = session.scalars(
                select(CertificateScope.id).where(
                    CertificateScope.certificate_version_id.in_(affected_version_ids)
                )
            ).all()
            for scope_id in persisted_scope_ids:
                scope = session.get(CertificateScope, scope_id)
                if scope is not None and session.is_modified(scope, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Certificate scope has uncommitted changes; resolve draft before promotion.",
                    )
            # A scope persisted under an otherwise unrelated Version may
            # have been locally reparented into the candidate/current-peer
            # graph. Such dirty identities are absent from the committed-ID
            # query and must not ride the final promotion flush.
            if any(
                isinstance(item, CertificateScope)
                and session.is_modified(item, include_collections=False)
                and (
                    item.certificate_version_id in affected_version_ids
                    or any(
                        parent in affected_version_ids
                        for parent in inspect(item).attrs.certificate_version_id.history.deleted
                    )
                )
                for item in session.dirty
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate scope has uncommitted changes; resolve draft before promotion.",
                )
            if any(
                isinstance(item, CertificateScope)
                and item.certificate_version_id in affected_version_ids
                for item in session.new
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate scope has uncommitted changes; resolve draft before promotion.",
                )
            # A child explicitly marked for deletion is also an operator draft.
            # Do not let this unrelated mutation flush that DELETE.
            if any(
                isinstance(item, CertificateScope)
                and item.certificate_version_id in affected_version_ids
                for item in session.deleted
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Certificate scope has uncommitted changes; resolve draft before promotion.",
                )
            self._assert_mutation_session_clean(
                session, operation="promotion",
            )
        blocker = self._get_certificate_promotion_blocker(
            session,
            certificate=certificate,
            version=candidate_version,
        )
        if blocker is not None:
            details = {
                "case_state_not_eligible": "Current-certificate promotion is blocked until the case reaches certificate decision.",
                "latest_capa_not_accepted": "Current-certificate promotion is blocked until the latest CAPA cycle is accepted.",
                "certificate_data_incomplete": "Certificate promotion requires certificate number, issue date, and expiry date.",
                "certificate_expiry_precedes_issue": "Certificate promotion requires expiry date on or after issue date.",
                "candidate_issue_date_precedes_current": "Certificate promotion requires a candidate issue date that is not older than the current active certificate.",
                "already_current": "Certificate is already current for this context.",
            }
            raise HTTPException(status_code=409, detail=details[blocker])
        actor = self._get_or_create_app_user(session, user)
        current_peers = list(session.scalars(
            select(Certificate).where(
                self._certificate_context_clause(session, certificate),
                Certificate.latest_flag.is_(True),
            ).order_by(Certificate.id)
            # SQL-filtered current peers can be stale ORM identities in a
            # long-lived Session; refresh before checking/demoting them.
            .execution_options(populate_existing=True)
        ))
        for current in current_peers:
            self._certificate_line_identity(session, current)
        previous_current_id = None if not current_peers else current_peers[0].id
        before = {
            "latest_flag": certificate.latest_flag,
            "previous_current_certificate_id": previous_current_id,
        }
        for current in current_peers:
            if current.id != certificate.id:
                current.latest_flag = False
        certificate.latest_flag = True
        after = {
            "latest_flag": certificate.latest_flag,
            "previous_current_certificate_id": previous_current_id,
        }

        inspection_event = self._write_inspection_event(
            session,
            case_id=certificate.case_id,
            event_type=InspectionEventType.CERTIFICATE_ISSUED if certificate.case_id is not None else None,
            payload=self._build_stage_payload(
                certificate_id=certificate.id,
                previous_current_certificate_id=previous_current_id,
                issue_date=candidate_version.issue_date.isoformat(),
                reason=reason,
            ),
        ) if certificate.case_id is not None else None
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="certificate",
            entity_id=certificate.id,
            action="certificate.promote_current",
            payload=self._build_stage_payload(
                previous_current_certificate_id=previous_current_id,
                candidate_certificate_id=certificate.id,
                candidate_issue_date=candidate_version.issue_date.isoformat(),
                reason=reason,
                inspection_event_id=None if inspection_event is None else inspection_event.id,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        created_scopes = list(
            session.scalars(select(CertificateScope).where(CertificateScope.certificate_version_id == candidate_version.id))
        )
        session.flush()
        return {
            "certificate_id": certificate.id,
            "row_version": certificate.row_version,
            "site_id": certificate.site_id,
            "case_id": certificate.case_id,
            "certificate_type": certificate.certificate_type,
            **self._certificate_line_identity(session, certificate),
            "issuance_basis": certificate.issuance_basis,
            "latest_flag": certificate.latest_flag,
            "latest_version_id": candidate_version.id,
            "latest_version_no": candidate_version.version_no,
            "certificate_number": candidate_version.certificate_number,
            "issue_date": candidate_version.issue_date,
            "expiry_date": candidate_version.expiry_date,
            "scopes": self._serialize_certificate_scopes(created_scopes),
            "audit_event_id": audit_event.id,
            "inspection_event_id": None if inspection_event is None else inspection_event.id,
        }

    def _create_business_eligibility_candidate(
        self,
        session: Session,
        *,
        site: Site,
        version_values: dict[str, Any],
        linked_certificates: list[dict[str, Any]],
    ) -> tuple[
        BusinessEligibilityCertificate,
        BusinessEligibilityVersion,
        list[BusinessEligibilityCertificateLink],
    ]:
        self._get_company(session, site.company_id)
        row = BusinessEligibilityCertificate(
            site_id=site.id,
            company_id=site.company_id,
            latest_flag=False,
            latest_legacy_dkkd_id=None,
            replaces_legacy_dkkd_id=None,
            replaced_by_legacy_dkkd_id=None,
        )
        session.add(row)
        session.flush()

        version = BusinessEligibilityVersion(
            business_eligibility_certificate_id=row.id,
            version_no=1,
            **version_values,
        )
        session.add(version)
        session.flush()
        created_links = self._replace_business_eligibility_links(
            session,
            business_eligibility_version_id=version.id,
            linked_certificates=linked_certificates,
            site_id=row.site_id,
        )
        return row, version, created_links

    def issue_business_eligibility(
        self,
        session: Session,
        *,
        site_id: str,
        certificate_number: str | None,
        issued_on,
        expires_on,
        professional_responsible_person_name: str | None,
        notes: str | None,
        linked_certificates: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Match the HTTP route at the service mutation owner, before
        # resolving Site/Certificate identity, locking or writing audit.
        if CERTIFICATE_ISSUE_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.issue.")
        # DDK identity includes the owning Company, not just the Site FK.
        # A long-lived operator Session can cache the old Site.company_id
        # after a different writer reparents the Site. Serialize issuance
        # against that reparenting and reject stale owner selection rather
        # than stamping the old Company on a new certificate/audit.
        #
        # Do not autoflush or refresh the caller's pending Site draft while
        # verifying persisted ownership. A mutation with an uncommitted owner
        # change must resolve that change before issuing a certificate.
        with session.no_autoflush:
            site = self._get_site(session, site_id)
            self._lock_site(session, site_id)
            committed_company_id = session.scalar(
                select(Site.company_id).where(Site.id == site_id)
            )
            if committed_company_id is None:
                raise HTTPException(status_code=404, detail="Site not found.")
            if site.company_id != committed_company_id:
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility Site/Company owner changed; reload canonical Site.",
                )
            # Preserve committed-owner SELECT/lock admission, then reject
            # any remaining unsaved Site draft before actor or INSERT flush.
            if session.is_modified(site, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility Site has uncommitted changes; resolve draft before issuance.",
                )
            # Site admission alone does not fence pending CAPA/Case mutations
            # elsewhere in a reused SQLAlchemy Session. The new DDK and audit
            # flush the whole Session; reject independent operator drafts.
            self._assert_mutation_session_clean(session, operation="business eligibility issuance")
        actor = self._get_or_create_app_user(session, user)

        row, version, created_links = self._create_business_eligibility_candidate(
            session,
            site=site,
            version_values={
                "certificate_number": certificate_number,
                "issued_on": issued_on,
                "expires_on": expires_on,
                "professional_responsible_person_name": professional_responsible_person_name,
                "notes": notes,
            },
            linked_certificates=linked_certificates,
        )
        after = {
            "site_id": row.site_id,
            "company_id": row.company_id,
            "latest_flag": row.latest_flag,
            "certificate_number": version.certificate_number,
            "issued_on": self._normalize_audit_value(version.issued_on),
            "expires_on": self._normalize_audit_value(version.expires_on),
            "professional_responsible_person_name": version.professional_responsible_person_name,
            "notes": version.notes,
            "linked_certificates": self._serialize_business_eligibility_links(created_links),
        }
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="business_eligibility_certificate",
            entity_id=row.id,
            action="business_eligibility.issue",
            payload=self._build_stage_payload(
                site_id=row.site_id,
                company_id=row.company_id,
                latest_flag=False,
                certificate_number=certificate_number,
                issued_on=None if issued_on is None else issued_on.isoformat(),
                expires_on=None if expires_on is None else expires_on.isoformat(),
                professional_responsible_person_name=professional_responsible_person_name,
                notes=notes,
                linked_certificates=self._serialize_business_eligibility_links(created_links),
                reason=reason,
            ),
            before=None,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "business_eligibility_certificate_id": row.id,
            "row_version": row.row_version,
            "site_id": row.site_id,
            "company_id": row.company_id,
            "latest_flag": row.latest_flag,
            "latest_version_id": version.id,
            "latest_version_no": version.version_no,
            "certificate_number": version.certificate_number,
            "issued_on": version.issued_on,
            "expires_on": version.expires_on,
            "professional_responsible_person_name": version.professional_responsible_person_name,
            "notes": version.notes,
            "linked_certificates": self._serialize_business_eligibility_links(created_links),
            "audit_event_id": audit_event.id,
            "inspection_event_id": None,
        }

    def upsert_business_eligibility_latest_version(
        self,
        session: Session,
        *,
        business_eligibility_certificate_id: str,
        expected_version: int | None = None,
        certificate_number: str | None,
        issued_on,
        expires_on,
        professional_responsible_person_name: str | None,
        notes: str | None,
        linked_certificates: list[dict[str, Any]],
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Match the HTTP route at the service mutation owner, before
        # resolving Site/Certificate identity, locking or writing audit.
        if CERTIFICATE_EDIT_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.edit.")
        # Cached unsaved DDK root/version edits cannot be refreshed away or
        # unintentionally persisted by a subsequent link-replacement flush.
        # Keep admission read-only while locking committed aggregate identity.
        with session.no_autoflush:
            row = self._get_business_eligibility(session, business_eligibility_certificate_id)
            if session.is_modified(row, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility certificate has uncommitted changes; resolve draft before editing.",
                )
            session.refresh(row, with_for_update=True)
            self._assert_expected_version(row, expected_version, label="business_eligibility_certificate")
            version = self._load_latest_business_eligibility_version(session, row.id)
            if session.is_modified(version, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility version has uncommitted changes; resolve draft before editing.",
                )
            session.refresh(version)
            # The audit/replacement query refreshes and deletes persisted
            # CertificateLink children. Never erase or flush their drafts.
            persisted_link_ids = session.scalars(
                select(BusinessEligibilityCertificateLink.id).where(
                    BusinessEligibilityCertificateLink.business_eligibility_version_id == version.id
                )
            ).all()
            for link_id in persisted_link_ids:
                link = session.get(BusinessEligibilityCertificateLink, link_id)
                if link is not None and session.is_modified(link, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Business eligibility link has uncommitted changes; resolve draft before editing.",
                    )
            if any(
                isinstance(item, BusinessEligibilityCertificateLink)
                and item.business_eligibility_version_id == version.id
                for item in session.new
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility link has uncommitted changes; resolve draft before editing.",
                )
            # A child explicitly marked for deletion is also an operator draft.
            # Do not let this unrelated mutation flush that DELETE.
            if any(
                isinstance(item, BusinessEligibilityCertificateLink)
                and item.business_eligibility_version_id == version.id
                for item in session.deleted
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility link has uncommitted changes; resolve draft before editing.",
                )
            # The submitted linked GxP graph is refreshed by the replacement
            # validator. Inspect cached canonical owners before any refresh.
            for payload in linked_certificates:
                linked_id = payload["certificate_id"]
                linked = session.get(Certificate, linked_id)
                if linked is None:
                    continue  # Preserve the validator's canonical 404.
                if session.is_modified(linked, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Linked GxP certificate has uncommitted changes; resolve draft before editing.",
                    )
                if linked.case_id is not None:
                    linked_case = session.get(Case, linked.case_id)
                    if linked_case is not None and session.is_modified(linked_case, include_collections=False):
                        raise HTTPException(
                            status_code=409,
                            detail="Linked GxP Case has uncommitted changes; resolve draft before editing.",
                        )
                if linked.production_line_id is not None:
                    linked_line = session.get(ProductionLine, linked.production_line_id)
                    if linked_line is not None and session.is_modified(linked_line, include_collections=False):
                        raise HTTPException(
                            status_code=409,
                            detail="Linked GxP ProductionLine has uncommitted changes; resolve draft before editing.",
                        )
            # Local graph checks do not admit pending drafts of an unrelated
            # Case. The link replacement and audit flush the entire Session.
            self._assert_mutation_session_clean(session, operation="business eligibility latest version edit")
        actor = self._get_or_create_app_user(session, user)
        before = {
            "certificate_number": version.certificate_number,
            "issued_on": self._normalize_audit_value(version.issued_on),
            "expires_on": self._normalize_audit_value(version.expires_on),
            "professional_responsible_person_name": version.professional_responsible_person_name,
            "notes": version.notes,
            "linked_certificates": self._serialize_business_eligibility_links(
                list(
                    session.scalars(
                        select(BusinessEligibilityCertificateLink).where(
                            BusinessEligibilityCertificateLink.business_eligibility_version_id == version.id
                        )
                        # Audit BEFORE must describe the committed link graph,
                        # not an earlier Session identity-map snapshot.
                        .execution_options(populate_existing=True)
                    )
                )
            ),
        }
        version.certificate_number = certificate_number
        version.issued_on = issued_on
        version.expires_on = expires_on
        version.professional_responsible_person_name = professional_responsible_person_name
        version.notes = notes
        # The optimistic-lock token belongs to the aggregate root. Mutating only
        # the child version/link rows would otherwise leave stale writers valid.
        row.updated_at = datetime.now(timezone.utc)
        created_links = self._replace_business_eligibility_links(
            session,
            business_eligibility_version_id=version.id,
            linked_certificates=linked_certificates,
            site_id=row.site_id,
        )
        after = {
            "certificate_number": version.certificate_number,
            "issued_on": self._normalize_audit_value(version.issued_on),
            "expires_on": self._normalize_audit_value(version.expires_on),
            "professional_responsible_person_name": version.professional_responsible_person_name,
            "notes": version.notes,
            "linked_certificates": self._serialize_business_eligibility_links(created_links),
        }
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="business_eligibility_version",
            entity_id=version.id,
            action="business_eligibility.latest_version.upsert",
            payload=self._build_stage_payload(
                business_eligibility_certificate_id=row.id,
                latest_version_no=version.version_no,
                certificate_number=certificate_number,
                issued_on=None if issued_on is None else issued_on.isoformat(),
                expires_on=None if expires_on is None else expires_on.isoformat(),
                professional_responsible_person_name=professional_responsible_person_name,
                notes=notes,
                linked_certificates=self._serialize_business_eligibility_links(created_links),
                reason=reason,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        session.flush()
        return {
            "business_eligibility_certificate_id": row.id,
            "row_version": row.row_version,
            "site_id": row.site_id,
            "company_id": row.company_id,
            "latest_flag": row.latest_flag,
            "latest_version_id": version.id,
            "latest_version_no": version.version_no,
            "certificate_number": version.certificate_number,
            "issued_on": version.issued_on,
            "expires_on": version.expires_on,
            "professional_responsible_person_name": version.professional_responsible_person_name,
            "notes": version.notes,
            "linked_certificates": self._serialize_business_eligibility_links(created_links),
            "audit_event_id": audit_event.id,
            "inspection_event_id": None,
        }

    def promote_business_eligibility_current(
        self,
        session: Session,
        *,
        business_eligibility_certificate_id: str,
        expected_version: int | None = None,
        reason: str | None,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        # Match the HTTP route at the service mutation owner, before
        # resolving Site/Certificate identity, locking or writing audit.
        if CERTIFICATE_APPROVE_PERMISSION not in user.permissions:
            raise HTTPException(status_code=403, detail="Missing required permission: certificate.approve.")
        # Resolve the cached candidate inside the same no-autoflush owner
        # boundary: Session.get may otherwise flush an unrelated dirty Site
        # before the committed Site/Company lock-and-compare gate executes.
        # As for GxP, the Site lock must be the candidate's canonical owner.
        with session.no_autoflush:
            row = self._get_business_eligibility(session, business_eligibility_certificate_id)
            owner_site_id = session.scalar(
                select(BusinessEligibilityCertificate.site_id)
                .where(BusinessEligibilityCertificate.id == business_eligibility_certificate_id)
            )
            if owner_site_id is None:
                raise HTTPException(status_code=404, detail="Business eligibility certificate not found.")
            if row.site_id != owner_site_id:
                raise HTTPException(status_code=409, detail="Business eligibility Site owner changed; reload canonical certificate.")
            site = self._lock_site(session, owner_site_id)
            persisted_company_id = session.scalar(
                select(Site.company_id).where(Site.id == owner_site_id)
            )
            # Detect pending Site owner edits as well as committed changes by
            # another writer. Neither may be flushed/accepted as a silent
            # Company switch during a Current-promotion mutation.
            if (
                persisted_company_id is None
                or site.company_id != persisted_company_id
                or row.company_id != persisted_company_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility Site/Company owner mismatch; reload canonical Site.",
                )
            # A pending edit to any of these cached owners must not be flushed
            # as a side effect of promotion, or discarded by refresh.
            if session.is_modified(site, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility Site has uncommitted changes; resolve draft before promotion.",
                )
            if session.is_modified(row, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility certificate has uncommitted changes; resolve draft before promotion.",
                )
            session.refresh(row)
            if row.site_id != owner_site_id:
                raise HTTPException(status_code=409, detail="Business eligibility Site owner changed; reload canonical certificate.")
            if row.company_id != persisted_company_id:
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility Site/Company owner mismatch; reload canonical Site.",
                )
            self._assert_expected_version(row, expected_version, label="business_eligibility_certificate")
            candidate_version = self._load_latest_business_eligibility_version(session, row.id)
            if session.is_modified(candidate_version, include_collections=False):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility version has uncommitted changes; resolve draft before promotion.",
                )
            session.refresh(candidate_version)
            # The readiness blocker refreshes DB-current peers and their
            # versions. Admit those identities before populate_existing can
            # overwrite a cached draft, while holding the owning Site lock.
            current_peer_ids = session.scalars(
                select(BusinessEligibilityCertificate.id).where(
                    BusinessEligibilityCertificate.site_id == owner_site_id,
                    BusinessEligibilityCertificate.latest_flag.is_(True),
                )
            ).all()
            for current_peer_id in current_peer_ids:
                peer = session.get(BusinessEligibilityCertificate, current_peer_id)
                if peer is not None and session.is_modified(peer, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Current business eligibility certificate has uncommitted changes; resolve draft before promotion.",
                    )
                peer_version = self._load_latest_business_eligibility_version(session, current_peer_id)
                if session.is_modified(peer_version, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Current business eligibility version has uncommitted changes; resolve draft before promotion.",
                    )
            # The blocker refreshes persisted link rows and their linked GxP
            # Certificate/Case/Line graph with populate_existing=True.
            # Inspect cached drafts using committed link identities first.
            committed_links = session.execute(
                select(
                    BusinessEligibilityCertificateLink.id,
                    BusinessEligibilityCertificateLink.certificate_id,
                ).where(
                    BusinessEligibilityCertificateLink.business_eligibility_version_id == candidate_version.id
                )
            ).all()
            for link_id, linked_certificate_id in committed_links:
                link = session.get(BusinessEligibilityCertificateLink, link_id)
                if link is not None and session.is_modified(link, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Business eligibility linked certificate has uncommitted changes; resolve draft before promotion.",
                    )
                linked = session.get(Certificate, linked_certificate_id)
                if linked is None:
                    continue
                if session.is_modified(linked, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Linked GxP certificate has uncommitted changes; resolve draft before promotion.",
                    )
                if linked.case_id is not None:
                    linked_case = session.get(Case, linked.case_id)
                    if linked_case is not None and session.is_modified(linked_case, include_collections=False):
                        raise HTTPException(
                            status_code=409,
                            detail="Linked GxP Case has uncommitted changes; resolve draft before promotion.",
                        )
                if linked.production_line_id is not None:
                    linked_line = session.get(ProductionLine, linked.production_line_id)
                    if linked_line is not None and session.is_modified(linked_line, include_collections=False):
                        raise HTTPException(
                            status_code=409,
                            detail="Linked GxP ProductionLine has uncommitted changes; resolve draft before promotion.",
                        )
            # Promotion never edits CertificateLink children. Its final
            # flush must not persist pending/dirty operator link drafts of
            # either the candidate or a DB-current peer as collateral writes.
            affected_version_ids = {candidate_version.id}
            for current_peer_id in current_peer_ids:
                affected_version_ids.add(
                    self._load_latest_business_eligibility_version(session, current_peer_id).id
                )
            link_ids = session.scalars(
                select(BusinessEligibilityCertificateLink.id).where(
                    BusinessEligibilityCertificateLink.business_eligibility_version_id.in_(
                        affected_version_ids
                    )
                )
            ).all()
            for link_id in link_ids:
                cached_link = session.get(BusinessEligibilityCertificateLink, link_id)
                if cached_link is not None and session.is_modified(cached_link, include_collections=False):
                    raise HTTPException(
                        status_code=409,
                        detail="Business eligibility link has uncommitted changes; resolve draft before promotion.",
                    )
            # A persisted link can be locally reparented *into* the candidate
            # or current peer from an otherwise unrelated historical Version.
            # Its committed FK is outside the SELECT above; inspect cached
            # dirty objects' new FK too, without refreshing operator drafts.
            if any(
                isinstance(item, BusinessEligibilityCertificateLink)
                and item.business_eligibility_version_id in affected_version_ids
                and session.is_modified(item, include_collections=False)
                for item in session.dirty
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility link has uncommitted changes; resolve draft before promotion.",
                )
            if any(
                isinstance(item, BusinessEligibilityCertificateLink)
                and item.business_eligibility_version_id in affected_version_ids
                for item in session.new
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility link has uncommitted changes; resolve draft before promotion.",
                )
            # Promotion cannot flush a linked child explicitly deleted by
            # an operator in this reused Session.
            if any(
                isinstance(item, BusinessEligibilityCertificateLink)
                and item.business_eligibility_version_id in affected_version_ids
                for item in session.deleted
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Business eligibility link has uncommitted changes; resolve draft before promotion.",
                )
            # Block foreign Case/other independent drafts before readiness
            # reads or the final Current-promotion audit/aggregate flush.
            self._assert_mutation_session_clean(session, operation="business eligibility current promotion")
        blocker = self._get_business_eligibility_promotion_blocker(
            session,
            certificate=row,
            version=candidate_version,
        )
        if blocker is not None:
            details = {
                "certificate_data_incomplete": "Business eligibility promotion requires certificate number and issue date.",
                "site_company_owner_mismatch": "Business eligibility certificate Company does not match the owning Site's current Company.",
                "invalid_linked_certificate": "Business eligibility promotion references an invalid linked Case, canonical ProductionLine, or cross-site certificate.",
                "multiple_current_records": "Business eligibility promotion is blocked because the site has multiple current records.",
                "already_current": "Business eligibility certificate is already the current record for this site.",
                "current_record_incomplete": "Business eligibility promotion is blocked because the current record is incomplete.",
                "candidate_issue_date_precedes_current": "Business eligibility promotion requires a candidate issue date that is not older than the current active record.",
            }
            raise HTTPException(status_code=409, detail=details[blocker])

        actor = self._get_or_create_app_user(session, user)
        current_rows = self._business_eligibility_current_rows(session, site_id=row.site_id)
        current = current_rows[0] if current_rows else None
        previous_current_id = None if current is None else current.id
        before = {
            "latest_flag": row.latest_flag,
            "previous_current_certificate_id": previous_current_id,
        }
        if current is not None and current.id != row.id:
            current.latest_flag = False
        row.latest_flag = True
        after = {
            "latest_flag": row.latest_flag,
            "previous_current_certificate_id": previous_current_id,
        }
        audit_event = self._write_audit_event(
            session,
            actor=actor,
            entity_type="business_eligibility_certificate",
            entity_id=row.id,
            action="business_eligibility.promote_current",
            payload=self._build_stage_payload(
                previous_current_certificate_id=previous_current_id,
                candidate_certificate_id=row.id,
                candidate_issued_on=candidate_version.issued_on.isoformat(),
                reason=reason,
            ),
            before=before,
            after=after,
            reason=reason,
        )
        created_links = list(
            session.scalars(
                select(BusinessEligibilityCertificateLink).where(
                    BusinessEligibilityCertificateLink.business_eligibility_version_id == candidate_version.id
                )
            )
        )
        session.flush()
        return {
            "business_eligibility_certificate_id": row.id,
            "row_version": row.row_version,
            "site_id": row.site_id,
            "company_id": row.company_id,
            "latest_flag": row.latest_flag,
            "latest_version_id": candidate_version.id,
            "latest_version_no": candidate_version.version_no,
            "certificate_number": candidate_version.certificate_number,
            "issued_on": candidate_version.issued_on,
            "expires_on": candidate_version.expires_on,
            "professional_responsible_person_name": candidate_version.professional_responsible_person_name,
            "notes": candidate_version.notes,
            "linked_certificates": self._serialize_business_eligibility_links(created_links),
            "audit_event_id": audit_event.id,
            "inspection_event_id": None,
        }
