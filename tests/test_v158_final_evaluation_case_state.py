"""V158: final-evaluation mutation/readiness state parity, SQLite synthetic only."""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from backend.app.auth import build_authenticated_user
from backend.app.db.base import Base
from backend.app.db.enums import CaseState
from backend.app.db.models.phase1 import (
    AuditEvent, Case, CaseAssessment, Company, InspectionOutcome, Site,
)
from backend.app.services.catalog import CatalogReadService
from backend.app.services.workflow import CaseWorkflowService

USER = build_authenticated_user(
    "v158-final-admission", "manager", permissions={"inspection.edit"},
)
ALLOWED = (CaseState.INSPECTION_COMPLETED, CaseState.AWAITING_CERTIFICATE_DECISION)
BLOCKED = (
    CaseState.DRAFT, CaseState.APPLICATION_RECEIVED, CaseState.UNDER_ASSESSMENT,
    CaseState.PLANNED, CaseState.DECISION_ISSUED, CaseState.INSPECTION_IN_PROGRESS,
    CaseState.CERTIFIED, CaseState.CLOSED, CaseState.CANCELLED,
)


@pytest.fixture
def seeded(request, tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'v158-finalization.sqlite').as_posix()}",
        future=True,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(legal_name="Synthetic company")
        db.add(company)
        db.flush()
        site = Site(company_id=company.id, site_name="Synthetic site")
        db.add(site)
        db.flush()
        case = Case(site_id=site.id, gxp_type="GMP", state=request.param)
        db.add(case)
        db.flush()
        db.add_all([
            CaseAssessment(case_id=case.id, assessment_result="Dossier assessment"),
            InspectionOutcome(case_id=case.id, outcome_result="Inspection result"),
        ])
        db.commit()
        outcome = db.scalar(
            select(InspectionOutcome).where(InspectionOutcome.case_id == case.id)
        )
        identifiers = case.id, outcome.id, outcome.row_version
    try:
        yield engine, identifiers
    finally:
        engine.dispose()


def readiness(db, case_id):
    workspace = CatalogReadService().get_case_workspace(
        db, case_id=case_id, user=USER,
    )
    return workspace["inspection"]["final_evaluation_readiness"]


@pytest.mark.parametrize("seeded", BLOCKED, indirect=True)
def test_ineligible_case_cannot_finalize_or_flush_drafts(seeded):
    engine, (case_id, outcome_id, version) = seeded
    with Session(engine, autoflush=True) as db:
        row = db.get(Case, case_id)
        projection = readiness(db, case_id)
        assert projection["available"] is False
        assert projection["reason_code"] == (
            "terminal_case"
            if row.state in (CaseState.CLOSED, CaseState.CANCELLED)
            else "invalid_case_state"
        )
        pending = Company(legal_name="Uncommitted operator draft")
        db.add(pending)
        flushes = []

        def reject_flush(*_):
            flushes.append(True)
            raise AssertionError("Rejected finalization autoflushed a draft")

        event.listen(db, "before_flush", reject_flush)
        try:
            with pytest.raises(HTTPException) as error:
                CaseWorkflowService().finalize_inspection_outcome(
                    db, case_id=case_id, expected_version=version,
                    final_evaluation="Illegal finalization",
                    reason="Synthetic", user=USER,
                )
        finally:
            event.remove(db, "before_flush", reject_flush)

        assert error.value.status_code == 409
        assert not flushes and pending in db.new
        assert db.get(InspectionOutcome, outcome_id).final_evaluation is None
        db.rollback()

    with Session(engine) as verify:
        outcome = verify.get(InspectionOutcome, outcome_id)
        assert outcome.outcome_result == "Inspection result"
        assert outcome.final_evaluation is None
        assessment = verify.scalar(
            select(CaseAssessment).where(CaseAssessment.case_id == case_id)
        )
        assert assessment.assessment_result == "Dossier assessment"
        assert verify.scalar(select(func.count(AuditEvent.id))) == 0


@pytest.mark.parametrize("seeded", ALLOWED, indirect=True)
def test_completed_inspection_can_finalize_without_cross_owner_write(seeded):
    engine, (case_id, outcome_id, version) = seeded
    with Session(engine) as db:
        projection = readiness(db, case_id)
        assert projection["available"] is True
        assert projection["expected_version"] == version
        result = CaseWorkflowService().finalize_inspection_outcome(
            db, case_id=case_id, expected_version=version,
            final_evaluation="Final grade", reason="Synthetic", user=USER,
        )
        assert result["outcome_result"] == "Inspection result"
        assert result["final_evaluation"] == "Final grade"
        db.commit()

    with Session(engine) as verify:
        outcome = verify.get(InspectionOutcome, outcome_id)
        assessment = verify.scalar(
            select(CaseAssessment).where(CaseAssessment.case_id == case_id)
        )
        assert outcome.outcome_result == "Inspection result"
        assert outcome.final_evaluation == "Final grade"
        assert assessment.assessment_result == "Dossier assessment"
        assert verify.scalar(select(func.count(AuditEvent.id))) == 1
