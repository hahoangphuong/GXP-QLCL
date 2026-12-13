"""Real service-level workflow on an isolated, migrated PostgreSQL schema.

Opt in only against the named loopback disposable databases. No rehearsal DB.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app.auth import ROLE_PERMISSIONS, build_authenticated_user, get_authenticated_user
from backend.app.db.enums import CaseState
from backend.app.db.models.phase1 import AuditEvent, CapaCycle, Case, CaseCertificateNonissuanceDecision, Certificate, CertificateScope, CertificateVersion, Company, ProductionLine, InspectionApprovalSubmission, InspectionApprovalDocumentLink, InspectionOutcome, Document, Site, ChangeRequestAffectedArtifact, ChangeRequestIssuedArtifact, BusinessEligibilityCertificate, BusinessEligibilityVersion, Person, InspectionTeam, InspectionTeamMember, CaseEvaluationScope, CaseEvaluationScopeBlock, CaseEvaluationScopeSelection, EvaluationScopeTaxonomyNode, EvaluationScopeTaxonomyVersion
from backend.app.services.catalog import CatalogReadService
from backend.app.services.workflow import CaseWorkflowService
from backend.app.main import create_app


@pytest.fixture(scope="module")
def pg_engine():
    if os.environ.get("GXP_CANONICAL_WORKFLOW_POSTGRES") != "1":
        pytest.skip("explicit disposable PostgreSQL workflow gate required")
    url = make_url(os.environ["DATABASE_URL"])
    if (url.get_backend_name() != "postgresql" or url.host not in {"127.0.0.1", "localhost"}
            or url.database not in {"gxp_qlcl_test", "gxp_workflow_disposable"}):
        pytest.fail("Refusing non-disposable PostgreSQL database")
    schema = "workflow_it_" + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True,
                       env={**os.environ, "DATABASE_URL": scoped.render_as_string(hide_password=False)})
        engine = create_engine(scoped)
        try:
            yield engine
        finally:
            engine.dispose()
    finally:
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


USER = build_authenticated_user("workflow-integration", "admin", permissions=ROLE_PERMISSIONS["admin"])
DAY = date(2026, 10, 1)
SERVICE = CaseWorkflowService()
CATALOG = CatalogReadService()


def write(engine, fn, **kwargs):
    with Session(engine) as session:
        result = fn(session, user=USER, **kwargs)
        session.commit()
        return result


def seed(engine):
    with Session(engine) as session:
        company = Company(legal_name=f"Synthetic {uuid4()}")
        session.add(company); session.flush()
        site = Site(company_id=company.id, site_name="Synthetic workflow site")
        session.add(site); session.flush()
        case = Case(site_id=site.id, gxp_type="GMP", state=CaseState.INSPECTION_IN_PROGRESS)
        session.add(case); session.flush()
        ids = case.id, site.id
        session.commit()
        return ids


def transition(engine, case_id, state, version=None):
    return write(engine, SERVICE.transition_case, case_id=case_id, target_state=state,
                 expected_version=version, reason="synthetic transition")


def create_cycle(engine, case_id):
    return write(engine, SERVICE.create_capa_cycle, case_id=case_id, requested_on=DAY,
                 incoming_reference="initial", notes="draft", reason="synthetic CAPA")


def assess_cycle(engine, cycle, result):
    submitted = write(engine, SERVICE.submit_capa_cycle, capa_cycle_id=cycle["capa_cycle_id"],
                      expected_version=cycle["row_version"], submitted_on=DAY, notes="received", reason=None)
    return write(engine, SERVICE.assess_capa_cycle, capa_cycle_id=cycle["capa_cycle_id"],
                 expected_version=submitted["row_version"], assessed_on=DAY, assessor_name=None,
                 result=result, notes="assessed", reason=None)


def approval(engine, case_id, stage, parent=None):
    return write(engine, SERVICE.create_approval_submission, case_id=case_id, stage=stage,
                 reference=f"{stage}-synthetic", submitted_on=DAY, submitted_time=None,
                 pct_submission_id=parent, reason=None)


def complete(engine, submission):
    return write(engine, SERVICE.complete_approval_submission,
                 approval_submission_id=submission["approval_submission_id"],
                 expected_version=submission["row_version"], completed_on=DAY, completed_time=None, reason=None)


def issue(engine, case_id, site_id):
    return write(engine, SERVICE.issue_certificate, site_id=site_id, case_id=case_id,
                 certificate_type="GMP", issuance_basis="inspection_case", certificate_number="SYNTH-1",
                 issue_date=DAY, expiry_date=date(2027, 10, 1),
                 scopes=[{"scope_key": "s1", "scope_text": "Synthetic scope", "language_code": "vi", "sort_order": 1}],
                 reason="synthetic issue")


@pytest.mark.parametrize("reject_first", [False, True], ids=["accepted-first", "rejected-then-accepted"])
def test_capa_approval_certificate_through_closed_case(pg_engine, reject_first):
    case_id, site_id = seed(pg_engine)
    write(pg_engine, SERVICE.upsert_inspection_outcome, case_id=case_id, inspected_on=DAY,
          inspected_to_on=DAY, decision_reference=None, bbkt_reference=None,
          outcome_result="synthetic inspection", reason=None)
    transition(pg_engine, case_id, "inspection_completed")
    first = create_cycle(pg_engine, case_id)
    first = write(pg_engine, SERVICE.update_capa_cycle, capa_cycle_id=first["capa_cycle_id"],
                  expected_version=first["row_version"], requested_on=DAY, incoming_reference="CAPA-1",
                  notes="updated", reason=None)
    first = assess_cycle(pg_engine, first, "rejected" if reject_first else "accepted")
    if reject_first:
        with pytest.raises(HTTPException) as blocked:
            transition(pg_engine, case_id, "awaiting_certificate_decision")
        assert blocked.value.status_code == 409
        with pytest.raises(HTTPException) as blocked_issue:
            issue(pg_engine, case_id, site_id)
        assert blocked_issue.value.status_code == 409
        second = create_cycle(pg_engine, case_id)
        assert second["round_no"] == 2 and second["capa_cycle_id"] != first["capa_cycle_id"]
        assess_cycle(pg_engine, second, "accepted")
        with Session(pg_engine) as session:
            rounds = SERVICE.list_capa_cycles(session, case_id=case_id)
            assert [row["status"] for row in rounds] == ["rejected", "accepted"]
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    with Session(pg_engine) as session:
        assert SERVICE.get_case_certificate_issue_readiness(session, case_id=case_id, user=USER)["available"]
    pct = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    ct = complete(pg_engine, approval(pg_engine, case_id, "CT", pct["approval_submission_id"]))
    assert ct["pct_submission_id"] == pct["approval_submission_id"]
    cert = issue(pg_engine, case_id, site_id)
    assert cert["latest_flag"] is False and cert["case_id"] == case_id
    with Session(pg_engine) as session:
        detail = CATALOG.get_gxp_certificate_detail(session, certificate_id=cert["certificate_id"])
        assert detail["certificate_id"] == cert["certificate_id"] and detail["site_id"] == site_id
        assert detail["latest_flag"] is False
        history = CATALOG.get_gxp_certificate_version_history(session, certificate_id=cert["certificate_id"])
        assert history["case_id"] == case_id and history["site_id"] == site_id
        assert history["latest_version_id"] == cert["latest_version_id"]
        assert history["versions"][0]["scopes"][0]["scope_text"] == "Synthetic scope"
        actions = SERVICE.get_certificate_action_readiness(session, certificate_id=cert["certificate_id"], user=USER)
        assert next(x for x in actions if x["action_key"] == "promote_current")["available"]
    write(pg_engine, SERVICE.promote_certificate_current, certificate_id=cert["certificate_id"],
          expected_version=cert["row_version"], reason="synthetic promotion")
    transition(pg_engine, case_id, "certified")
    transition(pg_engine, case_id, "closed")
    with Session(pg_engine) as session:
        workspace = CATALOG.get_case_workspace(session, case_id=case_id, user=USER)
        assert workspace["case_summary"]["state"] == "closed"
        assert session.get(Certificate, cert["certificate_id"]).latest_flag is True
        assert session.scalar(select(func.count()).select_from(CertificateVersion).where(CertificateVersion.certificate_id == cert["certificate_id"])) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.entity_id == cert["certificate_id"], AuditEvent.action == "certificate.issue")) == 1


def test_approval_parent_identity_and_terminal_guard(pg_engine):
    case_id, _ = seed(pg_engine)
    other_case, _ = seed(pg_engine)
    first = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    second = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    unfinished = approval(pg_engine, case_id, "PCT")
    other = complete(pg_engine, approval(pg_engine, other_case, "PCT"))
    ct1 = approval(pg_engine, case_id, "CT", first["approval_submission_id"])
    ct2 = approval(pg_engine, case_id, "CT", second["approval_submission_id"])
    assert ct1["pct_submission_id"] != ct2["pct_submission_id"]
    with Session(pg_engine) as session:
        workspace = CATALOG.get_case_workspace(session, case_id=case_id, user=USER)
        records = list(reversed(workspace["inspection"]["approval_submissions"]))
        parents = {row["approval_submission_id"]: row["pct_submission_id"] for row in records if row["stage"] == "CT"}
        assert parents == {ct1["approval_submission_id"]: first["approval_submission_id"],
                           ct2["approval_submission_id"]: second["approval_submission_id"]}
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
    for parent in (unfinished, other, ct1):
        with pytest.raises(HTTPException) as blocked:
            approval(pg_engine, case_id, "CT", parent["approval_submission_id"])
        assert blocked.value.status_code == 422
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
    transition(pg_engine, case_id, "cancelled")
    with pytest.raises(HTTPException) as blocked:
        complete(pg_engine, ct1)
    assert blocked.value.status_code == 409


def test_competing_capa_creation_serializes_and_leaves_one_audit(pg_engine):
    case_id, _ = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    gate = Barrier(2)
    def attempt():
        gate.wait()
        try:
            return ("ok", create_cycle(pg_engine, case_id))
        except HTTPException as exc:
            return ("rejected", exc.status_code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(x[0] for x in results) == ["ok", "rejected"]
    assert next(x[1] for x in results if x[0] == "rejected") == 409
    with Session(pg_engine) as session:
        rows = list(session.scalars(select(CapaCycle).where(CapaCycle.case_id == case_id)))
        assert len(rows) == 1 and rows[0].round_no == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.entity_id == rows[0].id, AuditEvent.action == "capa_cycle.create")) == 1


def test_stale_versions_and_competing_approval_completion(pg_engine):
    case_id, _ = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    cycle = create_cycle(pg_engine, case_id)
    updated = write(pg_engine, SERVICE.update_capa_cycle, capa_cycle_id=cycle["capa_cycle_id"],
                    expected_version=cycle["row_version"], requested_on=DAY, incoming_reference="new",
                    notes="preserved", reason=None)
    with pytest.raises(HTTPException) as stale_update:
        write(pg_engine, SERVICE.update_capa_cycle, capa_cycle_id=cycle["capa_cycle_id"],
              expected_version=cycle["row_version"], requested_on=DAY, incoming_reference="stale",
              notes=None, reason=None)
    assert stale_update.value.status_code == 409
    submitted = write(pg_engine, SERVICE.submit_capa_cycle, capa_cycle_id=updated["capa_cycle_id"],
                      expected_version=updated["row_version"], submitted_on=DAY, notes=None, reason=None)
    with pytest.raises(HTTPException) as stale_assess:
        write(pg_engine, SERVICE.assess_capa_cycle, capa_cycle_id=cycle["capa_cycle_id"],
              expected_version=updated["row_version"], assessed_on=DAY, assessor_name=None,
              result="accepted", notes=None, reason=None)
    assert stale_assess.value.status_code == 409
    write(pg_engine, SERVICE.assess_capa_cycle, capa_cycle_id=cycle["capa_cycle_id"],
          expected_version=submitted["row_version"], assessed_on=DAY, assessor_name=None,
          result="accepted", notes=None, reason=None)
    with Session(pg_engine) as session:
        case_version = session.get(Case, case_id).row_version
    with pytest.raises(HTTPException) as stale_case:
        transition(pg_engine, case_id, "awaiting_certificate_decision", case_version + 1)
    assert stale_case.value.status_code == 409
    with Session(pg_engine) as session:
        for action in ("capa_cycle.update", "capa_cycle.assess"):
            assert session.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.entity_id == cycle["capa_cycle_id"], AuditEvent.action == action)) == 1
    submission = approval(pg_engine, case_id, "PCT")
    gate = Barrier(2)
    def attempt():
        gate.wait()
        try:
            return ("ok", complete(pg_engine, submission))
        except HTTPException as exc:
            return ("rejected", exc.status_code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(x[0] for x in outcomes) == ["ok", "rejected"]
    assert next(x[1] for x in outcomes if x[0] == "rejected") == 409
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == submission["approval_submission_id"],
            AuditEvent.action == "inspection_approval_submission.complete")) == 1


def test_competing_gmp_issuance_is_unique_and_rollback_leaves_no_audit(pg_engine):
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    cycle = create_cycle(pg_engine, case_id)
    with pytest.raises(HTTPException) as blocked:
        issue(pg_engine, case_id, site_id)
    assert blocked.value.status_code == 409
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(Certificate).where(Certificate.case_id == case_id)) == 0
    assess_cycle(pg_engine, cycle, "accepted")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    gate = Barrier(2)
    def attempt():
        gate.wait()
        try:
            return ("ok", issue(pg_engine, case_id, site_id))
        except HTTPException as exc:
            return ("rejected", exc.status_code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(x[0] for x in outcomes) == ["ok", "rejected"]
    assert next(x[1] for x in outcomes if x[0] == "rejected") == 409
    with Session(pg_engine) as session:
        certs = list(session.scalars(select(Certificate).where(Certificate.case_id == case_id)))
        assert len(certs) == 1
        assert session.scalar(select(func.count()).select_from(CertificateVersion).where(CertificateVersion.certificate_id == certs[0].id)) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.entity_id == certs[0].id, AuditEvent.action == "certificate.issue")) == 1


def test_incomplete_candidate_requires_edit_before_current_promotion(pg_engine):
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = write(pg_engine, SERVICE.issue_certificate, site_id=site_id, case_id=case_id,
                      certificate_type="GMP", issuance_basis="inspection_case", certificate_number=None,
                      issue_date=None, expiry_date=None, scopes=[], reason=None)
    with Session(pg_engine) as session:
        action = next(x for x in SERVICE.get_certificate_action_readiness(session,
                      certificate_id=candidate["certificate_id"], user=USER) if x["action_key"] == "promote_current")
        assert action["reason_code"] == "certificate_data_incomplete" and not action["available"]
    with pytest.raises(HTTPException) as blocked:
        write(pg_engine, SERVICE.promote_certificate_current, certificate_id=candidate["certificate_id"],
              expected_version=candidate["row_version"], reason=None)
    assert blocked.value.status_code == 409
    revised = write(pg_engine, SERVICE.upsert_certificate_latest_version, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"], certificate_number="SYNTH-READY", issue_date=DAY,
                    expiry_date=date(2027, 10, 1), scopes=[], reason="complete candidate")
    assert revised["row_version"] > candidate["row_version"]
    write(pg_engine, SERVICE.promote_certificate_current, certificate_id=candidate["certificate_id"],
          expected_version=revised["row_version"], reason=None)


def test_readiness_rejects_unaccepted_capa_even_on_imported_eligible_case(pg_engine):
    # A legacy snapshot may already be in the decision state with an unaccepted
    # CAPA; current transitions never create this combination. Keep it
    # synthetic and verify the persisted policy without repairing history.
    case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as session:
        session.get(Case, case_id).state = CaseState.AWAITING_CERTIFICATE_DECISION
        session.add(CapaCycle(case_id=case_id, round_no=1, status="rejected", result="rejected"))
        session.commit()
    with Session(pg_engine) as session:
        ready = SERVICE.get_case_certificate_issue_readiness(session, case_id=case_id, user=USER)
        assert not ready["available"] and ready["reason_code"] == "latest_capa_not_accepted"
    with pytest.raises(HTTPException) as blocked:
        issue(pg_engine, case_id, site_id)
    assert blocked.value.status_code == 409
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(Certificate).where(Certificate.case_id == case_id)) == 0


def test_approval_timestamp_defaults_survive_migration_round_trip(pg_engine):
    def defaults():
        with pg_engine.connect() as conn:
            return dict(conn.execute(text("SELECT column_name, column_default FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'inspection_approval_submission' "
                "AND column_name IN ('created_at', 'updated_at')")).all())
    assert all(defaults().values())
    env = {**os.environ, "DATABASE_URL": pg_engine.url.render_as_string(hide_password=False)}
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "20261101_0027"], check=True, env=env)
    assert all(value is None for value in defaults().values())
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, env=env)
    assert all(defaults().values())


@pytest.mark.parametrize("operation", ["issue", "approval"])
def test_terminal_transition_serializes_against_writes(pg_engine, operation):
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    gate = Barrier(2)
    def cancel():
        gate.wait()
        return transition(pg_engine, case_id, "cancelled")
    def competing_write():
        gate.wait()
        try:
            result = issue(pg_engine, case_id, site_id) if operation == "issue" else approval(pg_engine, case_id, "PCT")
            return ("ok", result)
        except HTTPException as exc:
            return ("rejected", exc.status_code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        cancel_future = pool.submit(cancel)
        write_future = pool.submit(competing_write)
        assert cancel_future.result()["current_state"] == "cancelled"
        outcome = write_future.result()
    assert outcome[0] == "ok" or outcome == ("rejected", 409)
    with Session(pg_engine) as session:
        assert session.get(Case, case_id).state == CaseState.CANCELLED
        certificates = session.scalar(select(func.count()).select_from(Certificate).where(Certificate.case_id == case_id))
        if operation == "issue":
            assert certificates == (1 if outcome[0] == "ok" else 0)
        else:
            approvals = session.scalar(select(func.count()).select_from(InspectionApprovalSubmission).where(InspectionApprovalSubmission.case_id == case_id))
            assert approvals == (1 if outcome[0] == "ok" else 0)
    with pytest.raises(HTTPException) as blocked:
        if operation == "issue":
            issue(pg_engine, case_id, site_id)
        else:
            approval(pg_engine, case_id, "PCT")
    assert blocked.value.status_code == 409


def test_http_approval_write_and_workspace_read_use_same_canonical_identity(pg_engine):
    case_id, _ = seed(pg_engine)
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: USER
    async def request(method, path, payload=None):
        body = b"" if payload is None else json.dumps(payload).encode()
        messages = []
        received = False
        async def receive():
            nonlocal received
            if not received:
                received = True
                return {"type": "http.request", "body": body, "more_body": False}
            await asyncio.Future()
        async def send(message):
            messages.append(message)
        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                   "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
                   "query_string": b"", "headers": [(b"content-type", b"application/json")],
                   "client": ("127.0.0.1", 12345), "server": ("localhost", 80), "root_path": ""}, receive, send)
        status = next(x["status"] for x in messages if x["type"] == "http.response.start")
        response_body = b"".join(x.get("body", b"") for x in messages if x["type"] == "http.response.body")
        return status, json.loads(response_body)
    async def scenario():
        status, submission = await request("POST", f"/cases/{case_id}/approval-submissions/PCT", {
            "reference": "HTTP-PCT", "submitted_on": "2026-10-01", "submitted_time": None,
            "pct_submission_id": None, "reason": "synthetic HTTP test",
        })
        assert status == 200, submission
        status, completed = await request("POST", f"/approval-submissions/{submission['approval_submission_id']}/complete", {
            "expected_version": submission["row_version"], "completed_on": "2026-10-01",
            "completed_time": None, "reason": None,
        })
        assert status == 200, completed
        status, workspace = await request("GET", f"/cases/{case_id}/workspace")
        assert status == 200, workspace
        records = workspace["inspection"]["approval_submissions"]
        assert [(x["approval_submission_id"], x["completed_on"]) for x in records] == [
            (submission["approval_submission_id"], "2026-10-01")]
        app.dependency_overrides[get_authenticated_user] = lambda: build_authenticated_user("reader-test", "reader", permissions=ROLE_PERMISSIONS["reader"])
        status, denied = await request("POST", f"/cases/{case_id}/approval-submissions/PCT", {
            "reference": "not-authorized", "submitted_on": "2026-10-01",
            "submitted_time": None, "pct_submission_id": None, "reason": None,
        })
        assert status == 403, denied
    asyncio.run(scenario())
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(InspectionApprovalSubmission).where(InspectionApprovalSubmission.case_id == case_id)) == 1


@pytest.mark.parametrize("issuance_basis", [
    "administrative_no_inspection", "inspection_case",
])
def test_certificate_link_rejects_cross_gxp_case_for_every_issuance_basis(
    pg_engine, issuance_basis,
):
    """A linked Certificate must use the Case's canonical GxP, not merely its Site.

    Administrative issuance cannot create a cross-GxP Case/Certificate link
    that the read model immediately rejects as corrupt historical ownership.
    Failed admission must not create a Certificate or an audit event.
    """
    case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.commit()

    with Session(pg_engine) as session:
        before_certs = session.scalar(
            select(func.count()).select_from(Certificate).where(
                Certificate.case_id == case_id,
            )
        )
        before_events = session.scalar(
            select(func.count()).select_from(AuditEvent)
        )
        with pytest.raises(HTTPException) as blocked:
            SERVICE.issue_certificate(
                session, site_id=site_id, case_id=case_id,
                certificate_type="GLP", issuance_basis=issuance_basis,
                certificate_number="SYNTH-CROSS-GXP",
                issue_date=DAY, expiry_date=date(2027, 10, 1),
                scopes=[], reason="cross-gxp synthetic guard", user=USER,
            )
        assert blocked.value.status_code == 422
        assert session.scalar(
            select(func.count()).select_from(Certificate).where(
                Certificate.case_id == case_id,
            )
        ) == before_certs
        assert session.scalar(
            select(func.count()).select_from(AuditEvent)
        ) == before_events
        session.rollback()


def test_certificate_issue_rejects_expiry_before_issue_date_without_writes(pg_engine):
    """An issued certificate candidate cannot expire before its issue date."""
    _case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as session:
        certs_before = session.scalar(select(func.count()).select_from(Certificate))
        events_before = session.scalar(select(func.count()).select_from(AuditEvent))
        with pytest.raises(HTTPException) as blocked:
            SERVICE.issue_certificate(
                session, site_id=site_id, case_id=None,
                certificate_type="GMP",
                issuance_basis="administrative_no_inspection",
                certificate_number="INVALID-DATE-ORDER-ISSUE",
                issue_date=date(2028, 1, 1),
                expiry_date=date(2027, 12, 31),
                scopes=[], reason="synthetic date-order guard", user=USER,
            )
        assert blocked.value.status_code == 422
        assert session.scalar(select(func.count()).select_from(Certificate)) == certs_before
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == events_before
        session.rollback()


def test_certificate_version_edit_rejects_expiry_before_issue_date_without_writes(pg_engine):
    """Editing a latest Version cannot turn a coherent date pair backwards."""
    _case_id, site_id = seed(pg_engine)
    issued = write(
        pg_engine, SERVICE.issue_certificate, site_id=site_id, case_id=None,
        certificate_type="GMP",
        issuance_basis="administrative_no_inspection",
        certificate_number="VALID-DATE-ORDER-ISSUE",
        issue_date=date(2027, 1, 1),
        expiry_date=date(2028, 1, 1),
        scopes=[], reason="synthetic candidate", 
    )
    with Session(pg_engine) as session:
        events_before = session.scalar(select(func.count()).select_from(AuditEvent))
        version_before = session.get(CertificateVersion, issued["latest_version_id"])
        original_dates = (version_before.issue_date, version_before.expiry_date)
        with pytest.raises(HTTPException) as blocked:
            SERVICE.upsert_certificate_latest_version(
                session, certificate_id=issued["certificate_id"],
                expected_version=issued["row_version"],
                certificate_number="INVALID-DATE-ORDER-EDIT",
                issue_date=date(2029, 1, 1),
                expiry_date=date(2028, 12, 31),
                scopes=[], reason="synthetic invalid date edit", user=USER,
            )
        assert blocked.value.status_code == 422
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == events_before
        persisted = session.execute(select(
            CertificateVersion.issue_date, CertificateVersion.expiry_date
        ).where(CertificateVersion.id == issued["latest_version_id"])).one()
        assert tuple(persisted) == original_dates
        session.rollback()


def test_nonissuance_rejects_dirty_cached_case_before_refresh_or_audit(pg_engine):
    """Non-issuance admission must not autoflush or discard an operator Case draft."""
    case_id, _site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.add(InspectionOutcome(
            case_id=case_id, final_evaluation="Synthetic final evaluation"
        ))
        setup.commit()

    with Session(pg_engine) as session:
        case = session.get(Case, case_id)
        expected_version = case.row_version
        original_scope = case.scope_code
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        case.scope_code = "UNSAVED-NONISSUANCE-CASE-DRAFT"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Non-issuance admission autoflushed a Case draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.record_case_nonissuance_decision(
                    session, case_id=case_id,
                    expected_case_version=expected_version,
                    decided_on=DAY, decision_reference="SYNTH-NONISSUANCE",
                    explanation="Synthetic decision",
                    reason="synthetic dirty Case guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert case.scope_code == "UNSAVED-NONISSUANCE-CASE-DRAFT"
            assert case in session.dirty
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(
                    select(Case.scope_code).where(Case.id == case_id)
                ) == original_scope
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_transition_case_rejects_dirty_owner_without_autoflush_or_audit(pg_engine):
    """Changing Case state must not commit an independent operator Case draft."""
    case_id, _site_id = seed(pg_engine)
    with Session(pg_engine) as session:
        case = session.get(Case, case_id)
        original_state = case.state
        original_scope = case.scope_code
        expected_version = case.row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        case.scope_code = "UNSAVED-TRANSITION-CASE-DRAFT"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Case transition autoflushed an operator draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.transition_case(
                    session, case_id=case_id,
                    target_state=CaseState.INSPECTION_COMPLETED.value,
                    expected_version=expected_version,
                    reason="synthetic transition draft guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert case.scope_code == "UNSAVED-TRANSITION-CASE-DRAFT"
            assert case.state == original_state
            assert case in session.dirty
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.execute(
                    select(Case.scope_code, Case.state).where(Case.id == case_id)
                ).one() == (original_scope, original_state)
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_capa_create_rejects_pending_round_without_flushing_operator_draft(pg_engine):
    """A second CAPA create must not persist another in-memory unsubmitted round."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as session:
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        staged = CapaCycle(
            case_id=case_id, round_no=1, status="requested",
            requested_on=DAY, incoming_reference="UNSAVED-CAPA-ROUND",
        )
        session.add(staged)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA creation autoflushed a pending cycle")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.create_capa_cycle(
                    session, case_id=case_id, requested_on=DAY,
                    incoming_reference="SECOND-REQUEST", notes=None,
                    reason="synthetic pending-CAPA guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert staged in session.new
            assert staged.incoming_reference == "UNSAVED-CAPA-ROUND"
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(func.count()).select_from(AuditEvent)
                ) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_final_evaluation_rejects_pending_capa_round_before_audit_or_flush(pg_engine):
    """An unsaved CAPA request cannot disappear from final-evaluation eligibility."""
    case_id, _site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        setup.get(Case, case_id).state = CaseState.INSPECTION_COMPLETED
        stage = InspectionOutcome(
            case_id=case_id, outcome_result="Synthetic inspection result",
        )
        setup.add(stage)
        setup.commit()
        outcome_id = stage.id
    with Session(pg_engine) as session:
        outcome = session.get(InspectionOutcome, outcome_id)
        token = outcome.row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        staged = CapaCycle(
            case_id=case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNSAVED-REMEDIATION",
            status="requested",
        )
        session.add(staged)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Final evaluation autoflushed an unaccepted CAPA draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.finalize_inspection_outcome(
                    session, case_id=case_id, expected_version=token,
                    final_evaluation="Synthetic final determination",
                    reason="synthetic pending CAPA guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "capa" in str(blocked.value.detail).lower()
            assert not flushes
            assert staged in session.new
            assert outcome.final_evaluation is None
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(
                    select(InspectionOutcome.final_evaluation)
                    .where(InspectionOutcome.id == outcome_id)
                ) is None
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_case_transition_rejects_pending_capa_without_flushing_or_transitioning(pg_engine):
    """CAPA pending in the caller Session cannot be implicitly saved by transition."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as session:
        case = session.get(Case, case_id)
        token = case.row_version
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=case_id, round_no=1, status="requested",
            requested_on=DAY, incoming_reference="UNSAVED-TRANSITION-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Case transition autoflushed an unaccepted CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.transition_case(
                    session, case_id=case_id,
                    target_state=CaseState.AWAITING_CERTIFICATE_DECISION.value,
                    expected_version=token, reason="synthetic pending CAPA", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "capa" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            assert case.state == CaseState.INSPECTION_COMPLETED
            with session.no_autoflush:
                assert session.scalar(
                    select(Case.state).where(Case.id == case_id)
                ) == CaseState.INSPECTION_COMPLETED
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("issuance_basis", ["inspection_case", "administrative_no_inspection"])
def test_case_linked_issuance_refuses_pending_capa_without_autoflush(pg_engine, issuance_basis):
    """A staged, unaccepted CAPA cannot be inserted as an issuance side effect."""
    case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.commit()
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        certificate_before = session.scalar(select(func.count()).select_from(Certificate))
        pending = CapaCycle(
            case_id=case_id, round_no=1, status="requested",
            requested_on=DAY, incoming_reference="UNSAVED-ISSUANCE-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Certificate issuance autoflushed an unaccepted CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.issue_certificate(
                    session, site_id=site_id, case_id=case_id,
                    certificate_type="GMP", issuance_basis=issuance_basis,
                    certificate_number="SYNTH-ISSUANCE-PENDING-CAPA",
                    issue_date=DAY, expiry_date=date(2027, 10, 1),
                    scopes=[], reason="synthetic pending CAPA admission", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "capa" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(Certificate)) == certificate_before
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
                ) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_nonissuance_refuses_pending_capa_before_decision_or_audit(pg_engine):
    """An in-memory requested CAPA must not accompany an explicit non-issuance decision."""
    case_id, _site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.add(InspectionOutcome(
            case_id=case_id, final_evaluation="Synthetic final non-issuance evaluation",
        ))
        setup.commit()

    with Session(pg_engine) as session:
        version = session.get(Case, case_id).row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=case_id, round_no=1, status="requested",
            requested_on=DAY, incoming_reference="UNSAVED-NONISSUANCE-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Non-issuance decision autoflushed an unaccepted CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.record_case_nonissuance_decision(
                    session, case_id=case_id, expected_case_version=version,
                    decided_on=DAY, decision_reference="SYNTH-NONISSUANCE-PENDING",
                    explanation="Synthetic explicit refusal",
                    reason="synthetic pending CAPA guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "capa" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert SERVICE.get_case_nonissuance_decision(
                    session, case_id=case_id,
                )["decision"] is None
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
                ) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["create", "complete"])
def test_approval_mutation_refuses_pending_capa_without_autoflush(pg_engine, operation):
    """A PCT creation/completion must never persist a separate unsaved CAPA."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    existing = approval(pg_engine, case_id, "PCT") if operation == "complete" else None

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        approval_before = session.scalar(
            select(func.count()).select_from(InspectionApprovalSubmission)
            .where(InspectionApprovalSubmission.case_id == case_id)
        )
        pending = CapaCycle(
            case_id=case_id, round_no=1, status="requested",
            requested_on=DAY, incoming_reference="UNSAVED-PCT-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Approval operation autoflushed an unaccepted CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_approval_submission(
                        session, case_id=case_id, stage="PCT",
                        reference="SYNTH-PCT-PENDING-CAPA",
                        submitted_on=DAY, submitted_time=None,
                        pct_submission_id=None, reason="pending CAPA admission",
                        user=USER,
                    )
                else:
                    SERVICE.complete_approval_submission(
                        session,
                        approval_submission_id=existing["approval_submission_id"],
                        expected_version=existing["row_version"],
                        completed_on=DAY, completed_time=None,
                        reason="pending CAPA admission", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "capa" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == approval_before
                if existing is not None:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.completed_on)
                        .where(InspectionApprovalSubmission.id == existing["approval_submission_id"])
                    ) is None
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["update", "submit", "assess"])
def test_capa_mutation_rejects_pending_sibling_round_without_autoflush(pg_engine, operation):
    """A separate pending CAPA round cannot be flushed by update/submit/assess."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id)
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="synthetic submission", reason=None,
        )
    with Session(pg_engine) as session:
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=case_id, round_no=2, status="requested",
            requested_on=DAY, incoming_reference="UNSAVED-SIBLING-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed a pending sibling")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="SYNTH-UPDATE",
                        notes="Synthetic update", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        submitted_on=DAY, notes="Synthetic submit",
                        reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        assessed_on=DAY, assessor_name=None,
                        result="accepted", notes="Synthetic accept",
                        reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == 1
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
                assert session.scalar(
                    select(CapaCycle.status).where(
                        CapaCycle.id == target["capa_cycle_id"]
                    )
                ) == ("submitted" if operation == "assess" else "requested")
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["update", "submit", "assess"])
def test_capa_mutation_refuses_pending_delete_before_autoflush(pg_engine, operation):
    """A caller-staged CAPA deletion must not be committed by a separate mutation."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id)
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="synthetic submission", reason=None,
        )
    with Session(pg_engine) as session:
        cycle = session.get(CapaCycle, target["capa_cycle_id"])
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        session.delete(cycle)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation flushed a pending deletion")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="SYNTH-DELETE-GUARD",
                        notes="Synthetic update", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        submitted_on=DAY, notes="Synthetic submit",
                        reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        assessed_on=DAY, assessor_name=None, result="accepted",
                        notes="Synthetic assessment", reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert cycle in session.deleted
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.id == target["capa_cycle_id"])
                ) == 1
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("issuance_basis", ["inspection_case", "administrative_no_inspection"])
def test_case_issuance_refuses_pending_nonissuance_without_autoflush(pg_engine, issuance_basis):
    """A staged legal refusal must not be persisted by a certificate mutation."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.commit()
    with Session(pg_engine) as session:
        actor_id = session.scalar(
            select(AuditEvent.actor_user_id)
            .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
        )
        assert actor_id is not None
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        certificates_before = session.scalar(select(func.count()).select_from(Certificate))
        pending = CaseCertificateNonissuanceDecision(
            case_id=case_id, decided_on=DAY,
            decision_reference="UNSAVED-LEGAL-REFUSAL",
            explanation="Synthetic unsubmitted non-issuance decision",
            recorded_by_user_id=actor_id,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Certificate issuance autoflushed a refusal draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.issue_certificate(
                    session, site_id=site_id, case_id=case_id,
                    certificate_type="GMP", issuance_basis=issuance_basis,
                    certificate_number="SYNTH-REFUSAL-EXCLUSIVITY",
                    issue_date=DAY, expiry_date=date(2027, 10, 1),
                    scopes=[], reason="synthetic refusal draft guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                    .where(CaseCertificateNonissuanceDecision.case_id == case_id)
                ) == 0
                assert session.scalar(select(func.count()).select_from(Certificate)) == certificates_before
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_nonissuance_rejects_pending_case_certificate_before_any_flush(pg_engine):
    """Refusal must not insert a separately staged same-Case certificate."""
    case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.add(InspectionOutcome(
            case_id=case_id, final_evaluation="Synthetic final evaluation",
        ))
        setup.commit()
    with Session(pg_engine) as session:
        version = session.get(Case, case_id).row_version
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        staged = Certificate(
            case_id=case_id, site_id=site_id, certificate_type="GMP",
            issuance_basis="inspection_case", latest_flag=False,
        )
        session.add(staged)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Non-issuance autoflushed an unissued Certificate draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.record_case_nonissuance_decision(
                    session, case_id=case_id, expected_case_version=version,
                    decided_on=DAY, decision_reference="SYNTH-NONISSUANCE-EXCLUSIVITY",
                    explanation="Synthetic refusal decision", reason=None, user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert staged in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(Certificate)
                    .where(Certificate.case_id == case_id)
                ) == 0
                assert SERVICE.get_case_nonissuance_decision(
                    session, case_id=case_id,
                )["decision"] is None
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_competing_case_issuance_and_nonissuance_leave_single_decision(pg_engine):
    """Two real transactions on the same Case cannot both issue and refuse."""
    case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.add(InspectionOutcome(
            case_id=case_id, final_evaluation="Synthetic final evaluation",
        ))
        setup.commit()
        expected_version = case.row_version

    gate = Barrier(2)

    def attempt(kind):
        gate.wait()
        try:
            if kind == "issue":
                result = issue(pg_engine, case_id, site_id)
            else:
                result = write(
                    pg_engine, SERVICE.record_case_nonissuance_decision,
                    case_id=case_id, expected_case_version=expected_version,
                    decided_on=DAY, decision_reference="SYNTH-COMPETING-REFUSAL",
                    explanation="Synthetic competing decision", reason=None,
                )
            return "ok", kind, result
        except HTTPException as exc:
            return "rejected", kind, exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, ("issue", "refuse")))
    assert sorted(x[0] for x in outcomes) == ["ok", "rejected"]
    assert next(x[2] for x in outcomes if x[0] == "rejected") == 409
    with Session(pg_engine) as session:
        issued = session.scalar(
            select(func.count()).select_from(Certificate)
            .where(Certificate.case_id == case_id)
        )
        refused = session.scalar(
            select(func.count()).select_from(CaseCertificateNonissuanceDecision)
            .where(CaseCertificateNonissuanceDecision.case_id == case_id)
        )
        assert issued + refused == 1
        # Match audit IDs to exactly this Case's legal decision, not
        # other synthetic cases in the module's disposable schema.
        case_issue_ids = session.scalars(select(Certificate.id).where(Certificate.case_id == case_id)).all()
        case_refuse_ids = session.scalars(
            select(CaseCertificateNonissuanceDecision.id)
            .where(CaseCertificateNonissuanceDecision.case_id == case_id)
        ).all()
        assert session.scalar(
            select(func.count()).select_from(AuditEvent)
            .where(AuditEvent.action == "certificate.issue", AuditEvent.entity_id.in_(case_issue_ids))
        ) == issued
        assert session.scalar(
            select(func.count()).select_from(AuditEvent)
            .where(AuditEvent.action == "case_certificate_nonissuance_decision.record", AuditEvent.entity_id.in_(case_refuse_ids))
        ) == refused


def test_nonissuance_refuses_pending_same_case_decision_before_autoflush(pg_engine):
    """Duplicate refusal intent in one Session must not flush its first draft."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as setup:
        case = setup.get(Case, case_id)
        case.state = CaseState.AWAITING_CERTIFICATE_DECISION
        setup.add(InspectionOutcome(
            case_id=case_id, final_evaluation="Synthetic final evaluation",
        ))
        setup.commit()
    with Session(pg_engine) as session:
        version = session.get(Case, case_id).row_version
        actor_id = session.scalar(
            select(AuditEvent.actor_user_id)
            .where(AuditEvent.actor_user_id.is_not(None))
            .limit(1)
        )
        assert actor_id is not None
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CaseCertificateNonissuanceDecision(
            case_id=case_id, decided_on=DAY,
            decision_reference="PENDING-REFUSAL-DRAFT",
            explanation="Unsubmitted legal decision",
            recorded_by_user_id=actor_id,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Second non-issuance operation flushed a first draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.record_case_nonissuance_decision(
                    session, case_id=case_id, expected_case_version=version,
                    decided_on=DAY, decision_reference="SECOND-REFUSAL-INTENT",
                    explanation="Second legal decision intent",
                    reason="synthetic duplicate draft", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            assert pending.decision_reference == "PENDING-REFUSAL-DRAFT"
            with session.no_autoflush:
                assert SERVICE.get_case_nonissuance_decision(
                    session, case_id=case_id,
                )["decision"] is None
                assert session.scalar(
                    select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                    .where(CaseCertificateNonissuanceDecision.case_id == case_id)
                ) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["create", "complete"])
def test_approval_mutation_refuses_pending_nonissuance_without_autoflush(pg_engine, operation):
    """PCT creation/completion must not persist a separate unsigned legal refusal."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    existing = approval(pg_engine, case_id, "PCT") if operation == "complete" else None
    with Session(pg_engine) as session:
        actor_id = session.scalar(
            select(AuditEvent.actor_user_id)
            .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
        )
        assert actor_id is not None
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        approvals_before = session.scalar(
            select(func.count()).select_from(InspectionApprovalSubmission)
            .where(InspectionApprovalSubmission.case_id == case_id)
        )
        pending = CaseCertificateNonissuanceDecision(
            case_id=case_id, decided_on=DAY,
            decision_reference="UNSAVED-PCT-LEGAL-REFUSAL",
            explanation="Separate operator draft not approved for recording",
            recorded_by_user_id=actor_id,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("PCT mutation autoflushed a separate legal refusal draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_approval_submission(
                        session, case_id=case_id, stage="PCT",
                        reference="SYNTH-PCT-REFUSAL", submitted_on=DAY,
                        submitted_time=None, pct_submission_id=None,
                        reason="pending refusal admission", user=USER,
                    )
                else:
                    SERVICE.complete_approval_submission(
                        session, approval_submission_id=existing["approval_submission_id"],
                        expected_version=existing["row_version"],
                        completed_on=DAY, completed_time=None,
                        reason="pending refusal admission", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            assert pending.decision_reference == "UNSAVED-PCT-LEGAL-REFUSAL"
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                    .where(CaseCertificateNonissuanceDecision.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == approvals_before
                if existing is not None:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.completed_on)
                        .where(InspectionApprovalSubmission.id == existing["approval_submission_id"])
                    ) is None
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_concurrent_final_evaluation_commit_fences_later_capa_creation(pg_engine):
    """Two transactions: a finalized outcome must not admit a new CAPA round.

    The first writer holds the canonical Case lock until the other writer
    starts its operation. The second must revalidate the committed final
    evaluation after acquiring that lock, not rely only on Case state.
    No sleep, implicit retry, or shared SQLAlchemy Session is used.
    """
    from threading import Event

    case_id, _site_id = seed(pg_engine)
    write(
        pg_engine, SERVICE.upsert_inspection_outcome,
        case_id=case_id, inspected_on=DAY, inspected_to_on=DAY,
        decision_reference=None, bbkt_reference=None,
        outcome_result="Synthetic inspection complete", reason=None,
    )
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as lookup:
        outcome_id, version = lookup.execute(
            select(InspectionOutcome.id, InspectionOutcome.row_version)
            .where(InspectionOutcome.case_id == case_id)
        ).one()
        audit_before = lookup.scalar(select(func.count()).select_from(AuditEvent))

    first_flushed = Event()
    second_started = Event()

    def final_writer():
        with Session(pg_engine) as session:
            try:
                SERVICE.finalize_inspection_outcome(
                    session, case_id=case_id, expected_version=version,
                    final_evaluation="Final evaluation explicitly committed",
                    reason="independent transaction", user=USER,
                )
                session.flush()
                first_flushed.set()
                assert second_started.wait(20), "Second independent writer did not start"
                session.commit()
                return "finalized"
            finally:
                first_flushed.set()

    def capa_writer():
        assert first_flushed.wait(20), "First independent writer did not flush"
        with Session(pg_engine) as session:
            second_started.set()
            try:
                SERVICE.create_capa_cycle(
                    session, case_id=case_id, requested_on=DAY,
                    incoming_reference="CONCURRENT-AFTER-FINAL",
                    notes="should be rejected", reason="separate request",
                    user=USER,
                )
                session.commit()
                return "incorrectly_created"
            except HTTPException as exc:
                session.rollback()
                return ("rejected", exc.status_code, str(exc.detail))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(final_writer)
        second = pool.submit(capa_writer)
        assert first.result(timeout=40) == "finalized"
        outcome = second.result(timeout=40)

    assert outcome[0:2] == ("rejected", 409)
    assert "final" in outcome[2].lower()
    with Session(pg_engine) as session:
        assert session.scalar(
            select(InspectionOutcome.final_evaluation)
            .where(InspectionOutcome.id == outcome_id)
        ) == "Final evaluation explicitly committed"
        assert session.scalar(
            select(func.count()).select_from(CapaCycle)
            .where(CapaCycle.case_id == case_id)
        ) == 0
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before + 1


@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_capa_creation_refuses_uncommitted_inspection_outcome_draft(pg_engine, draft_mode):
    """A separate outcome draft must not be persisted by CAPA creation."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    if draft_mode == "dirty":
        write(
            pg_engine, SERVICE.upsert_inspection_outcome,
            case_id=case_id, inspected_on=DAY, inspected_to_on=DAY,
            decision_reference=None, bbkt_reference=None,
            outcome_result="Committed observation", reason=None,
        )

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        outcome_before = session.scalar(
            select(func.count()).select_from(InspectionOutcome)
            .where(InspectionOutcome.case_id == case_id)
        )
        if draft_mode == "new":
            pending = InspectionOutcome(
                case_id=case_id, outcome_result="Unsaved draft",
                final_evaluation="Unapproved final evaluation",
            )
            session.add(pending)
        else:
            pending = session.scalars(
                select(InspectionOutcome)
                .where(InspectionOutcome.case_id == case_id)
            ).one()
            pending.final_evaluation = "Unapproved final evaluation"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA creation autoflushed an unrelated inspection outcome draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.create_capa_cycle(
                    session, case_id=case_id, requested_on=DAY,
                    incoming_reference="UNSENT-OUTCOME-CAPA",
                    notes="separate mutation", reason=None, user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending.final_evaluation == "Unapproved final evaluation"
            if draft_mode == "new":
                assert pending in session.new
            else:
                assert pending in session.dirty
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(func.count()).select_from(InspectionOutcome)
                    .where(InspectionOutcome.case_id == case_id)
                ) == outcome_before
                assert session.scalar(
                    select(InspectionOutcome.final_evaluation)
                    .where(InspectionOutcome.case_id == case_id)
                ) is None
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["update", "submit", "assess"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_capa_mutation_refuses_pending_inspection_outcome_draft(pg_engine, operation, draft_mode):
    """CAPA mutation cannot flush a different, unsubmitted outcome intent."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id)
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="synthetic submission", reason=None,
        )
    if draft_mode == "dirty":
        write(
            pg_engine, SERVICE.upsert_inspection_outcome,
            case_id=case_id, inspected_on=DAY, inspected_to_on=DAY,
            decision_reference=None, bbkt_reference=None,
            outcome_result="Committed inspection observation", reason=None,
        )
    with Session(pg_engine) as session:
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if draft_mode == "new":
            pending = InspectionOutcome(
                case_id=case_id,
                outcome_result="Unsubmitted outcome draft",
                final_evaluation="Unsubmitted evaluation",
            )
            session.add(pending)
        else:
            pending = session.scalars(
                select(InspectionOutcome).where(InspectionOutcome.case_id == case_id)
            ).one()
            pending.final_evaluation = "Unsubmitted evaluation"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed a separate inspection outcome draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="NEW-CAPA-REFERENCE",
                        notes="synthetic edit", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], submitted_on=DAY,
                        notes="synthetic submit", reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], assessed_on=DAY,
                        assessor_name=None, result="accepted", notes="synthetic assess",
                        reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending.final_evaluation == "Unsubmitted evaluation"
            if draft_mode == "new":
                assert pending in session.new
            else:
                assert pending in session.dirty
            with session.no_autoflush:
                assert session.scalar(
                    select(InspectionOutcome.final_evaluation)
                    .where(InspectionOutcome.case_id == case_id)
                ) is None
                assert session.scalar(
                    select(CapaCycle.status).where(CapaCycle.id == target["capa_cycle_id"])
                ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["update", "submit", "assess"])
def test_capa_mutation_refuses_pending_nonissuance_decision(pg_engine, operation):
    """An unsubmitted legal refusal is not a side effect of CAPA mutation."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id)
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="synthetic submission", reason=None,
        )
    with Session(pg_engine) as session:
        actor_id = session.scalar(
            select(AuditEvent.actor_user_id)
            .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
        )
        assert actor_id is not None
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CaseCertificateNonissuanceDecision(
            case_id=case_id, decided_on=DAY,
            decision_reference="UNSUBMITTED-REFUSAL-DURING-CAPA",
            explanation="Separate legal intent not yet approved",
            recorded_by_user_id=actor_id,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed a separate legal refusal")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], requested_on=DAY,
                        incoming_reference="UPDATED-CAPA", notes="updated",
                        reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], submitted_on=DAY,
                        notes="submitted", reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], assessed_on=DAY,
                        assessor_name=None, result="accepted",
                        notes="assessed", reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                    .where(CaseCertificateNonissuanceDecision.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(CapaCycle.status).where(CapaCycle.id == target["capa_cycle_id"])
                ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["update", "submit", "assess"])
def test_capa_mutation_refuses_pending_certificate_draft(pg_engine, operation):
    """CAPA action must not flush an independent certificate candidate intent."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id)
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"], submitted_on=DAY,
            notes="synthetic submission", reason=None,
        )
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = Certificate(
            case_id=case_id, site_id=site_id, certificate_type="GMP",
            issuance_basis="inspection_case", latest_flag=False,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed a certificate draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="CAPA-CERT-TEST",
                        notes="updated", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        submitted_on=DAY, notes="submitted",
                        reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        assessed_on=DAY, assessor_name=None, result="accepted",
                        notes="assessed", reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(Certificate)
                    .where(Certificate.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(CapaCycle.status).where(CapaCycle.id == target["capa_cycle_id"])
                ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("stage", ["PCT", "CT"])
@pytest.mark.parametrize("operation", ["create", "complete"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_approval_mutation_refuses_pending_inspection_outcome(pg_engine, stage, operation, draft_mode):
    """PCT/CT cannot accidentally persist an unsubmitted inspection outcome."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    parent = None
    if stage == "CT":
        parent = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    existing = approval(
        pg_engine, case_id, stage,
        parent["approval_submission_id"] if parent else None,
    ) if operation == "complete" else None
    if draft_mode == "dirty":
        write(
            pg_engine, SERVICE.upsert_inspection_outcome,
            case_id=case_id, inspected_on=DAY, inspected_to_on=DAY,
            decision_reference=None, bbkt_reference=None,
            outcome_result="Committed inspection observation", reason=None,
        )
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        approval_before = session.scalar(
            select(func.count()).select_from(InspectionApprovalSubmission)
            .where(InspectionApprovalSubmission.case_id == case_id)
        )
        if draft_mode == "new":
            pending = InspectionOutcome(
                case_id=case_id,
                outcome_result="Unsubmitted inspection outcome",
                final_evaluation="Unsubmitted final evaluation",
            )
            session.add(pending)
        else:
            pending = session.scalars(
                select(InspectionOutcome).where(InspectionOutcome.case_id == case_id)
            ).one()
            pending.final_evaluation = "Unsubmitted final evaluation"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("PCT/CT mutation autoflushed a separate inspection outcome")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_approval_submission(
                        session, case_id=case_id, stage=stage,
                        reference=f"SYNTH-{stage}-OUTCOME-DRAFT",
                        submitted_on=DAY, submitted_time=None,
                        pct_submission_id=parent["approval_submission_id"] if parent else None,
                        reason="synthetic draft guard", user=USER,
                    )
                else:
                    SERVICE.complete_approval_submission(
                        session, approval_submission_id=existing["approval_submission_id"],
                        expected_version=existing["row_version"],
                        completed_on=DAY, completed_time=None,
                        reason="synthetic draft guard", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending.final_evaluation == "Unsubmitted final evaluation"
            if draft_mode == "new":
                assert pending in session.new
            else:
                assert pending in session.dirty
            with session.no_autoflush:
                assert session.scalar(
                    select(InspectionOutcome.final_evaluation)
                    .where(InspectionOutcome.case_id == case_id)
                ) is None
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == approval_before
                if existing is not None:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.completed_on)
                        .where(InspectionApprovalSubmission.id == existing["approval_submission_id"])
                    ) is None
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("stage", ["PCT", "CT"])
@pytest.mark.parametrize("operation", ["create", "complete"])
def test_approval_mutation_refuses_pending_certificate_draft(pg_engine, stage, operation):
    """PCT/CT cannot issue a staged certificate as an unrelated flush side effect."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    parent = complete(pg_engine, approval(pg_engine, case_id, "PCT")) if stage == "CT" else None
    existing = approval(
        pg_engine, case_id, stage,
        parent["approval_submission_id"] if parent else None,
    ) if operation == "complete" else None
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        approval_before = session.scalar(
            select(func.count()).select_from(InspectionApprovalSubmission)
            .where(InspectionApprovalSubmission.case_id == case_id)
        )
        pending = Certificate(
            case_id=case_id, site_id=site_id,
            certificate_type="GMP", issuance_basis="inspection_case",
            latest_flag=False,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("PCT/CT mutation autoflushed a separate Certificate draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_approval_submission(
                        session, case_id=case_id, stage=stage,
                        reference=f"SYNTH-{stage}-PENDING-CERT",
                        submitted_on=DAY, submitted_time=None,
                        pct_submission_id=parent["approval_submission_id"] if parent else None,
                        reason="synthetic pending Certificate guard", user=USER,
                    )
                else:
                    SERVICE.complete_approval_submission(
                        session, approval_submission_id=existing["approval_submission_id"],
                        expected_version=existing["row_version"],
                        completed_on=DAY, completed_time=None,
                        reason="synthetic pending Certificate guard", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(Certificate)
                    .where(Certificate.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == approval_before
                if existing is not None:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.completed_on)
                        .where(InspectionApprovalSubmission.id == existing["approval_submission_id"])
                    ) is None
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("stage", ["PCT", "CT"])
@pytest.mark.parametrize("operation", ["update", "submit", "assess"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_capa_mutation_refuses_unsubmitted_approval_draft(pg_engine, stage, operation, draft_mode):
    """CAPA mutation cannot flush or overwrite a separate same-Case PCT/CT intent."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    cycle = create_cycle(pg_engine, case_id)
    if operation == "assess":
        cycle = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=cycle["capa_cycle_id"],
            expected_version=cycle["row_version"],
            submitted_on=DAY, notes="received", reason=None,
        )
    parent = complete(pg_engine, approval(pg_engine, case_id, "PCT")) if stage == "CT" else None
    saved = approval(
        pg_engine, case_id, stage,
        parent["approval_submission_id"] if parent else None,
    ) if draft_mode == "dirty" else None
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        approval_before = session.scalar(
            select(func.count()).select_from(InspectionApprovalSubmission)
            .where(InspectionApprovalSubmission.case_id == case_id)
        )
        if draft_mode == "new":
            pending = InspectionApprovalSubmission(
                case_id=case_id, stage=stage, round_no=1,
                reference="UNSUBMITTED-APPROVAL-INTENT",
                submitted_on=DAY,
                pct_submission_id=parent["approval_submission_id"] if parent else None,
            )
            session.add(pending)
        else:
            pending = session.get(
                InspectionApprovalSubmission, saved["approval_submission_id"]
            )
            pending.reference = "UNSUBMITTED-APPROVAL-EDIT"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed an independent PCT/CT draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=cycle["capa_cycle_id"],
                        expected_version=cycle["row_version"], requested_on=DAY,
                        incoming_reference="CAPA-EDIT", notes="edited",
                        reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=cycle["capa_cycle_id"],
                        expected_version=cycle["row_version"],
                        submitted_on=DAY, notes="received",
                        reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=cycle["capa_cycle_id"],
                        expected_version=cycle["row_version"], assessed_on=DAY,
                        assessor_name=None, result="accepted", notes="assessed",
                        reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_mode == "new":
                assert pending in session.new
            else:
                assert pending in session.dirty
                assert pending.reference == "UNSUBMITTED-APPROVAL-EDIT"
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == approval_before
                if saved is not None:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.reference).where(
                            InspectionApprovalSubmission.id == saved["approval_submission_id"]
                        )
                    ) == saved["reference"]
                assert session.scalar(
                    select(CapaCycle.status).where(
                        CapaCycle.id == cycle["capa_cycle_id"]
                    )
                ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("stage", ["PCT", "CT"])
@pytest.mark.parametrize("first_writer", ["capa_assess", "approval_complete"])
def test_independent_capa_assessment_and_approval_completion_serialize(pg_engine, stage, first_writer):
    """Two independent PostgreSQL writers serialize on Case and preserve both audits."""
    from threading import Event

    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    cycle = create_cycle(pg_engine, case_id)
    cycle = write(
        pg_engine, SERVICE.submit_capa_cycle,
        capa_cycle_id=cycle["capa_cycle_id"],
        expected_version=cycle["row_version"],
        submitted_on=DAY, notes="synthetic submission", reason=None,
    )
    parent = complete(pg_engine, approval(pg_engine, case_id, "PCT")) if stage == "CT" else None
    submission = approval(
        pg_engine, case_id, stage,
        parent["approval_submission_id"] if parent else None,
    )
    with Session(pg_engine) as lookup:
        audit_before = lookup.scalar(select(func.count()).select_from(AuditEvent))
    first_flushed, second_started = Event(), Event()

    def first():
        with Session(pg_engine) as session:
            if first_writer == "capa_assess":
                SERVICE.assess_capa_cycle(
                    session, capa_cycle_id=cycle["capa_cycle_id"],
                    expected_version=cycle["row_version"], assessed_on=DAY,
                    assessor_name=None, result="accepted", notes="first assess",
                    reason="concurrent assess", user=USER,
                )
            else:
                SERVICE.complete_approval_submission(
                    session, approval_submission_id=submission["approval_submission_id"],
                    expected_version=submission["row_version"],
                    completed_on=DAY, completed_time=None,
                    reason="concurrent completion", user=USER,
                )
            session.flush()
            first_flushed.set()
            assert second_started.wait(20), "Second independent writer did not start"
            session.commit()
            return first_writer

    def second():
        assert first_flushed.wait(20), "First independent writer did not flush"
        second_started.set()
        other = "approval_complete" if first_writer == "capa_assess" else "capa_assess"
        with Session(pg_engine) as session:
            if other == "capa_assess":
                SERVICE.assess_capa_cycle(
                    session, capa_cycle_id=cycle["capa_cycle_id"],
                    expected_version=cycle["row_version"], assessed_on=DAY,
                    assessor_name=None, result="accepted", notes="second assess",
                    reason="concurrent assess", user=USER,
                )
            else:
                SERVICE.complete_approval_submission(
                    session, approval_submission_id=submission["approval_submission_id"],
                    expected_version=submission["row_version"], completed_on=DAY,
                    completed_time=None, reason="concurrent completion", user=USER,
                )
            session.commit()
            return other

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(first)
        b = pool.submit(second)
        assert a.result(timeout=40) == first_writer
        assert b.result(timeout=40) != first_writer
    with Session(pg_engine) as session:
        assert session.scalar(
            select(CapaCycle.status).where(CapaCycle.id == cycle["capa_cycle_id"])
        ) == "accepted"
        assert session.scalar(
            select(InspectionApprovalSubmission.completed_on).where(
                InspectionApprovalSubmission.id == submission["approval_submission_id"]
            )
        ) == DAY
        assert session.scalar(
            select(func.count()).select_from(AuditEvent)
            .where(
                AuditEvent.entity_id == cycle["capa_cycle_id"],
                AuditEvent.action == "capa_cycle.assess",
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(AuditEvent)
            .where(
                AuditEvent.entity_id == submission["approval_submission_id"],
                AuditEvent.action == "inspection_approval_submission.complete",
            )
        ) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before + 2


@pytest.mark.parametrize("stage", ["PCT", "CT"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_capa_creation_refuses_unsubmitted_approval_draft(pg_engine, stage, draft_mode):
    """A new CAPA round must not persist a staged PCT/CT intent."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    parent = complete(pg_engine, approval(pg_engine, case_id, "PCT")) if stage == "CT" else None
    existing = approval(
        pg_engine, case_id, stage,
        parent["approval_submission_id"] if parent else None,
    ) if draft_mode == "dirty" else None
    with Session(pg_engine) as session:
        case_version = session.get(Case, case_id).row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        approval_before = session.scalar(
            select(func.count()).select_from(InspectionApprovalSubmission)
            .where(InspectionApprovalSubmission.case_id == case_id)
        )
        if draft_mode == "new":
            pending = InspectionApprovalSubmission(
                case_id=case_id, stage=stage, round_no=1,
                reference="UNSUBMITTED-APPROVAL-CAPA-CREATE",
                submitted_on=DAY,
                pct_submission_id=parent["approval_submission_id"] if parent else None,
            )
            session.add(pending)
        else:
            pending = session.get(
                InspectionApprovalSubmission, existing["approval_submission_id"]
            )
            pending.reference = "UNSUBMITTED-APPROVAL-EDIT-BEFORE-CAPA"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA creation autoflushed a staged PCT/CT intent")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.create_capa_cycle(
                    session, case_id=case_id, expected_case_version=case_version,
                    requested_on=DAY, incoming_reference="CAPA-CREATE-REF",
                    notes="new CAPA", reason="independent intent", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_mode == "new":
                assert pending in session.new
            else:
                assert pending in session.dirty
                assert pending.reference == "UNSUBMITTED-APPROVAL-EDIT-BEFORE-CAPA"
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == approval_before
                if existing is not None:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.reference).where(
                            InspectionApprovalSubmission.id == existing["approval_submission_id"]
                        )
                    ) == existing["reference"]
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("intent", ["legal_refusal", "certificate"])
@pytest.mark.parametrize("prior_round", ["none", "rejected"])
def test_capa_creation_refuses_pending_legal_intent(pg_engine, intent, prior_round):
    """CAPA create cannot commit an unsubmitted legal decision or certificate."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    if prior_round == "rejected":
        assess_cycle(pg_engine, create_cycle(pg_engine, case_id), "rejected")
    with Session(pg_engine) as session:
        case_version = session.get(Case, case_id).row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        cycles_before = session.scalar(
            select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
        )
        if intent == "legal_refusal":
            actor_id = session.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            assert actor_id is not None
            pending = CaseCertificateNonissuanceDecision(
                case_id=case_id, decided_on=DAY,
                decision_reference="UNSUBMITTED-LEGAL-REFUSAL-CAPA-CREATE",
                explanation="A separate unapproved refusal intent",
                recorded_by_user_id=actor_id,
            )
            model = CaseCertificateNonissuanceDecision
        else:
            pending = Certificate(
                case_id=case_id, site_id=site_id, certificate_type="GMP",
                issuance_basis="inspection_case", latest_flag=False,
            )
            model = Certificate
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA creation autoflushed a separate legal intent")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.create_capa_cycle(
                    session, case_id=case_id, expected_case_version=case_version,
                    requested_on=DAY, incoming_reference="ANOTHER-CAPA-ROUND",
                    notes="new CAPA independent of legal decision", reason=None, user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(model).where(model.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == cycles_before
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("intent", ["legal_refusal", "certificate"])
@pytest.mark.parametrize("operation", ["create", "update", "submit", "assess"])
def test_capa_mutation_refuses_dirty_legal_intent(pg_engine, intent, operation):
    """CAPA cannot persist an unsubmitted edit to an independent legal fact."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id) if operation != "create" else None
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="submitted for assessment", reason=None,
        )
    with Session(pg_engine) as setup:
        if intent == "legal_refusal":
            actor_id = setup.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            assert actor_id is not None
            record = CaseCertificateNonissuanceDecision(
                case_id=case_id, decided_on=DAY,
                decision_reference="COMMITTED-LEGAL-REFUSAL",
                explanation="Original legally recorded explanation",
                recorded_by_user_id=actor_id,
            )
            column = CaseCertificateNonissuanceDecision.explanation
            original = "Original legally recorded explanation"
            modified = "Unsubmitted modified refusal explanation"
        else:
            record = Certificate(
                case_id=case_id, site_id=site_id, certificate_type="GMP",
                issuance_basis="inspection_case", latest_flag=False,
            )
            column = Certificate.latest_flag
            original = False
            modified = True
        setup.add(record)
        setup.commit()
        record_id = record.id
    with Session(pg_engine) as session:
        case_version = session.get(Case, case_id).row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        cycles_before = session.scalar(
            select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
        )
        cached = session.get(type(record), record_id)
        if intent == "legal_refusal":
            cached.explanation = modified
        else:
            cached.latest_flag = modified
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed an unsubmitted legal edit")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_capa_cycle(
                        session, case_id=case_id, expected_case_version=case_version,
                        requested_on=DAY, incoming_reference="NEW-CAPA",
                        notes="not authorized to save legal edits", reason=None, user=USER,
                    )
                elif operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="UPDATED-CAPA",
                        notes="updated", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        submitted_on=DAY, notes="submitted", reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], assessed_on=DAY,
                        assessor_name=None, result="accepted", notes="assessed",
                        reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert cached in session.dirty
            with session.no_autoflush:
                assert session.scalar(
                    select(column).where(type(record).id == record_id)
                ) == original
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == cycles_before
                if target is not None:
                    assert session.scalar(
                        select(CapaCycle.status).where(CapaCycle.id == target["capa_cycle_id"])
                    ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["create", "update", "submit", "assess"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_capa_mutation_refuses_pending_certificate_version(pg_engine, operation, draft_mode):
    """A CAPA transaction may not write an unrelated same-Case GCN version draft."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id) if operation != "create" else None
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="ready for assessment", reason=None,
        )
    with Session(pg_engine) as setup:
        certificate = Certificate(
            case_id=case_id, site_id=site_id, certificate_type="GMP",
            issuance_basis="inspection_case", latest_flag=False,
        )
        setup.add(certificate)
        setup.flush()
        certificate_id = certificate.id
        if draft_mode == "dirty":
            version = CertificateVersion(
                certificate_id=certificate_id, version_no=1,
                certificate_number="GCN-COMMITTED-ORIGINAL",
                lifecycle_state="DRAFT", is_latest_version=False,
            )
            setup.add(version)
            setup.flush()
            version_id = version.id
        setup.commit()
    with Session(pg_engine) as session:
        case_version = session.get(Case, case_id).row_version
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        cycles_before = session.scalar(
            select(func.count()).select_from(CapaCycle)
            .where(CapaCycle.case_id == case_id)
        )
        if draft_mode == "new":
            staged = CertificateVersion(
                certificate_id=certificate_id, version_no=1,
                certificate_number="GCN-UNSUBMITTED-NEW",
                lifecycle_state="DRAFT", is_latest_version=False,
            )
            session.add(staged)
        else:
            staged = session.get(CertificateVersion, version_id)
            staged.certificate_number = "GCN-UNSUBMITTED-EDIT"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed a separate CertificateVersion draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_capa_cycle(
                        session, case_id=case_id, expected_case_version=case_version,
                        requested_on=DAY, incoming_reference="CAPA-VERSION",
                        notes="independent CAPA", reason=None, user=USER,
                    )
                elif operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="CAPA-VERSION-EDIT",
                        notes="updated", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        submitted_on=DAY, notes="submitted", reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], assessed_on=DAY,
                        assessor_name=None, result="accepted", notes="assessed",
                        reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_mode == "new":
                assert staged in session.new
            else:
                assert staged in session.dirty
                assert staged.certificate_number == "GCN-UNSUBMITTED-EDIT"
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CertificateVersion)
                    .where(CertificateVersion.certificate_id == certificate_id)
                ) == (1 if draft_mode == "dirty" else 0)
                if draft_mode == "dirty":
                    assert session.scalar(
                        select(CertificateVersion.certificate_number)
                        .where(CertificateVersion.id == version_id)
                    ) == "GCN-COMMITTED-ORIGINAL"
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == cycles_before
                if target is not None:
                    assert session.scalar(
                        select(CapaCycle.status)
                        .where(CapaCycle.id == target["capa_cycle_id"])
                    ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["create", "update", "submit", "assess"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_capa_mutation_refuses_pending_certificate_scope(pg_engine, operation, draft_mode):
    """A CAPA flush cannot insert or edit a different legal GCN version scope."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target = create_cycle(pg_engine, case_id) if operation != "create" else None
    if operation == "assess":
        target = write(
            pg_engine, SERVICE.submit_capa_cycle,
            capa_cycle_id=target["capa_cycle_id"],
            expected_version=target["row_version"],
            submitted_on=DAY, notes="submitted for assessment", reason=None,
        )
    with Session(pg_engine) as setup:
        certificate = Certificate(
            case_id=case_id, site_id=site_id, certificate_type="GMP",
            issuance_basis="inspection_case", latest_flag=False,
        )
        setup.add(certificate)
        setup.flush()
        version = CertificateVersion(
            certificate_id=certificate.id, version_no=1,
            certificate_number="GCN-COMMITTED-ORIGINAL",
            lifecycle_state="DRAFT", is_latest_version=False,
        )
        setup.add(version)
        setup.flush()
        version_id = version.id
        if draft_mode == "dirty":
            scope = CertificateScope(
                certificate_version_id=version_id, scope_key="SCOPE-A",
                scope_text="Original approved source text",
                language_code="vi", sort_order=1,
            )
            setup.add(scope)
            setup.flush()
            scope_id = scope.id
        setup.commit()
    with Session(pg_engine) as session:
        case_version = session.get(Case, case_id).row_version
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        cycles_before = session.scalar(
            select(func.count()).select_from(CapaCycle)
            .where(CapaCycle.case_id == case_id)
        )
        if draft_mode == "new":
            staged = CertificateScope(
                certificate_version_id=version_id, scope_key="SCOPE-NEW",
                scope_text="Unsubmitted scope", language_code="vi", sort_order=1,
            )
            session.add(staged)
        else:
            staged = session.get(CertificateScope, scope_id)
            staged.scope_text = "Unsubmitted changed certificate scope"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA mutation autoflushed separate CertificateScope content")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "create":
                    SERVICE.create_capa_cycle(
                        session, case_id=case_id, expected_case_version=case_version,
                        requested_on=DAY, incoming_reference="CAPA-SCOPE",
                        notes="independent CAPA", reason=None, user=USER,
                    )
                elif operation == "update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        requested_on=DAY, incoming_reference="CAPA-SCOPE-EDIT",
                        notes="updated", reason=None, user=USER,
                    )
                elif operation == "submit":
                    SERVICE.submit_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"],
                        submitted_on=DAY, notes="submitted", reason=None, user=USER,
                    )
                else:
                    SERVICE.assess_capa_cycle(
                        session, capa_cycle_id=target["capa_cycle_id"],
                        expected_version=target["row_version"], assessed_on=DAY,
                        assessor_name=None, result="accepted", notes="assessed",
                        reason=None, user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_mode == "new":
                assert staged in session.new
            else:
                assert staged in session.dirty
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CertificateScope)
                    .where(CertificateScope.certificate_version_id == version_id)
                ) == (1 if draft_mode == "dirty" else 0)
                if draft_mode == "dirty":
                    assert session.scalar(
                        select(CertificateScope.scope_text).where(CertificateScope.id == scope_id)
                    ) == "Original approved source text"
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == cycles_before
                if target is not None:
                    assert session.scalar(
                        select(CapaCycle.status).where(CapaCycle.id == target["capa_cycle_id"])
                    ) == ("submitted" if operation == "assess" else "requested")
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["issue", "edit_version"])
@pytest.mark.parametrize("stage", ["PCT", "CT"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty"])
def test_certificate_mutation_refuses_pending_approval_round(
    pg_engine, operation, stage, draft_mode,
):
    """GCN issuance/edit must not persist an independent PCT/CT operator draft."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    pct = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    ct = complete(pg_engine, approval(pg_engine, case_id, "CT", pct["approval_submission_id"]))
    candidate = issue(pg_engine, case_id, site_id) if operation == "edit_version" else None
    existing = pct if stage == "PCT" else ct

    with Session(pg_engine) as session:
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        certificates_before = session.scalar(
            select(func.count()).select_from(Certificate)
            .where(Certificate.case_id == case_id)
        )
        if draft_mode == "new":
            pending = InspectionApprovalSubmission(
                case_id=case_id, stage=stage, round_no=2,
                reference="UNSUBMITTED-APPROVAL-DURING-GCN",
                submitted_on=DAY,
                pct_submission_id=pct["approval_submission_id"] if stage == "CT" else None,
            )
            session.add(pending)
        else:
            pending = session.get(
                InspectionApprovalSubmission, existing["approval_submission_id"]
            )
            pending.reference = "UNSUBMITTED-PCT-CT-EDIT-DURING-GCN"
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("GCN mutation autoflushed an unsubmitted approval draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "issue":
                    SERVICE.issue_certificate(
                        session, site_id=site_id, case_id=case_id,
                        certificate_type="GMP", issuance_basis="inspection_case",
                        certificate_number="UNRELATED-GCN-ISSUE", issue_date=DAY,
                        expiry_date=date(2027, 10, 1),
                        scopes=[], reason="synthetic approval draft guard", user=USER,
                    )
                else:
                    SERVICE.upsert_certificate_latest_version(
                        session, certificate_id=candidate["certificate_id"],
                        expected_version=candidate["row_version"],
                        certificate_number="UNRELATED-GCN-VERSION-EDIT",
                        issue_date=DAY, expiry_date=date(2027, 10, 1),
                        scopes=[], reason="synthetic approval draft guard", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_mode == "new":
                assert pending in session.new
            else:
                assert pending in session.dirty
                assert pending.reference == "UNSUBMITTED-PCT-CT-EDIT-DURING-GCN"
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(Certificate)
                    .where(Certificate.case_id == case_id)
                ) == certificates_before
                assert session.scalar(
                    select(func.count()).select_from(InspectionApprovalSubmission)
                    .where(InspectionApprovalSubmission.case_id == case_id)
                ) == 2
                if draft_mode == "dirty":
                    assert session.scalar(
                        select(InspectionApprovalSubmission.reference).where(
                            InspectionApprovalSubmission.id == existing["approval_submission_id"]
                        )
                    ) == existing["reference"]
                if candidate is not None:
                    assert session.scalar(
                        select(CertificateVersion.certificate_number).where(
                            CertificateVersion.id == candidate["latest_version_id"]
                        )
                    ) == candidate["certificate_number"]
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["issue", "edit_version"])
@pytest.mark.parametrize("draft_mode", ["new", "dirty", "deleted"])
def test_certificate_mutation_refuses_pending_capa_draft(
    pg_engine, operation, draft_mode,
):
    """A GCN mutation cannot flush a second CAPA round, local edit or deletion."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    cycle = create_cycle(pg_engine, case_id)
    assessed = assess_cycle(pg_engine, cycle, "accepted")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    pct = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    complete(pg_engine, approval(pg_engine, case_id, "CT", pct["approval_submission_id"]))
    candidate = issue(pg_engine, case_id, site_id) if operation == "edit_version" else None
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        certificates_before = session.scalar(
            select(func.count()).select_from(Certificate)
            .where(Certificate.case_id == case_id)
        )
        rounds_before = session.scalar(
            select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
        )
        if draft_mode == "new":
            pending = CapaCycle(
                case_id=case_id, round_no=2,
                requested_on=DAY, incoming_reference="UNSUBMITTED-CAPA-GCN",
                notes="second round is not yet requested",
            )
            session.add(pending)
        else:
            pending = session.get(CapaCycle, assessed["capa_cycle_id"])
            if draft_mode == "dirty":
                pending.notes = "UNSUBMITTED-CAPA-EDIT-DURING-GCN"
            else:
                session.delete(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("GCN mutation autoflushed a separate CAPA draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "issue":
                    SERVICE.issue_certificate(
                        session, site_id=site_id, case_id=case_id,
                        certificate_type="GMP", issuance_basis="inspection_case",
                        certificate_number="GCN-DURING-CAPA-DRAFT",
                        issue_date=DAY, expiry_date=date(2027, 10, 1),
                        scopes=[], reason="synthetic CAPA draft guard", user=USER,
                    )
                else:
                    SERVICE.upsert_certificate_latest_version(
                        session, certificate_id=candidate["certificate_id"],
                        expected_version=candidate["row_version"],
                        certificate_number="EDIT-DURING-CAPA-DRAFT",
                        issue_date=DAY, expiry_date=date(2027, 10, 1),
                        scopes=[], reason="synthetic CAPA draft guard", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_mode == "new":
                assert pending in session.new
            elif draft_mode == "dirty":
                assert pending in session.dirty
                assert pending.notes == "UNSUBMITTED-CAPA-EDIT-DURING-GCN"
            else:
                assert pending in session.deleted
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle).where(CapaCycle.case_id == case_id)
                ) == rounds_before
                assert session.scalar(
                    select(CapaCycle.status).where(CapaCycle.id == assessed["capa_cycle_id"])
                ) == "accepted"
                assert session.scalar(
                    select(func.count()).select_from(Certificate)
                    .where(Certificate.case_id == case_id)
                ) == certificates_before
                if candidate is not None:
                    assert session.scalar(
                        select(CertificateVersion.certificate_number).where(
                            CertificateVersion.id == candidate["latest_version_id"]
                        )
                    ) == candidate["certificate_number"]
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_certificate_version_edit_refuses_pending_nonissuance_before_autoflush(pg_engine):
    """Editing a certificate version must not commit an independent legal refusal."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    pct = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    complete(pg_engine, approval(pg_engine, case_id, "CT", pct["approval_submission_id"]))
    candidate = issue(pg_engine, case_id, site_id)
    with Session(pg_engine) as session:
        actor_id = session.scalar(
            select(AuditEvent.actor_user_id)
            .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
        )
        assert actor_id is not None
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CaseCertificateNonissuanceDecision(
            case_id=case_id, decided_on=DAY,
            decision_reference="UNSUBMITTED-REFUSAL-DURING-VERSION-EDIT",
            explanation="Independent operator draft must survive",
            recorded_by_user_id=actor_id,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Certificate version edit autoflushed legal refusal draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.upsert_certificate_latest_version(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    certificate_number="UNRELATED-VERSION-EDIT",
                    issue_date=DAY, expiry_date=date(2027, 10, 1),
                    scopes=[], reason="synthetic legal refusal draft guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                    .where(CaseCertificateNonissuanceDecision.case_id == case_id)
                ) == 0
                assert session.scalar(
                    select(CertificateVersion.certificate_number)
                    .where(CertificateVersion.id == candidate["latest_version_id"])
                ) == candidate["certificate_number"]
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("intent", ["capa", "approval_pct", "approval_ct", "legal_refusal"])
def test_certificate_promotion_rejects_pending_same_case_workflow_intent(pg_engine, intent):
    """Promotion must not autoflush separately staged legal or workflow intents."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    pct = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    complete(pg_engine, approval(pg_engine, case_id, "CT", pct["approval_submission_id"]))
    candidate = issue(pg_engine, case_id, site_id)

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if intent == "capa":
            pending = CapaCycle(
                case_id=case_id, round_no=1, requested_on=DAY,
                incoming_reference="UNSUBMITTED-CAPA-PROMOTION", notes="independent draft",
            )
            model = CapaCycle
        elif intent in {"approval_pct", "approval_ct"}:
            stage = "PCT" if intent == "approval_pct" else "CT"
            pending = InspectionApprovalSubmission(
                case_id=case_id, stage=stage, round_no=2,
                reference="UNSUBMITTED-APPROVAL-PROMOTION", submitted_on=DAY,
                pct_submission_id=pct["approval_submission_id"] if stage == "CT" else None,
            )
            model = InspectionApprovalSubmission
        else:
            actor_id = session.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            assert actor_id is not None
            pending = CaseCertificateNonissuanceDecision(
                case_id=case_id, decided_on=DAY,
                decision_reference="UNSUBMITTED-REFUSAL-PROMOTION",
                explanation="independent legal refusal draft",
                recorded_by_user_id=actor_id,
            )
            model = CaseCertificateNonissuanceDecision
        count_before = session.scalar(
            select(func.count()).select_from(model).where(model.case_id == case_id)
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Certificate promotion autoflushed an independent Case draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic pending intent guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(model).where(model.case_id == case_id)
                ) == count_before
                assert session.scalar(
                    select(Certificate.latest_flag).where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("draft_kind", ["capa_dirty", "pct_dirty", "ct_dirty", "capa_deleted"])
def test_certificate_promotion_refuses_dirty_or_deleted_case_workflow_draft(pg_engine, draft_kind):
    """Promotion must not flush changed persisted workflow rows or local CAPA delete."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    cycle = create_cycle(pg_engine, case_id)
    assessed = assess_cycle(pg_engine, cycle, "accepted")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    pct = complete(pg_engine, approval(pg_engine, case_id, "PCT"))
    ct = complete(pg_engine, approval(pg_engine, case_id, "CT", pct["approval_submission_id"]))
    candidate = issue(pg_engine, case_id, site_id)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if draft_kind.startswith("capa"):
            pending = session.get(CapaCycle, assessed["capa_cycle_id"])
            if draft_kind == "capa_deleted":
                session.delete(pending)
            else:
                pending.notes = "UNSUBMITTED-CAPA-DRAFT-DURING-PROMOTION"
        else:
            approval_id = pct["approval_submission_id"] if draft_kind == "pct_dirty" else ct["approval_submission_id"]
            pending = session.get(InspectionApprovalSubmission, approval_id)
            original_reference = pending.reference
            pending.reference = "UNSUBMITTED-APPROVAL-DRAFT-DURING-PROMOTION"

        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Certificate promotion autoflushed a dirty workflow row")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic dirty workflow guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_kind == "capa_deleted":
                assert pending in session.deleted
            else:
                assert pending in session.dirty
            with session.no_autoflush:
                assert session.scalar(
                    select(Certificate.latest_flag).where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                if draft_kind.startswith("capa"):
                    assert session.scalar(
                        select(CapaCycle.status).where(CapaCycle.id == assessed["capa_cycle_id"])
                    ) == "accepted"
                else:
                    assert session.scalar(
                        select(InspectionApprovalSubmission.reference)
                        .where(InspectionApprovalSubmission.id == pending.id)
                    ) == original_reference
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_certificate_promotion_refuses_unsubmitted_same_case_version(pg_engine):
    """Promotion must not autoflush a different unsubmitted GCN version."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        version_count = session.scalar(
            select(func.count()).select_from(CertificateVersion)
            .where(CertificateVersion.certificate_id == candidate["certificate_id"])
        )
        pending = CertificateVersion(
            certificate_id=candidate["certificate_id"], version_no=2,
            certificate_number="UNSUBMITTED-SECOND-VERSION",
            lifecycle_state="DRAFT", is_latest_version=False,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Certificate promotion autoflushed an unsubmitted version")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic pending version guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CertificateVersion)
                    .where(CertificateVersion.certificate_id == candidate["certificate_id"])
                ) == version_count
                assert session.scalar(
                    select(Certificate.latest_flag).where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("draft_mode", ["dirty", "deleted"])
def test_certificate_promotion_refuses_nonlatest_version_operator_draft(pg_engine, draft_mode):
    """A separate committed version's pending edit/delete cannot ride promotion."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)
    with Session(pg_engine) as setup:
        historical = CertificateVersion(
            certificate_id=candidate["certificate_id"], version_no=2,
            certificate_number="COMMITTED-NONLATEST-VERSION",
            lifecycle_state="DRAFT", is_latest_version=False,
        )
        setup.add(historical)
        setup.flush()
        historical_id = historical.id
        setup.commit()
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = session.get(CertificateVersion, historical_id)
        if draft_mode == "dirty":
            pending.certificate_number = "UNSUBMITTED-HISTORICAL-EDIT"
        else:
            session.delete(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Promotion autoflushed another version draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic historical version draft guard", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in (session.dirty if draft_mode == "dirty" else session.deleted)
            with session.no_autoflush:
                assert session.scalar(
                    select(CertificateVersion.certificate_number)
                    .where(CertificateVersion.id == historical_id)
                ) == "COMMITTED-NONLATEST-VERSION"
                assert session.scalar(
                    select(Certificate.latest_flag).where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_competing_same_certificate_promotions_keep_single_audit(pg_engine):
    """Two independent PostgreSQL Sessions cannot both promote one GCN."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)
    gate = Barrier(2)

    def attempt():
        gate.wait()
        try:
            return ("ok", write(
                pg_engine, SERVICE.promote_certificate_current,
                certificate_id=candidate["certificate_id"],
                expected_version=candidate["row_version"],
                reason="synthetic parallel promotion",
            ))
        except HTTPException as exc:
            return ("rejected", exc.status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(x[0] for x in outcomes) == ["ok", "rejected"]
    assert next(x[1] for x in outcomes if x[0] == "rejected") == 409
    successful = next(x[1] for x in outcomes if x[0] == "ok")
    with Session(pg_engine) as session:
        row = session.get(Certificate, candidate["certificate_id"])
        assert row.latest_flag is True
        assert row.row_version == successful["row_version"]
        audits = list(session.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_id == row.id,
                AuditEvent.action == "certificate.promote_current",
            )
        ))
        assert len(audits) == 1
        assert audits[0].id == successful["audit_event_id"]


def test_competing_peer_certificate_promotions_preserve_single_current(pg_engine):
    """Site owner lock linearizes two different candidate promotions in one context."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    with Session(pg_engine) as setup:
        sibling = Case(
            site_id=site_id, gxp_type="GMP",
            state=CaseState.AWAITING_CERTIFICATE_DECISION,
        )
        setup.add(sibling)
        setup.flush()
        sibling_id = sibling.id
        setup.commit()
    first = issue(pg_engine, case_id, site_id)
    second = issue(pg_engine, sibling_id, site_id)
    ids = {first["certificate_id"], second["certificate_id"]}
    gate = Barrier(2)

    def attempt(candidate):
        gate.wait()
        try:
            result = write(
                pg_engine, SERVICE.promote_certificate_current,
                certificate_id=candidate["certificate_id"],
                expected_version=candidate["row_version"],
                reason="synthetic competing contextual promotion",
            )
            return ("ok", result)
        except HTTPException as exc:
            return ("rejected", exc.status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt, candidate) for candidate in (first, second)]
        outcomes = [future.result() for future in futures]
    assert all(result[0] in {"ok", "rejected"} for result in outcomes)
    assert all(result[0] == "ok" or result[1] == 409 for result in outcomes)
    assert any(result[0] == "ok" for result in outcomes)
    with Session(pg_engine) as session:
        rows = list(session.scalars(
            select(Certificate).where(Certificate.id.in_(ids))
        ))
        assert len(rows) == 2
        current = [row for row in rows if row.latest_flag]
        assert len(current) == 1
        audits = list(session.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_id.in_(ids),
                AuditEvent.action == "certificate.promote_current",
            )
        ))
        successes = [result[1] for result in outcomes if result[0] == "ok"]
        assert len(audits) == len(successes)
        assert {audit.id for audit in audits} == {
            result["audit_event_id"] for result in successes
        }
        assert current[0].id in {result["certificate_id"] for result in successes}


@pytest.mark.parametrize("draft_mode", ["new", "dirty", "deleted"])
def test_certificate_promotion_refuses_nonlatest_scope_draft(pg_engine, draft_mode):
    """Promotion cannot flush scopes attached to nonlatest candidate versions."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)
    with Session(pg_engine) as setup:
        old_version = CertificateVersion(
            certificate_id=candidate["certificate_id"], version_no=2,
            certificate_number="HISTORICAL-NONLATEST",
            lifecycle_state="DRAFT", is_latest_version=False,
        )
        setup.add(old_version)
        setup.flush()
        old_version_id = old_version.id
        if draft_mode != "new":
            old_scope = CertificateScope(
                certificate_version_id=old_version_id, scope_key="SCOPE-OLD",
                scope_text="Committed historical scope", language_code="vi", sort_order=1,
            )
            setup.add(old_scope)
            setup.flush()
            old_scope_id = old_scope.id
        setup.commit()
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if draft_mode == "new":
            pending = CertificateScope(
                certificate_version_id=old_version_id, scope_key="SCOPE-NEW",
                scope_text="Unsubmitted historical scope", language_code="vi", sort_order=2,
            )
            session.add(pending)
        else:
            pending = session.get(CertificateScope, old_scope_id)
            if draft_mode == "dirty":
                pending.scope_text = "Unsubmitted historical scope edit"
            else:
                session.delete(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Promotion autoflushed a historical scope draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic nonlatest scope admission", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in {
                "new": session.new, "dirty": session.dirty,
                "deleted": session.deleted,
            }[draft_mode]
            with session.no_autoflush:
                assert session.scalar(
                    select(Certificate.latest_flag)
                    .where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(
                    select(func.count()).select_from(CertificateScope)
                    .where(CertificateScope.certificate_version_id == old_version_id)
                ) == (0 if draft_mode == "new" else 1)
                if draft_mode != "new":
                    assert session.scalar(
                        select(CertificateScope.scope_text)
                        .where(CertificateScope.id == old_scope_id)
                    ) == "Committed historical scope"
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize(
    "draft_kind",
    ["other_case_capa", "other_case_pct", "other_case_refusal", "other_certificate_version", "other_certificate_scope"],
)
def test_certificate_promotion_never_autoflushes_foreign_case_operator_draft(pg_engine, draft_kind):
    """The Session flush is global even when the source draft belongs to another Case/Site."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)

    foreign_case_id, foreign_site_id = seed(pg_engine)
    transition(pg_engine, foreign_case_id, "inspection_completed")
    transition(pg_engine, foreign_case_id, "awaiting_certificate_decision")
    foreign_certificate = issue(pg_engine, foreign_case_id, foreign_site_id)

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if draft_kind == "other_case_capa":
            pending = CapaCycle(
                case_id=foreign_case_id, round_no=1, requested_on=DAY,
                incoming_reference="UNSUBMITTED-OTHER-CAPA", notes="independent operator draft",
            )
            model, owner_key, owner_id = CapaCycle, CapaCycle.case_id, foreign_case_id
        elif draft_kind == "other_case_pct":
            pending = InspectionApprovalSubmission(
                case_id=foreign_case_id, stage="PCT", round_no=1,
                submitted_on=DAY, reference="UNSUBMITTED-OTHER-PCT",
            )
            model, owner_key, owner_id = InspectionApprovalSubmission, InspectionApprovalSubmission.case_id, foreign_case_id
        elif draft_kind == "other_case_refusal":
            actor_id = session.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            assert actor_id is not None
            pending = CaseCertificateNonissuanceDecision(
                case_id=foreign_case_id, decided_on=DAY,
                decision_reference="UNSUBMITTED-OTHER-REFUSAL",
                explanation="separate case legal draft", recorded_by_user_id=actor_id,
            )
            model, owner_key, owner_id = CaseCertificateNonissuanceDecision, CaseCertificateNonissuanceDecision.case_id, foreign_case_id
        elif draft_kind == "other_certificate_version":
            pending = CertificateVersion(
                certificate_id=foreign_certificate["certificate_id"], version_no=2,
                certificate_number="UNSUBMITTED-OTHER-VERSION",
                lifecycle_state="DRAFT", is_latest_version=False,
            )
            model, owner_key, owner_id = CertificateVersion, CertificateVersion.certificate_id, foreign_certificate["certificate_id"]
        else:
            pending = CertificateScope(
                certificate_version_id=foreign_certificate["latest_version_id"],
                scope_key="FOREIGN-SCOPE", scope_text="unsubmitted foreign scope",
                language_code="vi", sort_order=22,
            )
            model, owner_key, owner_id = CertificateScope, CertificateScope.certificate_version_id, foreign_certificate["latest_version_id"]
        count_before = session.scalar(
            select(func.count()).select_from(model).where(owner_key == owner_id)
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Promotion attempted a global Session flush of another Case draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic other Case draft isolation", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(model).where(owner_key == owner_id)
                ) == count_before
                assert session.scalar(
                    select(Certificate.latest_flag).where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("draft_kind", ["other_case_dirty", "other_version_dirty", "other_scope_deleted"])
def test_certificate_promotion_preserves_foreign_dirty_or_deleted_draft(pg_engine, draft_kind):
    """A distinct Case/Site's changed or deleted record cannot ride promotion flush."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)
    foreign_case_id, foreign_site_id = seed(pg_engine)
    transition(pg_engine, foreign_case_id, "inspection_completed")
    transition(pg_engine, foreign_case_id, "awaiting_certificate_decision")
    foreign = issue(pg_engine, foreign_case_id, foreign_site_id)

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if draft_kind == "other_case_dirty":
            pending = session.get(Case, foreign_case_id)
            original = pending.scope_code
            pending.scope_code = "UNSUBMITTED-FOREIGN-CASE"
            column, owner_id = Case.scope_code, foreign_case_id
        elif draft_kind == "other_version_dirty":
            pending = session.get(CertificateVersion, foreign["latest_version_id"])
            original = pending.certificate_number
            pending.certificate_number = "UNSUBMITTED-FOREIGN-VERSION"
            column, owner_id = CertificateVersion.certificate_number, pending.id
        else:
            scope_id = session.scalar(
                select(CertificateScope.id).where(
                    CertificateScope.certificate_version_id == foreign["latest_version_id"]
                ).limit(1)
            )
            assert scope_id is not None
            pending = session.get(CertificateScope, scope_id)
            original = pending.scope_text
            session.delete(pending)
            column, owner_id = CertificateScope.scope_text, scope_id
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Promotion attempted to save unrelated changed/deleted record")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.promote_certificate_current(
                    session, certificate_id=candidate["certificate_id"],
                    expected_version=candidate["row_version"],
                    reason="synthetic foreign draft edit isolation", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in (
                session.deleted if draft_kind == "other_scope_deleted" else session.dirty
            )
            with session.no_autoflush:
                assert session.scalar(
                    select(column).where(
                        (Case.id if draft_kind == "other_case_dirty"
                         else CertificateVersion.id if draft_kind == "other_version_dirty"
                         else CertificateScope.id) == owner_id
                    )
                ) == original
                assert session.scalar(
                    select(Certificate.latest_flag)
                    .where(Certificate.id == candidate["certificate_id"])
                ) is False
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_certificate_promotion_accepts_foreign_case_noop_dirty_identity(pg_engine):
    """A harmless ORM dirty marker is not a separately flushable operator change."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    candidate = issue(pg_engine, case_id, site_id)
    foreign_case_id, _ = seed(pg_engine)

    with Session(pg_engine) as session:
        foreign_case = session.get(Case, foreign_case_id)
        foreign_case.scope_code = foreign_case.scope_code
        assert foreign_case in session.dirty
        assert not session.is_modified(foreign_case, include_collections=True)
        result = SERVICE.promote_certificate_current(
            session, certificate_id=candidate["certificate_id"],
            expected_version=candidate["row_version"],
            reason="synthetic no-op ORM marker", user=USER,
        )
        assert result["latest_flag"] is True
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Certificate, candidate["certificate_id"]).latest_flag is True
        assert verify.scalar(
            select(func.count()).select_from(AuditEvent).where(
                AuditEvent.entity_id == candidate["certificate_id"],
                AuditEvent.action == "certificate.promote_current",
            )
        ) == 1


@pytest.mark.parametrize("operation", ["issue", "edit"])
@pytest.mark.parametrize("foreign_draft", ["capa", "certificate_version"])
def test_certificate_issue_and_edit_preserve_foreign_case_operator_intent(pg_engine, operation, foreign_draft):
    """A different Case/Site's pending legal data must not ride issue/edit Session flush."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    target = issue(pg_engine, case_id, site_id) if operation == "edit" else None
    foreign_case_id, foreign_site_id = seed(pg_engine)
    transition(pg_engine, foreign_case_id, "inspection_completed")
    transition(pg_engine, foreign_case_id, "awaiting_certificate_decision")
    foreign = issue(pg_engine, foreign_case_id, foreign_site_id)

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        count_before = session.scalar(
            select(func.count()).select_from(Certificate).where(Certificate.case_id == case_id)
        )
        if foreign_draft == "capa":
            pending = CapaCycle(
                case_id=foreign_case_id, round_no=1, requested_on=DAY,
                incoming_reference="UNSUBMITTED-FOREIGN-CAPA-ISSUE-EDIT",
                notes="independent foreign Case intent",
            )
            model, owner, owner_id = CapaCycle, CapaCycle.case_id, foreign_case_id
        else:
            pending = CertificateVersion(
                certificate_id=foreign["certificate_id"], version_no=2,
                certificate_number="UNSUBMITTED-FOREIGN-GCN-ISSUE-EDIT",
                lifecycle_state="DRAFT", is_latest_version=False,
            )
            model, owner, owner_id = CertificateVersion, CertificateVersion.certificate_id, foreign["certificate_id"]
        foreign_count = session.scalar(
            select(func.count()).select_from(model).where(owner == owner_id)
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Issue/edit autoflushed an independent foreign Case draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "issue":
                    SERVICE.issue_certificate(
                        session, site_id=site_id, case_id=case_id,
                        certificate_type="GMP", issuance_basis="inspection_case",
                        certificate_number="SYNTH-ISSUE-FOREIGN-DRAFT",
                        issue_date=DAY, expiry_date=date(2027, 10, 1),
                        scopes=[], reason="independent issuance", user=USER,
                    )
                else:
                    SERVICE.upsert_certificate_latest_version(
                        session, certificate_id=target["certificate_id"],
                        expected_version=target["row_version"],
                        certificate_number="SYNTH-EDIT-FOREIGN-DRAFT",
                        issue_date=DAY, expiry_date=date(2027, 10, 1),
                        scopes=[], reason="independent version edit", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(model).where(owner == owner_id)
                ) == foreign_count
                assert session.scalar(
                    select(func.count()).select_from(Certificate).where(Certificate.case_id == case_id)
                ) == count_before
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                if target is not None:
                    assert session.scalar(
                        select(CertificateVersion.certificate_number).where(
                            CertificateVersion.id == target["latest_version_id"]
                        )
                    ) == target["certificate_number"]
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["issue", "edit"])
def test_certificate_issue_edit_allows_harmless_foreign_noop_marker(pg_engine, operation):
    """Do not reject a no-op ORM dirty identity as a separate draft."""
    case_id, site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    transition(pg_engine, case_id, "awaiting_certificate_decision")
    target = issue(pg_engine, case_id, site_id) if operation == "edit" else None
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign_case = session.get(Case, foreign_case_id)
        foreign_case.scope_code = foreign_case.scope_code
        assert foreign_case in session.dirty
        assert not session.is_modified(foreign_case, include_collections=True)
        if operation == "issue":
            result = SERVICE.issue_certificate(
                session, site_id=site_id, case_id=case_id,
                certificate_type="GMP", issuance_basis="inspection_case",
                certificate_number="SYNTH-NOOP-ISSUE", issue_date=DAY,
                expiry_date=date(2027, 10, 1), scopes=[],
                reason="positive no-op marker", user=USER,
            )
            audit_action = "certificate.issue"
            audit_owner = result["certificate_id"]
        else:
            result = SERVICE.upsert_certificate_latest_version(
                session, certificate_id=target["certificate_id"],
                expected_version=target["row_version"],
                certificate_number="SYNTH-NOOP-EDIT", issue_date=DAY,
                expiry_date=date(2027, 10, 1), scopes=[],
                reason="positive no-op marker", user=USER,
            )
            audit_action = "certificate.latest_version.upsert"
            audit_owner = result["latest_version_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.scalar(
            select(func.count()).select_from(AuditEvent).where(
                AuditEvent.entity_id == audit_owner,
                AuditEvent.action == audit_action,
            )
        ) == 1


@pytest.mark.parametrize("operation", ["capa_create", "capa_update", "approval_create", "approval_complete"])
def test_capa_approval_mutations_refuse_foreign_case_session_drafts(pg_engine, operation):
    """Do not flush another Case's unsubmitted CAPA during a distinct owner's mutation."""
    case_id, _ = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    capa = create_cycle(pg_engine, case_id) if operation == "capa_update" else None
    submission = approval(pg_engine, case_id, "PCT") if operation == "approval_complete" else None
    foreign_case_id, _ = seed(pg_engine)

    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        target_count = session.scalar(
            select(func.count()).select_from(CapaCycle)
            .where(CapaCycle.case_id == case_id)
        )
        foreign_count = session.scalar(
            select(func.count()).select_from(CapaCycle)
            .where(CapaCycle.case_id == foreign_case_id)
        )
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNSUBMITTED-FOREIGN-CAPA", notes="independent operator draft",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("CAPA/approval mutation autoflushed foreign Case draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "capa_create":
                    SERVICE.create_capa_cycle(
                        session, case_id=case_id, requested_on=DAY,
                        incoming_reference="ISOLATION-CAPA", notes="target round",
                        reason="separate operation", user=USER,
                    )
                elif operation == "capa_update":
                    SERVICE.update_capa_cycle(
                        session, capa_cycle_id=capa["capa_cycle_id"],
                        expected_version=capa["row_version"],
                        requested_on=DAY, incoming_reference="ISOLATION-UPDATE",
                        notes="target update", reason="separate operation", user=USER,
                    )
                elif operation == "approval_create":
                    SERVICE.create_approval_submission(
                        session, case_id=case_id, stage="PCT", reference="ISOLATION-PCT",
                        submitted_on=DAY, submitted_time=None, pct_submission_id=None,
                        reason="separate operation", user=USER,
                    )
                else:
                    SERVICE.complete_approval_submission(
                        session, approval_submission_id=submission["approval_submission_id"],
                        expected_version=submission["row_version"], completed_on=DAY,
                        completed_time=None, reason="separate operation", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == foreign_case_id)
                ) == foreign_count
                assert session.scalar(
                    select(func.count()).select_from(CapaCycle)
                    .where(CapaCycle.case_id == case_id)
                ) == target_count
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["capa_create", "capa_update", "approval_create", "approval_complete"])
def test_capa_approval_allows_foreign_noop_dirty_marker(pg_engine, operation):
    """Session-wide admission must ignore an ORM identity with no real edit."""
    case_id, _ = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    target_capa = create_cycle(pg_engine, case_id) if operation == "capa_update" else None
    target_approval = approval(pg_engine, case_id, "PCT") if operation == "approval_complete" else None
    foreign_case_id, _ = seed(pg_engine)

    with Session(pg_engine) as session:
        foreign_case = session.get(Case, foreign_case_id)
        original_foreign_scope = foreign_case.scope_code
        foreign_case.scope_code = original_foreign_scope
        assert foreign_case in session.dirty
        assert not session.is_modified(foreign_case, include_collections=True)
        if operation == "capa_create":
            result = SERVICE.create_capa_cycle(
                session, case_id=case_id, requested_on=DAY,
                incoming_reference="POSITIVE-CAPA", notes="valid independent round",
                reason="no-op foreign Case", user=USER,
            )
        elif operation == "capa_update":
            result = SERVICE.update_capa_cycle(
                session, capa_cycle_id=target_capa["capa_cycle_id"],
                expected_version=target_capa["row_version"], requested_on=DAY,
                incoming_reference="POSITIVE-UPDATE", notes="valid update",
                reason="no-op foreign Case", user=USER,
            )
        elif operation == "approval_create":
            result = SERVICE.create_approval_submission(
                session, case_id=case_id, stage="PCT", reference="POSITIVE-PCT",
                submitted_on=DAY, submitted_time=None, pct_submission_id=None,
                reason="no-op foreign Case", user=USER,
            )
        else:
            result = SERVICE.complete_approval_submission(
                session, approval_submission_id=target_approval["approval_submission_id"],
                expected_version=target_approval["row_version"],
                completed_on=DAY, completed_time=None,
                reason="no-op foreign Case", user=USER,
            )
        assert result
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original_foreign_scope
        if operation.startswith("capa"):
            assert verify.scalar(
                select(func.count()).select_from(CapaCycle)
                .where(CapaCycle.case_id == case_id)
            ) == 1
        else:
            assert verify.scalar(
                select(func.count()).select_from(InspectionApprovalSubmission)
                .where(InspectionApprovalSubmission.case_id == case_id)
            ) == 1


@pytest.mark.parametrize("operation", ["application", "assessment"])
def test_case_intake_stage_mutation_rejects_foreign_pending_capa(pg_engine, operation):
    """A Case intake/assessment flush must not save another Case's CAPA draft."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        foreign_before = session.scalar(select(func.count()).select_from(CapaCycle).where(
            CapaCycle.case_id == foreign_case_id
        ))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="FOREIGN-UNCOMMITTED-CAPA", notes="separate Case draft",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Case application/assessment flushed a foreign CAPA draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "application":
                    SERVICE.upsert_case_application(
                        session, case_id=case_id, submitted_on=DAY,
                        dossier_code="INTAKE-CASE", dossier_reference=None,
                        applicant_name="Synthetic applicant", reason="intake",
                        user=USER,
                    )
                else:
                    SERVICE.upsert_case_assessment(
                        session, case_id=case_id, assessed_on=DAY,
                        assessor_name="Synthetic assessor", assessment_result="eligible",
                        notes="synthetic assessment", reason="assessment", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == foreign_before
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["application", "assessment"])
def test_case_intake_stage_accepts_foreign_noop_dirty_marker(pg_engine, operation):
    """A separate Case's no-op ORM dirty marker cannot block valid intake."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original_scope = foreign.scope_code
        foreign.scope_code = original_scope
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        if operation == "application":
            result = SERVICE.upsert_case_application(
                session, case_id=case_id, submitted_on=DAY,
                dossier_code="NOOP-INTAKE", dossier_reference=None,
                applicant_name="Synthetic applicant", reason="no-op foreign Case",
                user=USER,
            )
            audit_action = "case_application.upsert"
        else:
            result = SERVICE.upsert_case_assessment(
                session, case_id=case_id, assessed_on=DAY,
                assessor_name="Synthetic assessor", assessment_result="eligible",
                notes="synthetic assessment", reason="no-op foreign Case",
                user=USER,
            )
            audit_action = "case_assessment.upsert"
        assert result["case_id"] == case_id
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original_scope
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == case_id, AuditEvent.action == audit_action
        )) == 1


@pytest.mark.parametrize("operation", ["plan", "outcome"])
def test_inspection_stage_refuses_foreign_capa_draft_without_flush(pg_engine, operation):
    """Inspection plan/outcome must not persist a pending CAPA of another Case."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        before_audit = session.scalar(select(func.count()).select_from(AuditEvent))
        before_foreign = session.scalar(select(func.count()).select_from(CapaCycle).where(
            CapaCycle.case_id == foreign_case_id
        ))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNCOMMITTED-OTHER-CAPA", notes="unsubmitted",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Inspection stage attempted foreign CAPA autoflush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as ex:
                if operation == "plan":
                    SERVICE.upsert_inspection_plan(
                        session, case_id=case_id,
                        plan_start_on=DAY, plan_end_on=DAY,
                        planning_sheet_name="Synthetic schedule",
                        decision_document_hint=None, reason="synthetic plan",
                        user=USER,
                    )
                else:
                    SERVICE.upsert_inspection_outcome(
                        session, case_id=case_id,
                        inspected_on=DAY, inspected_to_on=DAY,
                        decision_reference=None, bbkt_reference=None,
                        outcome_result="Synthetic inspected result",
                        reason="synthetic outcome", user=USER,
                    )
            assert ex.value.status_code == 409
            assert "uncommitted" in str(ex.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == before_foreign
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == before_audit
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["plan", "outcome"])
def test_inspection_stage_allows_unmodified_foreign_dirty_marker(pg_engine, operation):
    """A harmless ORM dirty marker in a different Case cannot block a stage write."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original_scope = foreign.scope_code
        foreign.scope_code = original_scope
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        if operation == "plan":
            result = SERVICE.upsert_inspection_plan(
                session, case_id=case_id, plan_start_on=DAY, plan_end_on=DAY,
                planning_sheet_name="Synthetic plan",
                decision_document_hint=None, reason="no-op foreign Case", user=USER,
            )
            audit_action = "inspection_plan.upsert"
        else:
            result = SERVICE.upsert_inspection_outcome(
                session, case_id=case_id,
                inspected_on=DAY, inspected_to_on=DAY,
                decision_reference=None, bbkt_reference=None,
                outcome_result="Synthetic outcome",
                reason="no-op foreign Case", user=USER,
            )
            audit_action = "inspection_outcome.upsert"
        assert result["case_id"] == case_id
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original_scope
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == case_id,
            AuditEvent.action == audit_action,
        )) == 1


@pytest.mark.parametrize("operation", ["finalize", "nonissuance"])
def test_legal_outcome_mutation_refuses_foreign_session_draft(pg_engine, operation):
    """A valid target mutation cannot implicitly persist another Case's CAPA."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as setup:
        if operation == "finalize":
            setup.get(Case, case_id).state = CaseState.INSPECTION_COMPLETED
            setup.add(InspectionOutcome(
                case_id=case_id, outcome_result="Synthetic completed inspection",
            ))
        else:
            case = setup.get(Case, case_id)
            case.state = CaseState.AWAITING_CERTIFICATE_DECISION
            setup.add(InspectionOutcome(
                case_id=case_id, final_evaluation="Synthetic legal determination",
            ))
        setup.commit()

    with Session(pg_engine) as session:
        target_case = session.get(Case, case_id)
        expected_case_version = target_case.row_version
        outcome = session.scalar(select(InspectionOutcome).where(InspectionOutcome.case_id == case_id))
        expected_outcome_version = outcome.row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNSUBMITTED-FOREIGN-CAPA", notes="independent draft",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Legal outcome mutation flushed a foreign Case draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "finalize":
                    SERVICE.finalize_inspection_outcome(
                        session, case_id=case_id,
                        expected_version=expected_outcome_version,
                        final_evaluation="Synthetic finalized",
                        reason="isolated finalization", user=USER,
                    )
                else:
                    SERVICE.record_case_nonissuance_decision(
                        session, case_id=case_id,
                        expected_case_version=expected_case_version,
                        decided_on=DAY, decision_reference="SYNTH-REFUSAL-ISOLATED",
                        explanation="Synthetic non-issuance rationale",
                        reason="isolated legal decision", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                if operation == "finalize":
                    assert session.scalar(select(InspectionOutcome.final_evaluation).where(
                        InspectionOutcome.case_id == case_id
                    )) is None
                else:
                    assert session.scalar(select(func.count()).select_from(
                        CaseCertificateNonissuanceDecision
                    ).where(CaseCertificateNonissuanceDecision.case_id == case_id)) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["finalize", "nonissuance"])
def test_legal_outcome_mutation_accepts_foreign_noop_dirty_marker(pg_engine, operation):
    """No-op foreign Case identity markers are not independent SQL writes."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as setup:
        if operation == "finalize":
            setup.get(Case, case_id).state = CaseState.INSPECTION_COMPLETED
            setup.add(InspectionOutcome(
                case_id=case_id, outcome_result="Synthetic completed inspection",
            ))
        else:
            setup.get(Case, case_id).state = CaseState.AWAITING_CERTIFICATE_DECISION
            setup.add(InspectionOutcome(
                case_id=case_id, final_evaluation="Synthetic final legal assessment",
            ))
        setup.commit()

    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original_scope = foreign.scope_code
        foreign.scope_code = original_scope
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        target = session.get(Case, case_id)
        if operation == "finalize":
            outcome = session.scalar(select(InspectionOutcome).where(
                InspectionOutcome.case_id == case_id
            ))
            result = SERVICE.finalize_inspection_outcome(
                session, case_id=case_id, expected_version=outcome.row_version,
                final_evaluation="Synthetic approved determination",
                reason="synthetic no-op control", user=USER,
            )
            assert result["final_evaluation"] == "Synthetic approved determination"
        else:
            result = SERVICE.record_case_nonissuance_decision(
                session, case_id=case_id, expected_case_version=target.row_version,
                decided_on=DAY, decision_reference="SYNTH-NONISSUANCE-NOOP",
                explanation="Synthetic legal rationale",
                reason="synthetic no-op control", user=USER,
            )
            assert result["decision"] is not None
        session.commit()

    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original_scope
        if operation == "finalize":
            assert verify.scalar(select(InspectionOutcome.final_evaluation).where(
                InspectionOutcome.case_id == case_id
            )) == "Synthetic approved determination"
            assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.action == "inspection_outcome.finalize"
            )) >= 1
        else:
            assert verify.scalar(select(func.count()).select_from(
                CaseCertificateNonissuanceDecision
            ).where(CaseCertificateNonissuanceDecision.case_id == case_id)) == 1


def test_change_request_create_refuses_foreign_case_draft_before_flush(pg_engine):
    """A new Site Change Request cannot commit another Case's pending CAPA."""
    _, site_id = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNCOMMITTED-FOREIGN-CR-CAPA", notes="independent draft",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Change Request creation attempted a foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.create_change_request(
                    session, site_id=site_id, scope_label="Synthetic change",
                    description="Separate Site change request", submitted_on=DAY,
                    requester_name="Synthetic requester", reason="isolated change request",
                    user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_change_request_create_accepts_foreign_noop_dirty_marker(pg_engine):
    """Unchanged Case fields must not block an independent valid Site request."""
    _, site_id = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original_scope = foreign.scope_code
        foreign.scope_code = original_scope
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        result = SERVICE.create_change_request(
            session, site_id=site_id, scope_label="Synthetic no-op control",
            description="Site change request unaffected by another Case marker",
            submitted_on=DAY, requester_name="Synthetic requester",
            reason="synthetic no-op control", user=USER,
        )
        assert result
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original_scope
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "change_request.create"
        )) >= 1


def _approval_binding_fixture(pg_engine):
    case_id, _ = seed(pg_engine)
    submission = approval(pg_engine, case_id, "PCT")
    with Session(pg_engine) as setup:
        doc = Document(
            case_id=case_id,
            family_code="INSPECTION_PT_PCT",
            document_type_code="SYNTHETIC_PCT",
            title="Synthetic PCT for binding",
        )
        setup.add(doc)
        setup.commit()
        return case_id, submission, doc.id


def test_bind_approval_document_rejects_foreign_pending_capa_before_flush(pg_engine):
    """Binding a PCT document cannot save another Case's unfinished CAPA."""
    case_id, submission, document_id = _approval_binding_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        binding_before = session.scalar(select(func.count()).select_from(InspectionApprovalDocumentLink))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING-FOREIGN-APPROVAL-BINDING-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Approval document binding attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.bind_approval_document(
                    session,
                    approval_submission_id=submission["approval_submission_id"],
                    document_id=document_id,
                    expected_version=submission["row_version"],
                    reason="synthetic foreign Session isolation", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(InspectionApprovalDocumentLink)) == binding_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(InspectionApprovalSubmission.row_version).where(
                    InspectionApprovalSubmission.id == submission["approval_submission_id"]
                )) == submission["row_version"]
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_bind_approval_document_allows_foreign_noop_dirty_marker(pg_engine):
    """A no-op cached foreign Case must not prevent a valid binding."""
    case_id, submission, document_id = _approval_binding_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original_scope = foreign.scope_code
        foreign.scope_code = original_scope
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        receipt = SERVICE.bind_approval_document(
            session,
            approval_submission_id=submission["approval_submission_id"],
            document_id=document_id,
            expected_version=submission["row_version"],
            reason="synthetic no-op dirty control", user=USER,
        )
        assert receipt["created"] is True
        assert receipt["document_id"] == document_id
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original_scope
        assert verify.scalar(select(func.count()).select_from(InspectionApprovalDocumentLink).where(
            InspectionApprovalDocumentLink.document_id == document_id
        )) == 1
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_approval_document_link.create",
        )) >= 1


@pytest.mark.parametrize("operation", ["header_update", "detail_create", "transition"])
def test_change_request_mutation_refuses_foreign_pending_capa(pg_engine, operation):
    """A Change Request mutation cannot save pending CAPA from a foreign Case."""
    _, site_id = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    cr = write(
        pg_engine, SERVICE.create_change_request,
        site_id=site_id, scope_label="Synthetic scope",
        description="Target change", submitted_on=DAY,
        requester_name="Synthetic operator", reason="seed",
    )
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING-FOREIGN-CR-EDIT",
        )
        session.add(pending)
        flushes = []
        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Change Request mutation attempted foreign CAPA flush")
        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "header_update":
                    SERVICE.update_change_request(
                        session, change_request_id=cr["change_request_id"],
                        expected_version=cr["row_version"],
                        scope_label="Updated synthetic scope", description=None,
                        submitted_on=None, requester_name=None,
                        fields_set={"scope_label"}, reason="synthetic update", user=USER,
                    )
                elif operation == "detail_create":
                    SERVICE.create_change_request_detail(
                        session, change_request_id=cr["change_request_id"],
                        expected_version=cr["row_version"],
                        classification_id=None, classification_label="Synthetic class",
                        approval_status=None, old_value="old", new_value="new",
                        note=None, reason="synthetic detail", user=USER,
                    )
                else:
                    SERVICE.transition_change_request(
                        session, change_request_id=cr["change_request_id"],
                        target_state="under_review", expected_version=cr["row_version"],
                        reason="synthetic transition", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["header_update", "detail_create", "transition"])
def test_change_request_mutation_allows_foreign_noop_marker(pg_engine, operation):
    """No-op ORM dirty markers on unrelated Cases are not independent mutations."""
    _, site_id = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    cr = write(
        pg_engine, SERVICE.create_change_request,
        site_id=site_id, scope_label="Synthetic original",
        description="Target change", submitted_on=DAY,
        requester_name="Synthetic operator", reason="seed",
    )
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original = foreign.scope_code
        foreign.scope_code = original
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        if operation == "header_update":
            receipt = SERVICE.update_change_request(
                session, change_request_id=cr["change_request_id"],
                expected_version=cr["row_version"],
                scope_label="Updated synthetic scope", description=None,
                submitted_on=None, requester_name=None,
                fields_set={"scope_label"}, reason="no-op control", user=USER,
            )
            action = "change_request.update"
        elif operation == "detail_create":
            receipt = SERVICE.create_change_request_detail(
                session, change_request_id=cr["change_request_id"],
                expected_version=cr["row_version"],
                classification_id=None, classification_label="Synthetic class",
                approval_status=None, old_value="old", new_value="new",
                note=None, reason="no-op control", user=USER,
            )
            action = "change_request_detail.create"
        else:
            receipt = SERVICE.transition_change_request(
                session, change_request_id=cr["change_request_id"],
                target_state="under_review", expected_version=cr["row_version"],
                reason="no-op control", user=USER,
            )
            action = "change_request.transition"
        assert receipt["change_request_id"] == cr["change_request_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == action,
        )) >= 1


def _change_request_detail_update_fixture(pg_engine):
    _, site_id = seed(pg_engine)
    cr = write(
        pg_engine, SERVICE.create_change_request,
        site_id=site_id, scope_label="Synthetic detail update owner",
        description="Change request detail update", submitted_on=DAY,
        requester_name="Synthetic operator", reason="seed",
    )
    detail = write(
        pg_engine, SERVICE.create_change_request_detail,
        change_request_id=cr["change_request_id"], expected_version=cr["row_version"],
        classification_id=None, classification_label="Old synthetic classification",
        approval_status=None, old_value="original", new_value="changed",
        note="original note", reason="seed detail",
    )
    return detail


def test_change_request_detail_update_rejects_foreign_pending_capa_before_flush(pg_engine):
    """Updating one detail must not autoflush another Case's unfinished CAPA."""
    detail = _change_request_detail_update_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING-FOREIGN-CR-DETAIL-UPDATE",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Change Request detail update attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.update_change_request_detail(
                    session, change_detail_id=detail["change_detail_id"],
                    expected_version=detail["row_version"],
                    classification_id=None, classification_label="Updated synthetic class",
                    approval_status=None, old_value=None, new_value=None, note=None,
                    fields_set={"classification_label"}, reason="separate operator update", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_change_request_detail_update_allows_foreign_noop_marker(pg_engine):
    """An unchanged Case identity is not a pending independent mutation."""
    detail = _change_request_detail_update_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original = foreign.scope_code
        foreign.scope_code = original
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        receipt = SERVICE.update_change_request_detail(
            session, change_detail_id=detail["change_detail_id"],
            expected_version=detail["row_version"],
            classification_id=None, classification_label="Updated synthetic class",
            approval_status=None, old_value=None, new_value=None, note=None,
            fields_set={"classification_label"}, reason="no-op foreign marker", user=USER,
        )
        assert receipt["change_detail_id"] == detail["change_detail_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "change_request_detail.update",
        )) >= 1


def _change_approval_session_fixture(pg_engine, *, existing: bool):
    _, site_id = seed(pg_engine)
    cr = write(
        pg_engine, SERVICE.create_change_request,
        site_id=site_id, scope_label="Synthetic approval workflow",
        description="Approval mutation session test", submitted_on=DAY,
        requester_name="Synthetic operator", reason="seed",
    )
    cr = write(
        pg_engine, SERVICE.transition_change_request,
        change_request_id=cr["change_request_id"], target_state="under_review",
        expected_version=cr["row_version"], reason="open review",
    )
    if existing:
        cr = write(
            pg_engine, SERVICE.upsert_change_approval,
            change_request_id=cr["change_request_id"], expected_version=cr["row_version"],
            handled_on=DAY, handled_by_name="Synthetic approver",
            result_label="under consideration", effective_on=None,
            approval_reference="SYNTH-APPROVAL-EXISTING", reason="seed approval",
        )
    return cr


@pytest.mark.parametrize("existing", [False, True], ids=["create", "update"])
def test_change_approval_upsert_rejects_foreign_pending_capa(pg_engine, existing):
    """Approval insertion/update must not flush foreign pending Case drafts."""
    cr = _change_approval_session_fixture(pg_engine, existing=existing)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNCOMMITTED-FOREIGN-CHANGE-APPROVAL-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Change approval upsert attempted a foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.upsert_change_approval(
                    session, change_request_id=cr["change_request_id"],
                    expected_version=cr["row_version"],
                    handled_on=DAY, handled_by_name="Updated approver",
                    result_label="under consideration", effective_on=None,
                    approval_reference="SYNTH-FOREIGN-UPSET-REF",
                    fields_set={"handled_by_name", "approval_reference"},
                    reason="synthetic independent approval", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("existing", [False, True], ids=["create", "update"])
def test_change_approval_upsert_allows_foreign_noop_marker(pg_engine, existing):
    """No-op foreign Case dirtiness does not block approval mutation."""
    cr = _change_approval_session_fixture(pg_engine, existing=existing)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original = foreign.scope_code
        foreign.scope_code = original
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        receipt = SERVICE.upsert_change_approval(
            session, change_request_id=cr["change_request_id"],
            expected_version=cr["row_version"],
            handled_on=DAY, handled_by_name="Updated approver",
            result_label="under consideration", effective_on=None,
            approval_reference="SYNTH-APPROVAL-NOOP",
            fields_set={"handled_by_name", "approval_reference"},
            reason="no-op marker control", user=USER,
        )
        assert receipt["change_request_id"] == cr["change_request_id"]
        assert receipt["change_approval_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == ("change_approval.update" if existing else "change_approval.create"),
        )) >= 1


def _change_successor_session_fixture(pg_engine, *, kind):
    """Create one current committed source, then let CR snapshot its identity."""
    with Session(pg_engine) as setup:
        company = Company(legal_name=f"Synthetic successor owner {uuid4()}")
        setup.add(company)
        setup.flush()
        site = Site(company_id=company.id, site_name="Successor session isolation")
        setup.add(site)
        setup.flush()
        if kind == "certificate":
            source = Certificate(
                site_id=site.id, certificate_type="GLP",
                issuance_basis="administrative_no_inspection", latest_flag=True,
            )
            setup.add(source)
            setup.flush()
            setup.add(CertificateVersion(
                certificate_id=source.id, version_no=1,
                certificate_number=f"SOURCE-{uuid4()}", is_latest_version=True,
            ))
        else:
            source = BusinessEligibilityCertificate(
                site_id=site.id, company_id=company.id, latest_flag=True,
            )
            setup.add(source)
            setup.flush()
            setup.add(BusinessEligibilityVersion(
                business_eligibility_certificate_id=source.id,
                version_no=1, certificate_number=f"DDK-SOURCE-{uuid4()}",
            ))
        setup.commit()
        site_id, source_id = site.id, source.id
    cr = write(
        pg_engine, SERVICE.create_change_request,
        site_id=site_id, scope_label="Synthetic successor approval",
        description="Foreign Session isolation", submitted_on=DAY,
        requester_name="Synthetic operator", reason="seed",
    )
    source_field = (
        ChangeRequestAffectedArtifact.certificate_id
        if kind == "certificate"
        else ChangeRequestAffectedArtifact.business_eligibility_certificate_id
    )
    with Session(pg_engine) as lookup:
        affected_id = lookup.scalars(select(ChangeRequestAffectedArtifact.id).where(
            ChangeRequestAffectedArtifact.change_request_id == cr["change_request_id"],
            source_field == source_id,
        )).one()
    return cr, affected_id


@pytest.mark.parametrize("kind", ["certificate", "business_eligibility"])
def test_change_successor_rejects_foreign_pending_capa_without_flush(pg_engine, kind):
    """Issuing a new legal artifact must not save unrelated Case CAPA drafts."""
    cr, affected_id = _change_successor_session_fixture(pg_engine, kind=kind)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        issued_before = session.scalar(select(func.count()).select_from(ChangeRequestIssuedArtifact))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference=f"UNCOMMITTED-FOREIGN-{kind}-SUCCESSOR-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError(f"{kind} successor attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                method = (
                    SERVICE.issue_change_request_certificate_successor
                    if kind == "certificate"
                    else SERVICE.issue_change_request_business_eligibility_successor
                )
                method(
                    session, change_request_id=cr["change_request_id"],
                    source_affected_artifact_id=affected_id,
                    expected_version=cr["row_version"],
                    reason="separate operator intent", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(ChangeRequestIssuedArtifact)) == issued_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("kind", ["certificate", "business_eligibility"])
def test_change_successor_allows_foreign_noop_case_marker(pg_engine, kind):
    """No-op cached Case markers do not invalidate a lawful successor issue."""
    cr, affected_id = _change_successor_session_fixture(pg_engine, kind=kind)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        scope_before = foreign.scope_code
        foreign.scope_code = scope_before
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        method = (
            SERVICE.issue_change_request_certificate_successor
            if kind == "certificate"
            else SERVICE.issue_change_request_business_eligibility_successor
        )
        issued = method(
            session, change_request_id=cr["change_request_id"],
            source_affected_artifact_id=affected_id,
            expected_version=cr["row_version"],
            reason="no-op Case marker control", user=USER,
        )
        assert issued["issued_artifact_link_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == scope_before
        assert verify.scalar(select(func.count()).select_from(ChangeRequestIssuedArtifact).where(
            ChangeRequestIssuedArtifact.change_request_id == cr["change_request_id"],
        )) == 1
        audit_action = (
            "change_request.certificate_successor.issue"
            if kind == "certificate"
            else "change_request.business_eligibility_successor.issue"
        )
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == audit_action,
        )) == 1


def test_business_eligibility_issue_refuses_foreign_pending_capa(pg_engine):
    """Direct DDK issuance must not implicitly commit another Case's CAPA."""
    _, site_id = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        certificate_before = session.scalar(select(func.count()).select_from(BusinessEligibilityCertificate))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNCOMMITTED-FOREIGN-DIRECT-DDK-CAPA",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Direct business eligibility issuance attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.issue_business_eligibility(
                    session, site_id=site_id, certificate_number="SYNTH-DDK-FENCE",
                    issued_on=DAY, expires_on=None,
                    professional_responsible_person_name=None, notes=None,
                    linked_certificates=[], reason="foreign Session draft", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(BusinessEligibilityCertificate)) == certificate_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_business_eligibility_issue_allows_foreign_noop_case_marker(pg_engine):
    """An unchanged cached foreign Case must not block direct DDK issuance."""
    _, site_id = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        scope_before = foreign.scope_code
        foreign.scope_code = scope_before
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        receipt = SERVICE.issue_business_eligibility(
            session, site_id=site_id, certificate_number="SYNTH-DDK-NOOP",
            issued_on=DAY, expires_on=None,
            professional_responsible_person_name=None, notes=None,
            linked_certificates=[], reason="no-op foreign marker", user=USER,
        )
        assert receipt["business_eligibility_certificate_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == scope_before
        assert verify.scalar(select(func.count()).select_from(BusinessEligibilityCertificate).where(
            BusinessEligibilityCertificate.id == receipt["business_eligibility_certificate_id"]
        )) == 1
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "business_eligibility.issue"
        )) >= 1


def _ddk_version_promotion_session_fixture(pg_engine):
    _, site_id = seed(pg_engine)
    receipt = write(
        pg_engine, SERVICE.issue_business_eligibility,
        site_id=site_id, certificate_number=f"DDK-OWNER-{uuid4()}",
        issued_on=DAY, expires_on=None,
        professional_responsible_person_name="Synthetic owner",
        notes="original", linked_certificates=[], reason="seed",
    )
    return receipt


@pytest.mark.parametrize("operation", ["latest_version", "promote"])
def test_ddk_version_or_promote_refuses_foreign_pending_capa(pg_engine, operation):
    """DDK version edit/promotion must never save another Case's CAPA draft."""
    receipt = _ddk_version_promotion_session_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="UNCOMMITTED-FOREIGN-DDK-" + operation,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("DDK " + operation + " attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "latest_version":
                    SERVICE.upsert_business_eligibility_latest_version(
                        session,
                        business_eligibility_certificate_id=receipt["business_eligibility_certificate_id"],
                        expected_version=receipt["row_version"],
                        certificate_number="DDK-NEW-VERSION", issued_on=DAY,
                        expires_on=None, professional_responsible_person_name="Updated",
                        notes="new", linked_certificates=[], reason="foreign draft", user=USER,
                    )
                else:
                    SERVICE.promote_business_eligibility_current(
                        session,
                        business_eligibility_certificate_id=receipt["business_eligibility_certificate_id"],
                        expected_version=receipt["row_version"],
                        reason="foreign draft", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(BusinessEligibilityCertificate.row_version).where(
                    BusinessEligibilityCertificate.id == receipt["business_eligibility_certificate_id"]
                )) == receipt["row_version"]
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["latest_version", "promote"])
def test_ddk_version_or_promote_allows_foreign_noop_case_marker(pg_engine, operation):
    """No-op foreign Case dirtiness is not a reason to reject a valid DDK write."""
    receipt = _ddk_version_promotion_session_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        scope_before = foreign.scope_code
        foreign.scope_code = scope_before
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        if operation == "latest_version":
            changed = SERVICE.upsert_business_eligibility_latest_version(
                session,
                business_eligibility_certificate_id=receipt["business_eligibility_certificate_id"],
                expected_version=receipt["row_version"],
                certificate_number="DDK-NOOP-VERSION", issued_on=DAY,
                expires_on=None, professional_responsible_person_name="Updated",
                notes="new", linked_certificates=[], reason="no-op control", user=USER,
            )
            audit_action = "business_eligibility.latest_version.upsert"
        else:
            changed = SERVICE.promote_business_eligibility_current(
                session,
                business_eligibility_certificate_id=receipt["business_eligibility_certificate_id"],
                expected_version=receipt["row_version"],
                reason="no-op control", user=USER,
            )
            audit_action = "business_eligibility.promote_current"
            assert changed["latest_flag"] is True
        assert changed["business_eligibility_certificate_id"] == receipt["business_eligibility_certificate_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == scope_before
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == audit_action
        )) >= 1


def test_inspection_period_replacement_rejects_foreign_pending_capa(pg_engine):
    """Replacing an inspection visit must not flush a different Case's draft."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING-FOREIGN-PERIOD-REPLACEMENT",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Inspection period replacement attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.upsert_inspection_period_segments(
                    session, case_id=case_id, expected_version=None,
                    segments=[{"ordinal": 1, "started_on": DAY, "ended_on": DAY}],
                    reason="separate operator inspection period", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(InspectionOutcome).where(
                    InspectionOutcome.case_id == case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_inspection_period_replacement_allows_foreign_noop_case_marker(pg_engine):
    """No-op dirty Case markers are not real foreign operator drafts."""
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original = foreign.scope_code
        foreign.scope_code = original
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        receipt = SERVICE.upsert_inspection_period_segments(
            session, case_id=case_id, expected_version=None,
            segments=[{"ordinal": 1, "started_on": DAY, "ended_on": DAY}],
            reason="no-op Case marker control", user=USER,
        )
        assert receipt["case_id"] == case_id
        assert receipt["inspection_period_state"] == "KNOWN"
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original
        assert verify.scalar(select(func.count()).select_from(InspectionOutcome).where(
            InspectionOutcome.case_id == case_id
        )) == 1
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_period_segments.replace"
        )) >= 1


def _inspection_team_session_fixture(pg_engine):
    case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        person = Person(full_name="Synthetic inspection operator", display_name="Synthetic inspection operator")
        session.add(person)
        session.commit()
        return case_id, person.id


def _inspection_team_session_member(person_id):
    return {
        "person_id": person_id, "inspector_profile_id": None,
        "identity_kind": None, "role_code": "LEADER",
        "role_label": "Trưởng đoàn", "sort_order": 1,
    }


def test_inspection_team_replacement_rejects_foreign_pending_capa(pg_engine):
    """Team replace-all may not flush CAPA of a different uncommitted Case."""
    case_id, person_id = _inspection_team_session_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING-FOREIGN-INSPECTION-TEAM",
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Inspection team replacement attempted foreign CAPA flush")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.upsert_inspection_team(
                    session, case_id=case_id, expected_version=None,
                    members=[_inspection_team_session_member(person_id)],
                    reason="separate operator team", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                assert session.scalar(select(func.count()).select_from(InspectionTeam).where(
                    InspectionTeam.case_id == case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_inspection_team_replacement_allows_foreign_noop_marker(pg_engine):
    """A no-op Case marker must not prevent normal team creation."""
    case_id, person_id = _inspection_team_session_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        original = foreign.scope_code
        foreign.scope_code = original
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        receipt = SERVICE.upsert_inspection_team(
            session, case_id=case_id, expected_version=None,
            members=[_inspection_team_session_member(person_id)],
            reason="no-op foreign Case marker", user=USER,
        )
        assert receipt["case_id"] == case_id
        assert receipt["team_id"]
        session.commit()
    with Session(pg_engine) as verify:
        assert verify.get(Case, foreign_case_id).scope_code == original
        team = verify.scalar(select(InspectionTeam).where(InspectionTeam.case_id == case_id))
        assert team is not None
        assert verify.scalar(select(func.count()).select_from(InspectionTeamMember).where(
            InspectionTeamMember.team_id == team.id
        )) == 1
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_team.upsert"
        )) >= 1


@pytest.mark.parametrize("operation", ["company", "site"])
def test_facility_master_create_rejects_foreign_session_capa_before_flush(pg_engine, operation):
    """The independent foreign-Case CAPA intent must not accompany master creation."""
    foreign_case_id, _ = seed(pg_engine)
    _, owner_site_id = seed(pg_engine)
    with Session(pg_engine) as session:
        owner_site = session.get(Site, owner_site_id)
        company_id = owner_site.company_id
        new_id = str(uuid4())
        before_audits = session.scalar(select(func.count()).select_from(AuditEvent))
        draft = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="FOREIGN-MASTER-CAPA", notes="keep independent",
        )
        session.add(draft)
        flushed = []

        def forbid_flush(*_):
            flushed.append(True)
            raise AssertionError("Facility master create autoflushed foreign CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as exc:
                if operation == "company":
                    SERVICE.create_company_master(
                        session, company_id=new_id,
                        legal_name="Synthetic new company",
                        legal_address="Synthetic registered address",
                        english_name=None, short_name=None, legal_address_en=None,
                        reason="synthetic owner test", user=USER,
                    )
                else:
                    SERVICE.create_site_master(
                        session, company_id=company_id, site_id=new_id,
                        site_name="Synthetic new site", site_address="Synthetic site address",
                        site_name_en=None, site_address_en=None,
                        province_name=None, short_name=None,
                        reason="synthetic owner test", user=USER,
                    )
            assert exc.value.status_code == 409
            assert "uncommitted" in str(exc.value.detail).lower()
            assert not flushed
            assert draft in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == before_audits
                if operation == "company":
                    assert session.get(Company, new_id) is None
                else:
                    assert session.get(Site, new_id) is None
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["company", "site"])
def test_facility_master_create_allows_foreign_noop_dirty_case(pg_engine, operation):
    """A harmless foreign dirty marker must not block valid master registration."""
    foreign_case_id, _ = seed(pg_engine)
    _, owner_site_id = seed(pg_engine)
    new_id = str(uuid4())
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        foreign.scope_code = foreign.scope_code
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        owner = session.get(Site, owner_site_id)
        if operation == "company":
            result = SERVICE.create_company_master(
                session, company_id=new_id, legal_name="Synthetic no-op company",
                legal_address="Synthetic registered address",
                english_name=None, short_name=None, legal_address_en=None,
                reason="synthetic no-op control", user=USER,
            )
        else:
            result = SERVICE.create_site_master(
                session, company_id=owner.company_id, site_id=new_id,
                site_name="Synthetic no-op site", site_address="Synthetic site address",
                site_name_en=None, site_address_en=None, province_name=None,
                short_name=None, reason="synthetic no-op control", user=USER,
            )
        assert result["id"] == new_id
        session.commit()
    with Session(pg_engine) as verify:
        if operation == "company":
            assert verify.get(Company, new_id).legal_name == "Synthetic no-op company"
        else:
            assert verify.get(Site, new_id).site_name == "Synthetic no-op site"
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == ("company.create" if operation == "company" else "site.create")
        )) >= 1


@pytest.mark.parametrize("operation", ["physical_line", "initial_case"])
def test_facility_child_create_rejects_foreign_session_capa_before_flush(pg_engine, operation):
    """A line/first-Case create must never autoflush a foreign Case's CAPA."""
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as setup:
        owner = Company(legal_name=f"Synthetic isolated parent {uuid4()}")
        setup.add(owner)
        setup.flush()
        target_site = Site(company_id=owner.id, site_name="Synthetic unoccupied physical site")
        setup.add(target_site)
        setup.flush()
        target_site_id = target_site.id
        setup.commit()
    new_id = str(uuid4())
    with Session(pg_engine) as session:
        before_audit = session.scalar(select(func.count()).select_from(AuditEvent))
        draft = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="FOREIGN-CHILD-CAPA", notes="independent owner draft",
        )
        session.add(draft)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Physical line/initial Case autoflushed foreign CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                if operation == "physical_line":
                    SERVICE.create_production_line_master(
                        session, site_id=target_site_id, production_line_id=new_id,
                        code="SYNTH-LINE", effective_from=DAY, effective_to=None,
                        physical_identity_evidence_reference="SYNTHETIC-SOURCE",
                        reason="synthetic isolated line registration", user=USER,
                    )
                else:
                    SERVICE.create_initial_inspection_case(
                        session, site_id=target_site_id, case_id=new_id,
                        gxp_type="GMP", production_line_id=None,
                        inspection_type="Mới", applicable_standard="WHO-GMP",
                        reason="synthetic initial inspection", user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert draft in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == before_audit
                if operation == "physical_line":
                    assert session.get(ProductionLine, new_id) is None
                else:
                    assert session.get(Case, new_id) is None
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["physical_line", "initial_case"])
def test_facility_child_create_allows_foreign_noop_dirty_case(pg_engine, operation):
    """An unchanged foreign Case marker is not a reason to reject a valid write."""
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as setup:
        owner = Company(legal_name=f"Synthetic isolated parent {uuid4()}")
        setup.add(owner)
        setup.flush()
        site = Site(company_id=owner.id, site_name="Synthetic empty site")
        setup.add(site)
        setup.flush()
        site_id = site.id
        setup.commit()
    new_id = str(uuid4())
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        foreign.scope_code = foreign.scope_code
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        if operation == "physical_line":
            result = SERVICE.create_production_line_master(
                session, site_id=site_id, production_line_id=new_id,
                code="SYNTH-LINE-NOOP", effective_from=DAY, effective_to=None,
                physical_identity_evidence_reference="SYNTHETIC-SOURCE",
                reason="synthetic no-op control", user=USER,
            )
            assert result["id"] == new_id
        else:
            result = SERVICE.create_initial_inspection_case(
                session, site_id=site_id, case_id=new_id,
                gxp_type="GMP", production_line_id=None,
                inspection_type="Mới", applicable_standard="WHO-GMP",
                reason="synthetic no-op control", user=USER,
            )
            assert result["case_id"] == new_id
        session.commit()
    with Session(pg_engine) as verify:
        if operation == "physical_line":
            assert verify.get(ProductionLine, new_id).site_id == site_id
        else:
            assert verify.get(Case, new_id).site_id == site_id
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == (
                "production_line.create" if operation == "physical_line"
                else "case.create_initial_case"
            )
        )) >= 1


def test_reassessment_case_create_refuses_foreign_pending_capa_before_flush(pg_engine):
    """A new reassessment must not persist another Case's operator draft."""
    foreign_case_id, _ = seed(pg_engine)
    previous_case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        setup.get(Case, previous_case_id).state = CaseState.CLOSED
        setup.commit()
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        draft = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="FOREIGN-REASSESS-CAPA", notes="independent draft",
        )
        session.add(draft)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Reassessment creation autoflushed a foreign CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.create_inspection_case(
                    session, site_id=site_id, gxp_type="GMP",
                    line_code=None, production_line_id=None,
                    applicable_standard="WHO-GMP",
                    reason="synthetic independent reassessment", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert draft in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(Case).where(
                    Case.site_id == site_id
                )) == 1
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_reassessment_case_create_accepts_foreign_noop_marker(pg_engine):
    """A harmless foreign Case identity dirty marker is not a separate write."""
    foreign_case_id, _ = seed(pg_engine)
    previous_case_id, site_id = seed(pg_engine)
    with Session(pg_engine) as setup:
        setup.get(Case, previous_case_id).state = CaseState.CLOSED
        setup.commit()
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        foreign.scope_code = foreign.scope_code
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        result = SERVICE.create_inspection_case(
            session, site_id=site_id, gxp_type="GMP", line_code=None,
            production_line_id=None, applicable_standard="WHO-GMP",
            reason="synthetic no-op reassessment", user=USER,
        )
        assert result["case_id"] != previous_case_id
        assert result["site_id"] == site_id
        session.commit()
    with Session(pg_engine) as verify:
        reassessment = verify.get(Case, result["case_id"])
        assert reassessment.site_id == site_id
        assert reassessment.inspection_type == "Tái"
        assert verify.scalar(select(func.count()).select_from(Case).where(
            Case.site_id == site_id
        )) == 2
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "case.create_reassessment_case"
        )) >= 1


def _seed_structured_evaluation_scope(pg_engine):
    case_id, _ = seed(pg_engine)
    with Session(pg_engine) as setup:
        taxonomy = EvaluationScopeTaxonomyVersion(
            taxonomy_content_sha256=uuid4().hex * 2,
            source_workbook_sha256=uuid4().hex * 2,
            schema_version="evaluation-scope-taxonomy/v1",
        )
        setup.add(taxonomy)
        setup.flush()
        node = EvaluationScopeTaxonomyNode(
            taxonomy_version_id=taxonomy.id, gxp_type="GMP",
            source_name="PVCN_GMP", node_key="1", description="Synthetic GMP scope",
            source_order=1, source_excel_row=4,
        )
        setup.add(node)
        setup.flush()
        scope = CaseEvaluationScope(
            case_id=case_id, taxonomy_version_id=taxonomy.id,
            source_classification="STRUCTURED_VALID",
            raw_legacy_value="Synthetic structured source",
        )
        setup.add(scope)
        setup.commit()
        return case_id, scope.id, scope.row_version, node.id


def _replacement_evaluation_scope_block(node_id):
    return [{
        "name": "Synthetic replacement block", "note": None,
        "selections": [{"taxonomy_node_id": node_id, "custom_description": "Verified"}],
    }]


def test_evaluation_scope_replace_refuses_foreign_capa_before_any_flush(pg_engine):
    """Aggregate replace may not silently persist an independent operator CAPA."""
    case_id, scope_id, token, node_id = _seed_structured_evaluation_scope(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        before_audits = session.scalar(select(func.count()).select_from(AuditEvent))
        draft = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="FOREIGN-SCOPE-CAPA", notes="independent draft",
        )
        session.add(draft)
        flushes = []

        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Evaluation scope replacement autoflushed foreign CAPA")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.upsert_evaluation_scope(
                    session, case_id=case_id, expected_version=token,
                    limitation_text="new limitation",
                    blocks=_replacement_evaluation_scope_block(node_id),
                    reason="synthetic isolated replacement", user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert draft in session.new
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(CapaCycle).where(
                    CapaCycle.case_id == foreign_case_id
                )) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == before_audits
                assert session.scalar(select(func.count()).select_from(CaseEvaluationScopeBlock).where(
                    CaseEvaluationScopeBlock.case_evaluation_scope_id == scope_id
                )) == 0
                assert session.scalar(select(CaseEvaluationScope.row_version).where(
                    CaseEvaluationScope.id == scope_id
                )) == token
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_evaluation_scope_replace_preserves_dirty_cached_target_before_refresh(pg_engine):
    """populate_existing must not erase uncommitted edits to the exact Scope."""
    case_id, scope_id, token, node_id = _seed_structured_evaluation_scope(pg_engine)
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        cached = session.get(CaseEvaluationScope, scope_id)
        cached.limitation_text = "operator draft; do not discard"
        assert session.is_modified(cached, include_collections=False)
        # Keep the owner draft pending until the canonical mutation begins.
        # A COUNT query here would itself autoflush and invalidate this probe.
        with pytest.raises(HTTPException) as blocked:
            with session.no_autoflush:
                SERVICE.upsert_evaluation_scope(
                    session, case_id=case_id, expected_version=token,
                    limitation_text="replacement", blocks=_replacement_evaluation_scope_block(node_id),
                    reason="synthetic dirty owner protection", user=USER,
                )
        assert blocked.value.status_code == 409
        assert "uncommitted" in str(blocked.value.detail).lower()
        assert cached.limitation_text == "operator draft; do not discard"
        assert session.is_modified(cached, include_collections=False)
        with session.no_autoflush:
            assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
            assert session.scalar(select(func.count()).select_from(CaseEvaluationScopeBlock).where(
                CaseEvaluationScopeBlock.case_evaluation_scope_id == scope_id
            )) == 0
        session.rollback()


def test_evaluation_scope_replace_allows_foreign_noop_marker_and_audits(pg_engine):
    """No-op foreign ORM dirty markers are not independent SQL writes."""
    case_id, scope_id, token, node_id = _seed_structured_evaluation_scope(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        foreign = session.get(Case, foreign_case_id)
        foreign.scope_code = foreign.scope_code
        assert foreign in session.dirty
        assert not session.is_modified(foreign, include_collections=True)
        result = SERVICE.upsert_evaluation_scope(
            session, case_id=case_id, expected_version=token,
            limitation_text="new limitation", blocks=_replacement_evaluation_scope_block(node_id),
            reason="synthetic valid aggregate replace", user=USER,
        )
        assert result["row_version"] > token
        session.commit()
    with Session(pg_engine) as verify:
        scope = verify.get(CaseEvaluationScope, scope_id)
        assert scope.limitation_text == "new limitation"
        assert scope.row_version == result["row_version"]
        assert verify.scalar(select(func.count()).select_from(CaseEvaluationScopeBlock).where(
            CaseEvaluationScopeBlock.case_evaluation_scope_id == scope_id
        )) == 1
        assert verify.scalar(select(func.count()).select_from(CaseEvaluationScopeSelection)) >= 1
        assert verify.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "case.evaluation_scope.update"
        )) >= 1


# Company/Site master-correction vertical slice. Existing identity and ownership
# never change; persisted field snapshots are mandatory update preconditions.
def _seed_editable_facility(pg_engine):
    with Session(pg_engine) as session:
        company = Company(
            legal_name="Original legal name", legal_address="Registered address A",
            english_name="Original EN", short_name="ORIG", legal_address_en=None,
            is_inactive=False,
        )
        session.add(company)
        session.flush()
        site = Site(
            company_id=company.id, site_name="Factory A",
            site_address="Factory registered address A", province_name="Hà Nội",
            short_name="A", site_name_en=None, site_address_en=None,
        )
        session.add(site)
        session.commit()
        return company.id, site.id


def _company_edit_snapshot(company):
    return {key: getattr(company, key) for key in (
        "legal_name", "legal_address", "english_name", "short_name",
        "legal_address_en", "is_inactive",
    )}


def _site_edit_snapshot(site):
    return {key: getattr(site, key) for key in (
        "company_id", "site_name", "site_address", "site_name_en",
        "site_address_en", "province_name", "short_name",
    )}


def test_facility_master_company_and_site_edit_canonical_readback(pg_engine):
    company_id, site_id = _seed_editable_facility(pg_engine)
    with Session(pg_engine) as session:
        company_before = session.get(Company, company_id)
        site_before = session.get(Site, site_id)
        company_snapshot = _company_edit_snapshot(company_before)
        site_snapshot = _site_edit_snapshot(site_before)
    with Session(pg_engine) as session:
        company = SERVICE.update_company_master(
            session, company_id=company_id, expected=company_snapshot,
            changes={"legal_name": "Updated legal name", "legal_address": "Registered address B"},
            reason="Reviewed company registry correction", user=USER,
        )
        site = SERVICE.update_site_master(
            session, site_id=site_id, expected=site_snapshot,
            changes={"site_address": "Updated actual registered site address",
                     "province_name": "Đà Nẵng"},
            reason="Reviewed registered site correction", user=USER,
        )
        session.commit()
    assert company["id"] == company_id
    assert site["id"] == site_id
    assert site["company_id"] == company_id
    assert company["audit_event_id"] != site["audit_event_id"]
    with Session(pg_engine) as verify:
        persisted_company = verify.get(Company, company_id)
        persisted_site = verify.get(Site, site_id)
        assert persisted_company.legal_name == "Updated legal name"
        assert persisted_company.legal_address == "Registered address B"
        assert persisted_site.site_address == "Updated actual registered site address"
        assert persisted_site.province_name == "Đà Nẵng"
        assert persisted_site.company_id == company_id
        audit_actions = set(verify.scalars(
            select(AuditEvent.action).where(AuditEvent.entity_id.in_([company_id, site_id]))
        ))
        assert {"company.update", "site.update"} <= audit_actions


def test_facility_master_edit_rejects_stale_snapshot_without_writes(pg_engine):
    company_id, site_id = _seed_editable_facility(pg_engine)
    with Session(pg_engine) as session:
        old_company = _company_edit_snapshot(session.get(Company, company_id))
        old_site = _site_edit_snapshot(session.get(Site, site_id))
    with Session(pg_engine) as session:
        SERVICE.update_company_master(
            session, company_id=company_id, expected=old_company,
            changes={"legal_address": "Registry corrected"}, reason="First review", user=USER,
        )
        SERVICE.update_site_master(
            session, site_id=site_id, expected=old_site,
            changes={"site_address": "Address corrected"}, reason="First review", user=USER,
        )
        session.commit()
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        with pytest.raises(HTTPException) as company_conflict:
            SERVICE.update_company_master(
                session, company_id=company_id, expected=old_company,
                changes={"short_name": "STALE"}, reason="Stale edit", user=USER,
            )
        assert company_conflict.value.status_code == 409
        with pytest.raises(HTTPException) as site_conflict:
            SERVICE.update_site_master(
                session, site_id=site_id, expected=old_site,
                changes={"province_name": "Hà Nội"}, reason="Stale edit", user=USER,
            )
        assert site_conflict.value.status_code == 409
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        assert session.get(Company, company_id).short_name == "ORIG"
        assert session.get(Site, site_id).province_name == "Hà Nội"


def test_facility_master_edit_rejects_foreign_session_draft_before_query(pg_engine):
    company_id, site_id = _seed_editable_facility(pg_engine)
    foreign_id, _ = seed(pg_engine)
    with Session(pg_engine) as setup:
        company_snapshot = _company_edit_snapshot(setup.get(Company, company_id))
        site_snapshot = _site_edit_snapshot(setup.get(Site, site_id))
    for operation, kwargs in (
        ("update_company_master", {
            "company_id": company_id, "expected": company_snapshot,
            "changes": {"legal_name": "Unexpected"}, "reason": "Review",
        }),
        ("update_site_master", {
            "site_id": site_id, "expected": site_snapshot,
            "changes": {"site_name": "Unexpected"}, "reason": "Review",
        }),
    ):
        with Session(pg_engine) as session:
            pending = CapaCycle(case_id=foreign_id, round_no=1, requested_on=DAY,
                                incoming_reference="INDEPENDENT", notes="draft")
            session.add(pending)
            flushed = []
            def forbid_flush(*_):
                flushed.append(True)
                raise AssertionError("Foreign CAPA must not flush in master correction")
            event.listen(session, "before_flush", forbid_flush)
            try:
                with pytest.raises(HTTPException) as blocked:
                    getattr(SERVICE, operation)(session, user=USER, **kwargs)
                assert blocked.value.status_code == 409
                assert "uncommitted" in str(blocked.value.detail).lower()
                assert not flushed and pending in session.new
            finally:
                event.remove(session, "before_flush", forbid_flush)
                session.rollback()


def test_facility_master_edit_rejects_unreviewed_ownership_change_and_empty_changes(pg_engine):
    company_id, site_id = _seed_editable_facility(pg_engine)
    with Session(pg_engine) as session:
        company_snapshot = _company_edit_snapshot(session.get(Company, company_id))
        site_snapshot = _site_edit_snapshot(session.get(Site, site_id))
        for changes in ({"company_id": str(uuid4())}, {"legacy_site_id": 1234}, {}):
            with pytest.raises(HTTPException) as blocked:
                SERVICE.update_site_master(
                    session, site_id=site_id, expected=site_snapshot,
                    changes=changes, reason="Review", user=USER,
                )
            assert blocked.value.status_code == 422
        with pytest.raises(HTTPException) as blocked:
            SERVICE.update_company_master(
                session, company_id=company_id, expected=company_snapshot,
                changes={"is_inactive": True}, reason="Review", user=USER,
            )
        assert blocked.value.status_code == 422
        with pytest.raises(HTTPException) as blocked:
            SERVICE.update_site_master(
                session, site_id=site_id, expected=site_snapshot,
                changes={"site_address": "  "}, reason="Review", user=USER,
            )
        assert blocked.value.status_code == 422


def test_http_facility_master_correction_get_patch_get_and_rbac(pg_engine):
    company_id, site_id = _seed_editable_facility(pg_engine)
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: USER

    async def request(method, path, payload=None):
        body = b"" if payload is None else json.dumps(payload).encode()
        messages = []
        received = False
        async def receive():
            nonlocal received
            if not received:
                received = True
                return {"type": "http.request", "body": body, "more_body": False}
            await asyncio.Future()
        async def send(message):
            messages.append(message)
        await app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
            "query_string": b"", "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345), "server": ("localhost", 80),
            "root_path": "",
        }, receive, send)
        status = next(item["status"] for item in messages if item["type"] == "http.response.start")
        response_body = b"".join(item.get("body", b"") for item in messages
                                  if item["type"] == "http.response.body")
        return status, json.loads(response_body)

    async def scenario():
        c_status, company = await request("GET", f"/companies/{company_id}")
        s_status, site = await request("GET", f"/sites/{site_id}")
        assert c_status == s_status == 200, (company, site)
        assert company["legal_name"] == "Original legal name"
        assert site["company_id"] == company_id
        company_precondition = _company_edit_snapshot(type("Row", (), company)())
        site_precondition = _site_edit_snapshot(type("Row", (), site)())
        c_status, edited_company = await request("PATCH", f"/companies/{company_id}", {
            "expected": company_precondition,
            "changes": {"legal_name": "Regulator reviewed legal name"},
            "reason": "Verified name correction",
        })
        assert c_status == 200, edited_company
        assert edited_company["legal_name"] == "Regulator reviewed legal name"
        assert edited_company["audit_event_id"]
        s_status, edited_site = await request("PATCH", f"/sites/{site_id}", {
            "expected": site_precondition,
            "changes": {"site_address": "Verified registered site address"},
            "reason": "Verified address correction",
        })
        assert s_status == 200, edited_site
        assert edited_site["site_address"] == "Verified registered site address"
        c_status, c_after = await request("GET", f"/companies/{company_id}")
        s_status, s_after = await request("GET", f"/sites/{site_id}")
        assert c_status == s_status == 200
        assert c_after["legal_name"] == "Regulator reviewed legal name"
        assert s_after["site_address"] == "Verified registered site address"
        assert s_after["company_id"] == company_id

        c_status, stale = await request("PATCH", f"/companies/{company_id}", {
            "expected": company_precondition, "changes": {"short_name": "STALE"},
            "reason": "Stale operator tab",
        })
        assert c_status == 409, stale
        s_status, forbidden_field = await request("PATCH", f"/sites/{site_id}", {
            "expected": site_precondition,
            "changes": {"company_id": str(uuid4())}, "reason": "Attempt ownership move",
        })
        assert s_status == 422, forbidden_field

        app.dependency_overrides[get_authenticated_user] = lambda: build_authenticated_user(
            "facility-reader", "reader", permissions=ROLE_PERMISSIONS["reader"],
        )
        c_status, denied = await request("PATCH", f"/companies/{company_id}", {
            "expected": company_precondition,
            "changes": {"legal_name": "Unauthorized"}, "reason": "Unauthorized",
        })
        assert c_status == 403, denied
        s_status, denied = await request("PATCH", f"/sites/{site_id}", {
            "expected": site_precondition,
            "changes": {"site_name": "Unauthorized"}, "reason": "Unauthorized",
        })
        assert s_status == 403, denied

    asyncio.run(scenario())


def _seed_qdkt_history(pg_engine):
    from backend.app.db.models.phase1 import InspectionPlan, InspectionDecision
    case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        plan = InspectionPlan(case_id=case_id)
        session.add(plan)
        session.flush()
        first = InspectionDecision(
            inspection_plan_id=plan.id, ordinal=1,
            reference="11/QDKT", decision_on=DAY, legacy_raw="11/QDKT 01/10/2026",
        )
        session.add(first)
        session.flush()
        second = InspectionDecision(
            inspection_plan_id=plan.id, ordinal=2,
            reference="12/QDKT", decision_on=DAY,
            legacy_raw="12/QDKT 01/10/2026",
            relation_type="REPLACES", related_decision_id=first.id,
        )
        session.add(second)
        session.commit()
        return case_id, plan.id, first.id, second.id


def test_qdkt_history_case_owned_chain_and_ambiguous_legacy(pg_engine):
    from backend.app.db.models.phase1 import InspectionDecision
    from backend.app.document.inspection_qd_kt_decision_history import read_case_qdkt_decision_history
    case_id, plan_id, first_id, second_id = _seed_qdkt_history(pg_engine)
    foreign_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        result = read_case_qdkt_decision_history(session, case_id=case_id)
        assert result["case_id"] == case_id and result["inspection_plan_id"] == plan_id
        assert result["source_status"] == "EXPLICIT_REPLACEMENT_CHAIN"
        assert result["latest_source_decision_id"] == second_id
        assert result["legal_issuance_verified"] is False
        assert result["ready_to_render"] is False
        assert [item["decision_id"] for item in result["decisions"]] == [first_id, second_id]
        assert result["decisions"][1]["related_decision_id"] == first_id
        assert result["decisions"][1]["relation_type"] == "REPLACES"
        missing = read_case_qdkt_decision_history(session, case_id=foreign_id)
        assert missing["source_status"] == "NO_INSPECTION_PLAN"
        assert missing["latest_source_decision_id"] is None
        with pytest.raises(HTTPException) as not_found:
            read_case_qdkt_decision_history(session, case_id=str(uuid4()))
        assert not_found.value.status_code == 404
    with Session(pg_engine) as session:
        session.query(InspectionDecision).filter(InspectionDecision.id == second_id).update(
            {"related_decision_id": None, "relation_type": None},
        )
        session.commit()
    with Session(pg_engine) as session:
        ambiguous = read_case_qdkt_decision_history(session, case_id=case_id)
        assert ambiguous["source_status"] == "LINEAGE_BLOCKED"
        assert ambiguous["blocked_reason"] == "DECISION_REPLACEMENT_LINEAGE_AMBIGUOUS"
        assert ambiguous["latest_source_decision_id"] is None
        assert len(ambiguous["decisions"]) == 2


def test_qdkt_history_does_not_flush_or_overwrite_operator_drafts(pg_engine):
    from backend.app.db.models.phase1 import InspectionDecision
    from backend.app.document.inspection_qd_kt_decision_history import read_case_qdkt_decision_history
    case_id, _, first_id, second_id = _seed_qdkt_history(pg_engine)
    with Session(pg_engine) as session:
        cached = session.get(InspectionDecision, first_id)
        cached.reference = "Operator-uncommitted-reference"
        pending = CapaCycle(
            case_id=case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING", notes="Separate CAPA intent",
        )
        session.add(pending)
        def fail_flush(*_):
            raise AssertionError("History GET may not flush independent drafts")
        event.listen(session, "before_flush", fail_flush)
        try:
            history = read_case_qdkt_decision_history(session, case_id=case_id)
            assert history["decisions"][0]["reference"] == "11/QDKT"
            assert history["latest_source_decision_id"] == second_id
            assert cached.reference == "Operator-uncommitted-reference"
            assert pending in session.new
        finally:
            event.remove(session, "before_flush", fail_flush)
            session.rollback()


def test_qdkt_history_http_get_reader_and_wrong_case(pg_engine):
    from backend.app.db.models.phase1 import InspectionDecision
    case_id, _, first_id, second_id = _seed_qdkt_history(pg_engine)
    other_id, _ = seed(pg_engine)
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: build_authenticated_user(
        "qdkt-reader", "reader", permissions=ROLE_PERMISSIONS["reader"],
    )

    async def request(case_key):
        messages = []
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(message):
            messages.append(message)
        path = f"/cases/{case_key}/documents/inspection-qd-kt/decision-history"
        await app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
            "query_string": b"", "headers": [], "client": ("127.0.0.1", 12345),
            "server": ("localhost", 80), "root_path": "",
        }, receive, send)
        status = next(x["status"] for x in messages if x["type"] == "http.response.start")
        body = b"".join(x.get("body", b"") for x in messages if x["type"] == "http.response.body")
        return status, json.loads(body)

    async def scenario():
        status, history = await request(case_id)
        assert status == 200, history
        assert history["latest_source_decision_id"] == second_id
        assert history["legal_issuance_verified"] is False
        assert history["ready_to_render"] is False
        status, other = await request(other_id)
        assert status == 200 and other["decisions"] == []
        status, missing = await request(str(uuid4()))
        assert status == 404, missing
    asyncio.run(scenario())


def _inspection_team_copy_fixture(pg_engine):
    source_case_id, person_id = _inspection_team_session_fixture(pg_engine)
    target_case_id, _ = seed(pg_engine)
    source = write(
        pg_engine, SERVICE.upsert_inspection_team,
        case_id=source_case_id, expected_version=None,
        members=[_inspection_team_session_member(person_id)],
        reason="Source Case team",
    )
    return source_case_id, target_case_id, source, person_id


def test_copy_inspection_team_from_another_case_preserves_source_and_audits(pg_engine):
    source_case_id, target_case_id, source, person_id = _inspection_team_copy_fixture(pg_engine)
    result = write(
        pg_engine, SERVICE.copy_inspection_team_from_case,
        case_id=target_case_id, source_case_id=source_case_id,
        expected_source_version=source["row_version"], expected_target_version=None,
        reason="Reuse approved proposed team composition",
    )
    assert result["case_id"] == target_case_id
    assert result["team_id"] != source["team_id"]
    assert result["source_case_id"] == source_case_id
    assert result["source_team_id"] == source["team_id"]
    assert result["source_team_version"] == source["row_version"]
    with Session(pg_engine) as session:
        src = session.get(InspectionTeam, source["team_id"])
        dest = session.get(InspectionTeam, result["team_id"])
        assert src.case_id == source_case_id
        assert dest.case_id == target_case_id
        assert src.row_version == source["row_version"]
        source_rows = session.scalars(select(InspectionTeamMember).where(
            InspectionTeamMember.team_id == src.id
        )).all()
        target_rows = session.scalars(select(InspectionTeamMember).where(
            InspectionTeamMember.team_id == dest.id
        )).all()
        assert len(source_rows) == len(target_rows) == 1
        assert source_rows[0].id != target_rows[0].id
        assert source_rows[0].person_id == target_rows[0].person_id == person_id
        assert source_rows[0].role_code == target_rows[0].role_code == "LEADER"
        audit = session.scalar(select(AuditEvent).where(AuditEvent.id == result["audit_event_id"]))
        assert audit.action == "inspection_team.copy_from_case"
        assert source_case_id in audit.payload_redacted
        assert source["team_id"] in audit.payload_redacted
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == dest.id,
            AuditEvent.action == "inspection_team.copy_from_case",
        )) == 1


def test_copy_inspection_team_rejects_stale_source_and_target(pg_engine):
    source_case_id, target_case_id, source, person_id = _inspection_team_copy_fixture(pg_engine)
    first = write(
        pg_engine, SERVICE.copy_inspection_team_from_case,
        case_id=target_case_id, source_case_id=source_case_id,
        expected_source_version=source["row_version"], expected_target_version=None,
        reason="First copy",
    )
    with Session(pg_engine) as session:
        before = session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_team.copy_from_case"
        ))
    for source_version, target_version in (
        (source["row_version"] + 1, first["row_version"]),
        (source["row_version"], None),
        (source["row_version"], first["row_version"] + 1),
    ):
        with Session(pg_engine) as session:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.copy_inspection_team_from_case(
                    session, case_id=target_case_id, source_case_id=source_case_id,
                    expected_source_version=source_version,
                    expected_target_version=target_version,
                    reason="Stale operator selection", user=USER,
                )
            assert blocked.value.status_code == 409
            session.rollback()
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_team.copy_from_case"
        )) == before


def test_copy_inspection_team_blocks_missing_source_terminal_and_same_case(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    for src in (str(uuid4()), target_case_id):
        with Session(pg_engine) as session:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.copy_inspection_team_from_case(
                    session, case_id=target_case_id, source_case_id=src,
                    expected_source_version=source["row_version"],
                    expected_target_version=None, reason="Invalid source", user=USER,
                )
            assert blocked.value.status_code in (404, 422)
    transition(pg_engine, target_case_id, "cancelled")
    with Session(pg_engine) as session:
        with pytest.raises(HTTPException) as blocked:
            SERVICE.copy_inspection_team_from_case(
                session, case_id=target_case_id, source_case_id=source_case_id,
                expected_source_version=source["row_version"],
                expected_target_version=None, reason="Closed target", user=USER,
            )
        assert blocked.value.status_code == 409


def test_copy_inspection_team_refuses_pending_foreign_draft_before_flush(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="FOREIGN-DRAFT", notes="Keep source independent",
        )
        session.add(pending)
        attempts = []
        def forbid_flush(*_):
            attempts.append(True)
            raise AssertionError("Foreign pending draft was flushed during team copy")
        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.copy_inspection_team_from_case(
                    session, case_id=target_case_id, source_case_id=source_case_id,
                    expected_source_version=source["row_version"],
                    expected_target_version=None, reason="Copy", user=USER,
                )
            assert blocked.value.status_code == 409
            assert pending in session.new and not attempts
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_copy_inspection_team_http_post_and_canonical_readback(pg_engine):
    source_case_id, target_case_id, source, person_id = _inspection_team_copy_fixture(pg_engine)
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: USER

    async def request(path, body):
        messages = []
        received = False
        encoded = json.dumps(body).encode()
        async def receive():
            nonlocal received
            if not received:
                received = True
                return {"type": "http.request", "body": encoded, "more_body": False}
            await asyncio.Future()
        async def send(message):
            messages.append(message)
        await app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "POST", "scheme": "http", "path": path, "raw_path": path.encode(),
            "query_string": b"", "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345), "server": ("localhost", 80),
            "root_path": "",
        }, receive, send)
        status = next(x["status"] for x in messages if x["type"] == "http.response.start")
        raw = b"".join(x.get("body", b"") for x in messages if x["type"] == "http.response.body")
        return status, json.loads(raw)
    async def scenario():
        payload = {
            "source_case_id": source_case_id,
            "expected_source_version": source["row_version"],
            "expected_target_version": None,
            "reason": "Approved operator team selection",
        }
        status, copied = await request(
            f"/cases/{target_case_id}/team/copy-from-case", payload,
        )
        assert status == 200, copied
        assert copied["source_case_id"] == source_case_id
        assert copied["source_team_id"] == source["team_id"]
        assert copied["case_id"] == target_case_id
        assert copied["members"][0]["person_id"] == person_id
        assert copied["audit_event_id"]

        status, stale = await request(
            f"/cases/{target_case_id}/team/copy-from-case", payload,
        )
        assert status == 409, stale
        app.dependency_overrides[get_authenticated_user] = lambda: build_authenticated_user(
            "readonly-operator", "reader", permissions=ROLE_PERMISSIONS["reader"],
        )
        status, denied = await request(
            f"/cases/{target_case_id}/team/copy-from-case",
            {**payload, "expected_target_version": copied["row_version"]},
        )
        assert status == 403, denied
    asyncio.run(scenario())
    with Session(pg_engine) as session:
        target = session.scalar(select(InspectionTeam).where(
            InspectionTeam.case_id == target_case_id
        ))
        assert target is not None
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == target.id,
            AuditEvent.action == "inspection_team.copy_from_case",
        )) == 1


def test_competing_copy_inspection_team_only_one_mutation_and_audit(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    barrier = Barrier(2)
    def attempt():
        barrier.wait()
        try:
            result = write(
                pg_engine, SERVICE.copy_inspection_team_from_case,
                case_id=target_case_id, source_case_id=source_case_id,
                expected_source_version=source["row_version"],
                expected_target_version=None, reason="Concurrent team reuse",
            )
            return ("ok", result["team_id"])
        except HTTPException as exc:
            return ("blocked", exc.status_code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(outcome[0] for outcome in outcomes) == ["blocked", "ok"]
    assert next(x[1] for x in outcomes if x[0] == "blocked") == 409
    with Session(pg_engine) as session:
        target_team = session.scalar(select(InspectionTeam).where(
            InspectionTeam.case_id == target_case_id
        ))
        assert target_team is not None
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == target_team.id,
            AuditEvent.action == "inspection_team.copy_from_case",
        )) == 1
        assert session.scalar(select(func.count()).select_from(InspectionTeamMember).where(
            InspectionTeamMember.team_id == target_team.id
        )) == 1


def test_copy_inspection_team_fails_closed_after_source_team_changed(pg_engine):
    source_case_id, target_case_id, source, person_id = _inspection_team_copy_fixture(pg_engine)
    newer = write(
        pg_engine, SERVICE.upsert_inspection_team,
        case_id=source_case_id, expected_version=source["row_version"],
        members=[_inspection_team_session_member(person_id)],
        reason="Source composition re-reviewed",
    )
    assert newer["row_version"] > source["row_version"]
    with Session(pg_engine) as session:
        with pytest.raises(HTTPException) as blocked:
            SERVICE.copy_inspection_team_from_case(
                session, case_id=target_case_id, source_case_id=source_case_id,
                expected_source_version=source["row_version"],
                expected_target_version=None, reason="Obsolete source", user=USER,
            )
        assert blocked.value.status_code == 409
        assert session.scalar(select(func.count()).select_from(InspectionTeam).where(
            InspectionTeam.case_id == target_case_id
        )) == 0


def test_copy_inspection_team_never_borrows_unresolved_legacy_member(pg_engine):
    source_case_id, _ = seed(pg_engine)
    target_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        source = InspectionTeam(case_id=source_case_id, display_text="Legacy team only")
        session.add(source)
        session.flush()
        session.add(InspectionTeamMember(
            team_id=source.id, identity_kind="LEGACY_PERSON",
            display_name="Unresolved historical delegate", legacy_source_token="LEGACY-NAME",
            role_code="LEADER", role_label="Trưởng đoàn", sort_order=1,
        ))
        session.commit()
        source_version = source.row_version
    with Session(pg_engine) as session:
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_team.copy_from_case"
        ))
        with pytest.raises(HTTPException) as blocked:
            SERVICE.copy_inspection_team_from_case(
                session, case_id=target_case_id, source_case_id=source_case_id,
                expected_source_version=source_version, expected_target_version=None,
                reason="Attempt copy legacy roster", user=USER,
            )
        assert blocked.value.status_code == 409
        assert "safe" in str(blocked.value.detail).lower()
        assert session.scalar(select(func.count()).select_from(InspectionTeam).where(
            InspectionTeam.case_id == target_case_id
        )) == 0
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "inspection_team.copy_from_case"
        )) == audit_before


def test_inspection_team_copy_preview_includes_both_canonical_case_owners(pg_engine):
    source_case_id, target_case_id, source, person_id = _inspection_team_copy_fixture(pg_engine)
    with Session(pg_engine) as session:
        result = SERVICE.get_inspection_team_copy_preview(
            session, case_id=target_case_id, source_case_id=source_case_id, user=USER,
        )
        assert result["copy_available"] is True
        assert result["blocked_reason_code"] is None
        assert result["source_case"]["case_id"] == source_case_id
        assert result["target_case"]["case_id"] == target_case_id
        assert result["source_case"]["site_id"] != result["target_case"]["site_id"]
        assert result["source_case"]["gxp_type"] == "GMP"
        assert result["source_case"]["site_name"]
        assert result["target_case"]["site_name"]
        assert result["source_team_id"] == source["team_id"]
        assert result["expected_source_version"] == source["row_version"]
        assert result["expected_target_version"] is None
        assert len(result["members"]) == 1
        assert result["members"][0]["person_id"] == person_id
        assert result["members"][0]["identity_status"] == "resolved"
        assert result["members"][0]["display_name"] == "Synthetic inspection operator"
        assert result["legal_issuance_verified"] is False
        assert result["qdkt_render_available"] is False
    first = write(
        pg_engine, SERVICE.copy_inspection_team_from_case,
        case_id=target_case_id, source_case_id=source_case_id,
        expected_source_version=source["row_version"],
        expected_target_version=None, reason="Previewed source team",
    )
    with Session(pg_engine) as session:
        result = SERVICE.get_inspection_team_copy_preview(
            session, case_id=target_case_id, source_case_id=source_case_id, user=USER,
        )
        assert result["copy_available"] is True
        assert result["expected_target_version"] == first["row_version"]
        assert result["target_team_id"] == first["team_id"]


def test_inspection_team_copy_preview_never_borrows_legacy_identity(pg_engine):
    source_case_id, _ = seed(pg_engine)
    target_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        team = InspectionTeam(case_id=source_case_id, display_text="Historical unverified roster")
        session.add(team)
        session.flush()
        session.add(InspectionTeamMember(
            team_id=team.id, identity_kind="LEGACY_PERSON",
            display_name="Historical text only", role_code="LEADER",
            sort_order=1, legacy_source_token="LEGACY-1",
        ))
        legacy_team_id = team.id
        session.commit()
    with Session(pg_engine) as session:
        result = SERVICE.get_inspection_team_copy_preview(
            session, case_id=target_case_id, source_case_id=source_case_id, user=USER,
        )
        assert result["copy_available"] is False
        assert result["blocked_reason_code"] == "contains_legacy_person"
        assert result["source_team_id"] == legacy_team_id
        assert result["members"][0]["identity_status"] == "unresolved"
        assert result["expected_source_version"] is None
    with Session(pg_engine) as session:
        unavailable = SERVICE.get_inspection_team_copy_preview(
            session, case_id=target_case_id, source_case_id=str(uuid4()), user=USER,
        )
        assert unavailable["copy_available"] is False
        assert unavailable["blocked_reason_code"] == "source_case_not_found"


def test_inspection_team_copy_preview_target_terminal_or_source_missing(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    transition(pg_engine, target_case_id, "cancelled")
    with Session(pg_engine) as session:
        data = SERVICE.get_inspection_team_copy_preview(
            session, case_id=target_case_id, source_case_id=source_case_id, user=USER,
        )
        assert data["copy_available"] is False
        assert data["blocked_reason_code"] == "target_case_terminal"
        assert data["expected_source_version"] == source["row_version"]
    with Session(pg_engine) as session:
        with pytest.raises(HTTPException) as error:
            SERVICE.get_inspection_team_copy_preview(
                session, case_id=str(uuid4()), source_case_id=source_case_id, user=USER,
            )
        assert error.value.status_code == 404


def test_inspection_team_copy_preview_no_autoflush_or_tracked_draft_mutation(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        source_team = session.get(InspectionTeam, source["team_id"])
        source_team.row_version += 9
        pending = CapaCycle(
            case_id=foreign_case_id, round_no=1, requested_on=DAY,
            incoming_reference="PENDING-SEPARATE-CAPA",
        )
        session.add(pending)
        attempts = []
        def forbid_flush(*_):
            attempts.append(True)
            raise AssertionError("GET preview must never flush caller draft")
        event.listen(session, "before_flush", forbid_flush)
        try:
            data = SERVICE.get_inspection_team_copy_preview(
                session, case_id=target_case_id, source_case_id=source_case_id, user=USER,
            )
            assert data["expected_source_version"] == source["row_version"]
            assert data["copy_available"] is True
            assert source_team.row_version == source["row_version"] + 9
            assert pending in session.new and not attempts
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_inspection_team_copy_preview_http_auth_and_no_mutation(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: USER

    async def request():
        messages = []
        path = f"/cases/{target_case_id}/team/copy-preview"
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(msg):
            messages.append(msg)
        await app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
            "query_string": f"source_case_id={source_case_id}".encode(),
            "headers": [], "client": ("127.0.0.1", 12345),
            "server": ("localhost", 80), "root_path": "",
        }, receive, send)
        status = next(x["status"] for x in messages if x["type"] == "http.response.start")
        raw = b"".join(x.get("body", b"") for x in messages if x["type"] == "http.response.body")
        return status, json.loads(raw)

    with Session(pg_engine) as session:
        count_before = session.scalar(select(func.count()).select_from(AuditEvent))
    async def scenario():
        status, data = await request()
        assert status == 200, data
        assert data["expected_source_version"] == source["row_version"]
        assert data["source_team_id"] == source["team_id"]
        app.dependency_overrides[get_authenticated_user] = lambda: build_authenticated_user(
            "qdkt-reader", "reader", permissions=ROLE_PERMISSIONS["reader"],
        )
        status, denied = await request()
        assert status == 403, denied
    asyncio.run(scenario())
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == count_before


def test_inspection_team_copy_preview_blocks_source_with_invalid_role(pg_engine):
    source_case_id, target_case_id, source, _ = _inspection_team_copy_fixture(pg_engine)
    with Session(pg_engine) as session:
        member = session.scalar(select(InspectionTeamMember).where(
            InspectionTeamMember.team_id == source["team_id"]
        ))
        member.role_code = None  # Imported incomplete historical role, legal in expand schema.
        session.commit()
    with Session(pg_engine) as session:
        data = SERVICE.get_inspection_team_copy_preview(
            session, case_id=target_case_id, source_case_id=source_case_id, user=USER,
        )
        assert data["copy_available"] is False
        assert data["blocked_reason_code"] == "source_team_structure_invalid"
        assert data["expected_source_version"] is None
        assert data["members"][0]["identity_status"] == "resolved"


def test_qdkt_history_reads_case_plan_and_decisions_in_one_statement(pg_engine):
    from backend.app.document.inspection_qd_kt_decision_history import read_case_qdkt_decision_history

    case_id, plan_id, first_id, second_id = _seed_qdkt_history(pg_engine)
    empty_case_id, _ = seed(pg_engine)
    from backend.app.db.models.phase1 import InspectionPlan
    with Session(pg_engine) as session:
        empty_plan = InspectionPlan(case_id=empty_case_id)
        session.add(empty_plan)
        session.commit()
        empty_plan_id = empty_plan.id
    with Session(pg_engine) as session:
        statements = []

        def record_statement(state):
            if state.is_select:
                statements.append(state.statement)

        event.listen(session, "do_orm_execute", record_statement)
        try:
            history = read_case_qdkt_decision_history(session, case_id=case_id)
            assert len(statements) == 1
            assert history["inspection_plan_id"] == plan_id
            assert history["latest_source_decision_id"] == second_id
            assert [item["decision_id"] for item in history["decisions"]] == [first_id, second_id]
            assert history["legal_issuance_verified"] is False
            assert history["ready_to_render"] is False

            statements.clear()
            empty = read_case_qdkt_decision_history(session, case_id=empty_case_id)
            assert len(statements) == 1
            assert empty["inspection_plan_id"] == empty_plan_id
            assert empty["source_status"] == "NO_DECISIONS"
            assert empty["decisions"] == []
        finally:
            event.remove(session, "do_orm_execute", record_statement)



def test_qdkt_preparation_independent_versioned_and_case_owned(pg_engine):
    from backend.app.db.models.phase1 import QdKtPreparation, InspectionDecision, QdKtDraftRosterSnapshot, QdKtIssuedRoster, DocumentVersion

    case_id, _ = seed(pg_engine)
    other_id, _ = seed(pg_engine)
    key, second_key = str(uuid4()), str(uuid4())
    def save(**overrides):
        args = dict(case_id=case_id, preparation_id=key, purpose="INITIAL",
                    notes="Draft only", expected_version=None, reason="Prepare QDKT")
        args.update(overrides)
        return write(pg_engine, SERVICE.save_qdkt_preparation, **args)

    models = (InspectionDecision, QdKtDraftRosterSnapshot, QdKtIssuedRoster, DocumentVersion)
    with Session(pg_engine) as session:
        before = [session.scalar(select(func.count()).select_from(m)) for m in models]
    created = save()
    assert created["preparation_id"] == key
    assert created["legal_issuance_verified"] is False
    assert created["ready_to_render"] is False
    assert save(preparation_id=second_key, purpose="REPLACEMENT")["preparation_id"] == second_key
    with pytest.raises(HTTPException) as duplicate:
        save()
    assert duplicate.value.status_code == 409
    updated = save(expected_version=created["row_version"], notes="Revised draft")
    assert updated["row_version"] > created["row_version"]
    with pytest.raises(HTTPException) as stale:
        save(expected_version=created["row_version"], notes="Stale")
    assert stale.value.status_code == 409
    with pytest.raises(HTTPException) as foreign:
        save(case_id=other_id, expected_version=updated["row_version"])
    assert foreign.value.status_code == 404
    with Session(pg_engine) as session:
        assert len(SERVICE.list_qdkt_preparations(session, case_id=case_id, user=USER)) == 2
        assert SERVICE.list_qdkt_preparations(session, case_id=other_id, user=USER) == []
        assert [session.scalar(select(func.count()).select_from(m)) for m in models] == before
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == key, AuditEvent.action == "qdkt_preparation.save"
        )) == 2
        assert session.get(Case, case_id).state == CaseState.INSPECTION_IN_PROGRESS
        assert session.get(QdKtPreparation, key).notes == "Revised draft"
        session.get(Case, case_id).state = CaseState.CANCELLED
        session.commit()
    with pytest.raises(HTTPException) as terminal:
        save(expected_version=updated["row_version"], notes="Closed")
    assert terminal.value.status_code == 409


def test_qdkt_preparation_permission_and_foreign_session_draft(pg_engine):
    case_id, _ = seed(pg_engine)
    key = str(uuid4())
    reader = build_authenticated_user("qdkt-preparation-reader", "reader", permissions=ROLE_PERMISSIONS["reader"])
    args = dict(case_id=case_id, preparation_id=key, purpose="INITIAL",
                notes="", expected_version=None, reason="Prepare")
    with Session(pg_engine) as session:
        with pytest.raises(HTTPException) as denied:
            SERVICE.save_qdkt_preparation(session, user=reader, **args)
        assert denied.value.status_code == 403
        with pytest.raises(HTTPException) as denied_read:
            SERVICE.list_qdkt_preparations(session, case_id=case_id, user=reader)
        assert denied_read.value.status_code == 403
        pending = CapaCycle(case_id=case_id, round_no=1, requested_on=DAY, notes="Separate intent")
        session.add(pending)
        with pytest.raises(HTTPException) as blocked:
            SERVICE.save_qdkt_preparation(session, user=USER, **args)
        assert blocked.value.status_code == 409
        assert pending in session.new
        assert SERVICE.list_qdkt_preparations(session, case_id=case_id, user=USER) == []
        session.rollback()


def test_qdkt_preparation_http_contract_rejects_issuance_fields():
    from pydantic import ValidationError
    from backend.app.read_models import QdKtPreparationWrite

    payload = dict(purpose="INITIAL", notes="", expected_version=None, reason="Prepare")
    assert QdKtPreparationWrite(**payload).expected_version is None
    for field in ("decision_on", "decision_reference", "document_version_id", "legal_issuance_verified"):
        with pytest.raises(ValidationError):
            QdKtPreparationWrite(**payload, **{field: "not allowed"})
    with pytest.raises(ValidationError):
        QdKtPreparationWrite(**dict(payload, expected_version=True))


def test_qdkt_preparation_capture_is_explicit_and_independent(pg_engine):
    from backend.app.db.models.phase1 import InspectionTeamParticipantCatalog
    case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        first = InspectionTeamParticipantCatalog(code=str(uuid4()), display_name="First proposed inspector")
        second = InspectionTeamParticipantCatalog(code=str(uuid4()), display_name="Second proposed inspector")
        session.add_all([first, second])
        session.commit()
        first_id, second_id = first.id, second.id

    def team_member(key):
        return dict(identity_kind="ORGANIZATION_REPRESENTATIVE", participant_catalog_id=key,
                    role_code="LEADER", sort_order=1)

    def team_write(key, version):
        return write(pg_engine, SERVICE.upsert_inspection_team, case_id=case_id,
                     expected_version=version, members=[team_member(key)], reason="Team change")

    def preparation():
        return write(pg_engine, SERVICE.save_qdkt_preparation, case_id=case_id,
                     preparation_id=str(uuid4()), purpose="INITIAL", notes="Draft",
                     expected_version=None, reason="Prepare")

    def capture(prep, team):
        return write(pg_engine, SERVICE.change_qdkt_preparation, case_id=case_id,
                     preparation_id=prep["preparation_id"], expected_version=prep["row_version"],
                     expected_team_id=team["team_id"], expected_team_revision=team["row_version"],
                     reason="Capture proposed team")

    one, two = preparation(), preparation()
    assert one["status"] == "PREPARING" and one["members"] == []
    team_a = team_write(first_id, None)
    captured = capture(one, team_a)
    assert captured["row_version"] > one["row_version"]
    assert captured["members"][0]["display_name"] == "First proposed inspector"
    assert capture(captured, team_a) == captured
    team_b = team_write(second_id, team_a["row_version"])
    with pytest.raises(HTTPException) as stale:
        capture(two, team_a)
    assert stale.value.status_code == 409
    other = capture(two, team_b)
    assert other["members"][0]["display_name"] == "Second proposed inspector"
    with Session(pg_engine) as session:
        rows = {row["preparation_id"]: row for row in
                SERVICE.list_qdkt_preparations(session, case_id=case_id, user=USER)}
        assert rows[one["preparation_id"]] == captured
        assert rows[two["preparation_id"]] == other
    cancelled = write(pg_engine, SERVICE.change_qdkt_preparation, case_id=case_id,
                      preparation_id=one["preparation_id"], expected_version=captured["row_version"],
                      reason="Abandon preparation", cancel=True)
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["members"] == captured["members"]
    assert cancelled["row_version"] > captured["row_version"]
    with pytest.raises(HTTPException) as blocked:
        capture(cancelled, team_b)
    assert blocked.value.status_code == 409
    with pytest.raises(HTTPException) as edit_blocked:
        write(pg_engine, SERVICE.save_qdkt_preparation, case_id=case_id,
              preparation_id=one["preparation_id"], purpose="INITIAL", notes="Not permitted",
              expected_version=cancelled["row_version"], reason="Edit cancelled")
    assert edit_blocked.value.status_code == 409
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == one["preparation_id"],
            AuditEvent.action == "qdkt_preparation.capture_team")) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == one["preparation_id"],
            AuditEvent.action == "qdkt_preparation.cancel")) == 1


def test_qdkt_preparation_real_http_lifecycle(pg_engine):
    case_id, _ = seed(pg_engine)
    other_id, _ = seed(pg_engine)
    key = str(uuid4())
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: USER

    async def request(method, path, payload=None):
        messages = []
        data = b"" if payload is None else json.dumps(payload).encode()

        async def receive():
            return {"type": "http.request", "body": data, "more_body": False}

        async def send(message):
            messages.append(message)

        await app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": method, "scheme": "http", "path": path,
            "raw_path": path.encode(), "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345), "server": ("localhost", 80),
            "root_path": "",
        }, receive, send)
        status = next(x["status"] for x in messages if x["type"] == "http.response.start")
        body = b"".join(x.get("body", b"") for x in messages if x["type"] == "http.response.body")
        return status, json.loads(body)

    async def scenario():
        collection = f"/cases/{case_id}/qdkt-preparations"
        item = f"{collection}/{key}"
        payload = dict(purpose="INITIAL", notes="HTTP draft", expected_version=None, reason="Create")
        status, created = await request("PUT", item, payload)
        assert status == 200, created
        assert created["preparation_id"] == key and created["members"] == []
        assert created["status"] == "PREPARING"
        assert created["legal_issuance_verified"] is False
        assert created["ready_to_render"] is False
        assert await request("GET", collection) == (200, [created])
        assert await request("GET", item) == (200, created)
        assert (await request("GET", f"/cases/{other_id}/qdkt-preparations/{key}"))[0] == 404
        assert (await request("GET", f"{collection}/{uuid4()}"))[0] == 404

        assert (await request("PUT", item, payload))[0] == 409
        assert (await request("PUT", item, dict(payload, decision_reference="FORGED")))[0] == 422
        assert (await request("PUT", f"/cases/{other_id}/qdkt-preparations/{key}",
                              dict(payload, expected_version=created["row_version"])))[0] == 404
        status, cancelled = await request("POST", item + "/cancel",
                                          dict(expected_version=created["row_version"], reason="Cancel"))
        assert status == 200, cancelled
        assert cancelled["status"] == "CANCELLED"
        assert cancelled["row_version"] > created["row_version"]
        assert await request("GET", collection) == (200, [cancelled])
        assert await request("GET", item) == (200, cancelled)

        assert (await request("PUT", item, dict(payload, expected_version=cancelled["row_version"])))[0] == 409
        assert (await request("POST", item + "/capture-team",
                              dict(expected_version=cancelled["row_version"], expected_team_id=str(uuid4()),
                                   expected_team_revision=1, reason="Blocked")))[0] == 409
        app.dependency_overrides[get_authenticated_user] = lambda: build_authenticated_user(
            "qdkt-http-reader", "reader", permissions=ROLE_PERMISSIONS["reader"])
        assert (await request("GET", collection))[0] == 403
        assert (await request("GET", item))[0] == 403

        assert (await request("PUT", item, payload))[0] == 403

    asyncio.run(scenario())

def test_qdkt_plan_write_cannot_forge_or_clear_issued_decision(pg_engine):
    """Process A schedule updates cannot become the legal Process B source."""
    from backend.app.db.models.phase1 import InspectionPlan, InspectionDecision
    case_id, _ = seed(pg_engine)
    created = write(
        pg_engine, SERVICE.upsert_inspection_plan,
        case_id=case_id, plan_start_on=DAY, plan_end_on=DAY,
        planning_sheet_name="Schedule only", decision_document_hint=None,
        reason="Schedule", fields_set={"plan_start_on", "plan_end_on", "planning_sheet_name"},
    )
    with Session(pg_engine) as session:
        plan = session.scalar(select(InspectionPlan).where(InspectionPlan.case_id == case_id))
        assert plan.decision_reference is None and plan.decision_date is None
        assert session.scalar(select(func.count()).select_from(InspectionDecision).where(
            InspectionDecision.inspection_plan_id == plan.id)) == 0
        before_audit = session.scalar(select(func.count()).select_from(AuditEvent))
    for supplied in (
        {"decision_reference": "FAKE-QDKT"},
        {"decision_date": DAY},
        {"decision_reference": None},
        {"decision_date": None},
        {"decision_reference": "FAKE", "decision_date": DAY},
    ):
        with Session(pg_engine) as session:
            with pytest.raises(HTTPException) as exc:
                SERVICE.upsert_inspection_plan(
                    session, case_id=case_id, expected_version=created["row_version"],
                    plan_start_on=None, plan_end_on=None, planning_sheet_name=None,
                    decision_document_hint=None, reason="Forged legal update", user=USER,
                    fields_set=set(supplied), **supplied,
                )
            assert exc.value.status_code == 422
            session.rollback()
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == before_audit
        plan = session.scalar(select(InspectionPlan).where(InspectionPlan.case_id == case_id))
        assert plan.row_version == created["row_version"]
        assert plan.decision_reference is None and plan.decision_date is None


def test_qdkt_plan_schedule_preserves_historical_projection(pg_engine):
    """Legacy scalar values remain readable but schedule edits never rewrite them."""
    from backend.app.db.models.phase1 import InspectionPlan
    case_id, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        plan = InspectionPlan(case_id=case_id, decision_reference="LEGACY-QDKT",
                              decision_date=DAY, decision_legacy_raw="legacy statement")
        session.add(plan)
        session.commit()
        version = plan.row_version
    updated = write(
        pg_engine, SERVICE.upsert_inspection_plan, case_id=case_id,
        expected_version=version, plan_start_on=DAY, plan_end_on=DAY,
        planning_sheet_name="Changed schedule", decision_document_hint=None,
        reason="Plan change",
        fields_set={"plan_start_on", "plan_end_on", "planning_sheet_name"},
    )
    assert updated["decision_reference"] == "LEGACY-QDKT"
    assert updated["decision_date"] == DAY
    with Session(pg_engine) as session:
        plan = session.scalar(select(InspectionPlan).where(InspectionPlan.case_id == case_id))
        assert plan.decision_legacy_raw == "legacy statement"
        assert plan.decision_reference == "LEGACY-QDKT"


def test_qdkt_plan_http_denies_decision_atoms_but_updates_schedule(pg_engine):
    """HTTP explicit null and non-null legal fields may never produce a decision event."""
    from backend.app.db.models.phase1 import InspectionPlan, InspectionDecision, InspectionEvent
    from backend.app.db.enums import InspectionEventType
    case_id, _ = seed(pg_engine)
    app = create_app(pg_engine.url.render_as_string(hide_password=False))
    app.dependency_overrides[get_authenticated_user] = lambda: USER
    uri = f"/cases/{case_id}/plan"

    async def request(payload):
        messages = []
        raw = json.dumps(payload).encode()

        async def receive():
            return {"type": "http.request", "body": raw, "more_body": False}

        async def send(message):
            messages.append(message)

        await app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "PUT", "scheme": "http", "path": uri, "raw_path": uri.encode(),
            "query_string": b"", "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 12345), "server": ("localhost", 80),
            "root_path": "",
        }, receive, send)
        status = next(x["status"] for x in messages if x["type"] == "http.response.start")
        body = b"".join(x.get("body", b"") for x in messages if x["type"] == "http.response.body")
        return status, json.loads(body)

    async def scenario():
        for forged in (
            {"decision_reference": "FAKE-REFERENCE"},
            {"decision_date": DAY.isoformat()},
            {"decision_reference": None},
            {"decision_date": None},
        ):
            status, response = await request(forged)
            assert status == 422, response
        status, result = await request({
            "plan_start_on": DAY.isoformat(),
            "plan_end_on": DAY.isoformat(),
            "planning_sheet_name": "Valid schedule",
        })
        assert status == 200, result
        assert result["decision_reference"] is None
        assert result["decision_date"] is None
    asyncio.run(scenario())
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(InspectionPlan).where(
            InspectionPlan.case_id == case_id)) == 1
        assert session.scalar(select(func.count()).select_from(InspectionDecision).where(
            InspectionDecision.inspection_plan_id.in_(select(InspectionPlan.id).where(
                InspectionPlan.case_id == case_id
            ))
        )) == 0
        assert session.scalar(select(func.count()).select_from(InspectionEvent).where(
            InspectionEvent.case_id == case_id,
            InspectionEvent.event_type == InspectionEventType.DECISION_ISSUED,
        )) == 0

def test_qdkt_issued_decision_owner_record_and_replace_are_atomic(pg_engine):
    from backend.app.db.enums import InspectionEventType
    from backend.app.db.models.phase1 import (
        InspectionPlan, InspectionDecision, QdKtIssuedRoster, QdKtIssuedRosterMember,
        InspectionEvent,
    )
    from backend.app.document.inspection_qd_kt_decision_history import read_case_qdkt_decision_history

    case_id, _ = seed(pg_engine)
    other_id, _ = seed(pg_engine)
    def create_plan(key):
        return write(pg_engine, SERVICE.upsert_inspection_plan, case_id=key,
                     plan_start_on=DAY, plan_end_on=DAY, planning_sheet_name="QDKT schedule",
                     decision_document_hint=None, reason="Plan")
    plan = create_plan(case_id)
    other_plan = create_plan(other_id)
    base = dict(
        case_id=case_id, expected_plan_version=plan["row_version"],
        reference="120/QDKT", decision_on=DAY, source_text="120/QDKT 01/10/2026",
        relation_type="INITIAL", related_decision_id=None,
        external_approval_confirmed=True,
        approval_basis="Operator examined externally approved official QDKT",
        team_confirmed=True, roster_source="USER_ENTERED",
        draft_id=None, draft_team_id=None, draft_team_revision=None,
        acknowledged_changes=False,
        members=[dict(source_member_id=str(uuid4()), display_name="Synthetic official leader",
                      role_code="LEADER", job_title="Inspector")],
        reason="Record approved external decision",
    )
    with pytest.raises(HTTPException) as unconfirmed:
        write(pg_engine, SERVICE.record_qdkt_issued_decision,
              decision_id=str(uuid4()), **dict(base, external_approval_confirmed=False))
    assert unconfirmed.value.status_code == 422
    first_id = str(uuid4())
    first = write(pg_engine, SERVICE.record_qdkt_issued_decision, decision_id=first_id, **base)
    assert first["decision_id"] == first_id
    assert first["ordinal"] == 1
    assert first["roster_source"] == "USER_ENTERED"
    assert first["legal_issuance_verified"] is False
    assert first["ready_to_render"] is False
    with pytest.raises(HTTPException) as replay:
        write(pg_engine, SERVICE.record_qdkt_issued_decision, decision_id=first_id,
              **dict(base, expected_plan_version=first["plan_row_version"]))
    assert replay.value.status_code == 409
    with pytest.raises(HTTPException) as foreign:
        write(pg_engine, SERVICE.record_qdkt_issued_decision, decision_id=first_id,
              **dict(base, case_id=other_id, expected_plan_version=other_plan["row_version"]))
    assert foreign.value.status_code == 404
    with pytest.raises(HTTPException) as stale:
        write(pg_engine, SERVICE.record_qdkt_issued_decision, decision_id=str(uuid4()),
              **dict(base, relation_type="REPLACES", related_decision_id=first_id))
    assert stale.value.status_code == 409
    with pytest.raises(HTTPException) as wrong_chain:
        write(pg_engine, SERVICE.record_qdkt_issued_decision, decision_id=str(uuid4()),
              **dict(base, expected_plan_version=first["plan_row_version"],
                     reference="121/QDKT", relation_type="REPLACES",
                     related_decision_id=str(uuid4())))
    assert wrong_chain.value.status_code == 409
    second_id = str(uuid4())
    replacement = write(pg_engine, SERVICE.record_qdkt_issued_decision,
        decision_id=second_id, **dict(base,
            expected_plan_version=first["plan_row_version"], reference="121/QDKT",
            source_text="121/QDKT 01/10/2026", relation_type="REPLACES",
            related_decision_id=first_id,
            members=[dict(source_member_id=str(uuid4()), display_name="Replacement leader",
                          role_code="LEADER", job_title="Inspector")],
        ))
    assert replacement["ordinal"] == 2
    assert replacement["related_decision_id"] == first_id
    assert replacement["plan_row_version"] > first["plan_row_version"]
    # An old decision can still be recovered by its UUID after a successor
    # changes the InspectionPlan projection/version.
    with Session(pg_engine) as recovery_session:
        original = SERVICE.get_qdkt_issued_decision(
            recovery_session, case_id=case_id, decision_id=first_id, user=USER,
        )
        successor = SERVICE.get_qdkt_issued_decision(
            recovery_session, case_id=case_id, decision_id=second_id, user=USER,
        )
        assert original["relation_type"] == "INITIAL"
        assert original["related_decision_id"] is None
        assert original["reference"] == first["reference"]
        assert successor["relation_type"] == "REPLACES"
        assert successor["related_decision_id"] == first_id
        assert successor["reference"] == replacement["reference"]
    with Session(pg_engine) as db:
        plan_row = db.scalar(select(InspectionPlan).where(InspectionPlan.case_id == case_id))
        assert plan_row.decision_reference == "121/QDKT"
        assert plan_row.decision_legacy_raw == "121/QDKT 01/10/2026"
        decision_rows = db.scalars(select(InspectionDecision).where(
            InspectionDecision.inspection_plan_id == plan_row.id
        ).order_by(InspectionDecision.ordinal)).all()
        assert [d.id for d in decision_rows] == [first_id, second_id]
        official = db.scalars(select(QdKtIssuedRoster).where(
            QdKtIssuedRoster.inspection_decision_id.in_([first_id, second_id])
        )).all()
        assert len(official) == 2
        assert {x.inspection_decision_id for x in official} == {first_id, second_id}
        roster_rows = db.scalars(select(QdKtIssuedRosterMember).where(
            QdKtIssuedRosterMember.issued_roster_id.in_([x.id for x in official])
        )).all()
        assert {x.display_name for x in roster_rows} == {
            "Synthetic official leader", "Replacement leader",
        }
        assert db.scalar(select(func.count()).select_from(InspectionEvent).where(
            InspectionEvent.case_id == case_id,
            InspectionEvent.event_type == InspectionEventType.DECISION_ISSUED,
        )) == 2
        history = read_case_qdkt_decision_history(db, case_id=case_id)
        assert history["latest_source_decision_id"] == second_id
        assert history["source_status"] == "EXPLICIT_REPLACEMENT_CHAIN"
        assert history["legal_issuance_verified"] is False
        assert history["ready_to_render"] is False


def test_qdkt_issued_decision_rejects_foreign_pending_session(pg_engine):
    from backend.app.db.models.phase1 import InspectionDecision, InspectionPlan
    case_id, _ = seed(pg_engine)
    foreign_case_id, _ = seed(pg_engine)
    plan = write(pg_engine, SERVICE.upsert_inspection_plan, case_id=case_id,
                 plan_start_on=DAY, plan_end_on=DAY, planning_sheet_name="Schedule",
                 decision_document_hint=None, reason="Plan")
    with Session(pg_engine) as db:
        pending = CapaCycle(case_id=foreign_case_id, round_no=1,
                            requested_on=DAY, notes="Foreign pending draft")
        db.add(pending)
        with pytest.raises(HTTPException) as blocked:
            SERVICE.record_qdkt_issued_decision(
                db, user=USER, case_id=case_id, decision_id=str(uuid4()),
                expected_plan_version=plan["row_version"], reference="122/QDKT",
                decision_on=DAY, source_text="122/QDKT", relation_type="INITIAL",
                related_decision_id=None, external_approval_confirmed=True,
                approval_basis="External approved QDKT verified", team_confirmed=True,
                roster_source="USER_ENTERED", draft_id=None, draft_team_id=None,
                draft_team_revision=None, acknowledged_changes=False,
                members=[dict(source_member_id=str(uuid4()), display_name="Leader",
                              role_code="LEADER", job_title="Inspector")],
                reason="Foreign fence",
            )
        assert blocked.value.status_code == 409
        assert pending in db.new
        db.rollback()
    with Session(pg_engine) as db:
        assert db.scalar(select(func.count()).select_from(InspectionDecision).where(
            InspectionDecision.inspection_plan_id.in_(select(InspectionPlan.id).where(
                InspectionPlan.case_id == case_id
            ))
        )) == 0


def test_qdkt_amendment_is_not_replacement_and_never_unlocks_render(pg_engine):
    from backend.app.db.models.phase1 import InspectionDecision, InspectionPlan, QdKtIssuedRoster
    from backend.app.document.inspection_qd_kt_decision_history import read_case_qdkt_decision_history

    case_id, _ = seed(pg_engine)
    plan = write(pg_engine, SERVICE.upsert_inspection_plan,
                 case_id=case_id, plan_start_on=DAY, plan_end_on=DAY,
                 planning_sheet_name="Schedule", decision_document_hint=None, reason="Plan")
    def record(ref, kind, previous, version):
        return write(
            pg_engine, SERVICE.record_qdkt_issued_decision,
            case_id=case_id, decision_id=str(uuid4()), expected_plan_version=version,
            reference=ref, decision_on=DAY, source_text=ref + " exact external transcription",
            relation_type=kind, related_decision_id=previous,
            external_approval_confirmed=True,
            approval_basis="Human-reviewed signed external source", team_confirmed=True,
            roster_source="USER_ENTERED", draft_id=None, draft_team_id=None,
            draft_team_revision=None, acknowledged_changes=False,
            members=[dict(source_member_id=str(uuid4()), display_name=ref + " leader",
                          role_code="LEADER", job_title="Inspector")],
            reason="Record actual external source without inferring renderer approval",
        )
    first = record("QDKT-INITIAL", "INITIAL", None, plan["row_version"])
    amended = record("QDKT-AMENDS", "AMENDS", first["decision_id"], first["plan_row_version"])
    assert amended["relation_type"] == "AMENDS"
    assert amended["related_decision_id"] == first["decision_id"]
    with Session(pg_engine) as db:
        middle = read_case_qdkt_decision_history(db, case_id=case_id)
        assert middle["source_status"] == "EXPLICIT_AMENDMENT_CHAIN_REQUIRES_REVIEW"
        assert middle["blocked_reason"] == "AMENDMENT_HAS_NO_SINGLE_EFFECTIVE_SOURCE"
        assert middle["latest_source_decision_id"] is None
        assert middle["legal_issuance_verified"] is False
        assert middle["ready_to_render"] is False
    replaced = record("QDKT-REPLACEMENT", "REPLACES", amended["decision_id"], amended["plan_row_version"])
    assert replaced["related_decision_id"] == amended["decision_id"]
    with Session(pg_engine) as db:
        plan_row = db.scalar(select(InspectionPlan).where(InspectionPlan.case_id == case_id))
        decisions = db.scalars(select(InspectionDecision).where(
            InspectionDecision.inspection_plan_id == plan_row.id
        ).order_by(InspectionDecision.ordinal)).all()
        assert [d.relation_type for d in decisions] == [None, "AMENDS", "REPLACES"]
        assert [d.id for d in decisions] == [
            first["decision_id"], amended["decision_id"], replaced["decision_id"],
        ]
        assert plan_row.decision_reference == "QDKT-REPLACEMENT"
        assert db.scalar(select(func.count()).select_from(QdKtIssuedRoster).where(
            QdKtIssuedRoster.inspection_decision_id.in_([d.id for d in decisions])
        )) == 3
        final = read_case_qdkt_decision_history(db, case_id=case_id)
        assert final["source_status"] == "EXPLICIT_AMENDMENT_CHAIN_REQUIRES_REVIEW"
        assert final["latest_source_decision_id"] is None
        assert final["ready_to_render"] is False

def test_qdkt_issued_roster_readback_is_case_owned_and_no_autoflush(pg_engine):
    from backend.app.db.models.phase1 import QdKtIssuedRoster, InspectionPlan, InspectionDecision
    case_id, _ = seed(pg_engine)
    other_case_id, _ = seed(pg_engine)
    plan = write(pg_engine, SERVICE.upsert_inspection_plan, case_id=case_id,
                 plan_start_on=DAY, plan_end_on=DAY, planning_sheet_name="Test schedule",
                 decision_document_hint=None, reason="Case plan")
    decision_id = str(uuid4())
    result = write(
        pg_engine, SERVICE.record_qdkt_issued_decision,
        case_id=case_id, decision_id=decision_id,
        expected_plan_version=plan["row_version"], reference="QDKT-READBACK",
        decision_on=DAY, source_text="Verbatim external decision",
        relation_type="INITIAL", related_decision_id=None,
        external_approval_confirmed=True,
        approval_basis="Human reviewed the signed external decision",
        team_confirmed=True, roster_source="USER_ENTERED",
        draft_id=None, draft_team_id=None, draft_team_revision=None,
        acknowledged_changes=False,
        members=[
            dict(source_member_id=str(uuid4()), display_name="Leader",
                 role_code="LEADER", job_title="Inspector"),
            dict(source_member_id=str(uuid4()), display_name="Secretary",
                 role_code="SECRETARY", job_title="Officer"),
        ],
        reason="Operator recording",
    )
    with Session(pg_engine) as session:
        before_audits = session.scalar(select(func.count()).select_from(AuditEvent))
        before_rosters = session.scalar(select(func.count()).select_from(QdKtIssuedRoster))
        pending = CapaCycle(
            case_id=other_case_id, round_no=1, requested_on=DAY,
            notes="Uncommitted independent draft",
        )
        session.add(pending)
        flushes = []
        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Readback may not autoflush unrelated Case drafts")
        event.listen(session, "before_flush", forbid_flush)
        try:
            item = SERVICE.get_qdkt_issued_decision(
                session, case_id=case_id, decision_id=decision_id, user=USER,
            )
            assert item["decision_id"] == decision_id
            # Unknown-outcome POST recovery must expose the original INITIAL
            # command, not the SQL NULL used to persist its first relation.
            assert result["relation_type"] == "INITIAL"
            assert item["relation_type"] == result["relation_type"]
            assert item["related_decision_id"] is None
            assert item["source_text"] == "Verbatim external decision"
            assert item["roster_id"] == result["roster_id"]
            assert [row["position"] for row in item["members"]] == [1, 2]
            assert [row["display_name"] for row in item["members"]] == ["Leader", "Secretary"]
            assert item["operator_attestation_recorded"] is True
            assert item["legal_issuance_verified"] is False
            assert item["ready_to_render"] is False
            with pytest.raises(HTTPException) as crossed:
                SERVICE.get_qdkt_issued_decision(
                    session, case_id=other_case_id, decision_id=decision_id, user=USER,
                )
            assert crossed.value.status_code == 404
            assert pending in session.new
            assert not flushes
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == before_audits
                assert session.scalar(select(func.count()).select_from(QdKtIssuedRoster)) == before_rosters
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()

    # Historical source-only rows remain readable as history, without
    # fabricating an issued roster, attestation or legal verification.
    historical_case, _ = seed(pg_engine)
    with Session(pg_engine) as session:
        plan = InspectionPlan(case_id=historical_case)
        session.add(plan)
        session.flush()
        legacy = InspectionDecision(
            inspection_plan_id=plan.id, ordinal=1,
            reference="LEGACY-SOURCE", decision_on=DAY,
            legacy_raw="Unverified historical source atom",
        )
        session.add(legacy)
        session.commit()
        legacy_id = legacy.id
    with Session(pg_engine) as session:
        item = SERVICE.get_qdkt_issued_decision(
            session, case_id=historical_case, decision_id=legacy_id, user=USER,
        )
        assert item["roster_id"] is None
        assert item["members"] == []
        assert item["operator_attestation_recorded"] is False
        # Unverified legacy SQL NULL cannot be elevated to Process B INITIAL.
        assert item["relation_type"] is None
        assert item["related_decision_id"] is None
        assert item["legal_issuance_verified"] is False


def test_qdkt_attestation_readback_blocks_corrupt_audit_and_duplicate_rows(pg_engine):
    from backend.app.db.models.phase1 import AppUser
    case_id, _ = seed(pg_engine)
    plan = write(pg_engine, SERVICE.upsert_inspection_plan, case_id=case_id,
                 plan_start_on=DAY, plan_end_on=DAY, planning_sheet_name="Audit test",
                 decision_document_hint=None, reason="Case plan")
    decision_id = str(uuid4())
    recorded = write(
        pg_engine, SERVICE.record_qdkt_issued_decision,
        case_id=case_id, decision_id=decision_id,
        expected_plan_version=plan["row_version"], reference="QDKT-AUDIT-READBACK",
        decision_on=DAY, source_text="External decision attested by operator",
        relation_type="INITIAL", related_decision_id=None,
        external_approval_confirmed=True,
        approval_basis="Operator examined signed external document",
        team_confirmed=True, roster_source="USER_ENTERED",
        draft_id=None, draft_team_id=None, draft_team_revision=None,
        acknowledged_changes=False,
        members=[dict(source_member_id=str(uuid4()), display_name="Leader",
                      role_code="LEADER", job_title="Inspector")],
        reason="Operator recording",
    )
    with Session(pg_engine) as session:
        original = SERVICE.get_qdkt_issued_decision(
            session, case_id=case_id, decision_id=decision_id, user=USER)
        assert original["operator_attestation_recorded"] is True
        assert original["legal_issuance_verified"] is False
        assert original["ready_to_render"] is False

    def audit_mutation(*, payload=None, after=None, actor=None, reason=None):
        # Mutate only an isolated PostgreSQL transaction, rollback after read.
        with Session(pg_engine, autoflush=False) as session:
            audit = session.scalar(select(AuditEvent).where(
                AuditEvent.entity_type == "inspection_decision",
                AuditEvent.entity_id == decision_id,
                AuditEvent.action == "qdkt_issued_decision.record"))
            assert audit is not None
            if payload is not None:
                values = json.loads(audit.payload_redacted)
                values.update(payload)
                audit.payload_redacted = json.dumps(values)
            if after is not None:
                values = json.loads(audit.new_values_json)
                values.update(after)
                audit.new_values_json = json.dumps(values)
            if actor is not None:
                other = AppUser(username=f"qdkt-other-{uuid4()}")
                session.add(other)
                session.flush()
                audit.actor_user_id = other.id
            if reason is not None:
                audit.reason = reason
            session.flush()
            try:
                with pytest.raises(HTTPException) as blocked:
                    SERVICE.get_qdkt_issued_decision(
                        session, case_id=case_id, decision_id=decision_id, user=USER)
                assert blocked.value.status_code == 409
                assert blocked.value.detail == "QDKT_ATTESTATION_INVALID"
            finally:
                session.rollback()

    audit_mutation(payload={"case_id": str(uuid4())})
    audit_mutation(payload={"inspection_plan_id": str(uuid4())})
    audit_mutation(payload={"roster_id": str(uuid4())})
    audit_mutation(payload={"external_approval_confirmed": False})
    audit_mutation(payload={"signed_document_independently_verified": True})
    audit_mutation(after={"reference": "FAKE-REFERENCE"})
    audit_mutation(after={"decision_on": "2026-11-01"})
    audit_mutation(after={"roster_source": "DRAFT_EDITED"})
    audit_mutation(actor=True)
    audit_mutation(reason=" ")

    # The SQL join must reject multiple matching audit atoms, not duplicate
    # member rows or silently select an arbitrary audit by ordering.
    with Session(pg_engine) as session:
        source = session.scalar(select(AuditEvent).where(
            AuditEvent.entity_type == "inspection_decision",
            AuditEvent.entity_id == decision_id,
            AuditEvent.action == "qdkt_issued_decision.record"))
        duplicate = AuditEvent(
            actor_type=source.actor_type, actor_user_id=source.actor_user_id,
            entity_type=source.entity_type, entity_id=source.entity_id,
            action=source.action, reason=source.reason,
            payload_redacted=source.payload_redacted,
            new_values_json=source.new_values_json,
        )
        session.add(duplicate)
        session.flush()
        with pytest.raises(HTTPException) as blocked:
            SERVICE.get_qdkt_issued_decision(
                session, case_id=case_id, decision_id=decision_id, user=USER)
        assert blocked.value.status_code == 409
        assert blocked.value.detail == "QDKT_ATTESTATION_AMBIGUOUS"
        session.rollback()

    # A confirmed Process B roster without its matching audit is corrupted
    # evidence, not a healthy historical-only source row.
    with Session(pg_engine) as session:
        source = session.scalar(select(AuditEvent).where(
            AuditEvent.entity_type == "inspection_decision",
            AuditEvent.entity_id == decision_id,
            AuditEvent.action == "qdkt_issued_decision.record"))
        session.delete(source)
        session.flush()
        with pytest.raises(HTTPException) as blocked:
            SERVICE.get_qdkt_issued_decision(
                session, case_id=case_id, decision_id=decision_id, user=USER)
        assert blocked.value.status_code == 409
        assert blocked.value.detail == "QDKT_ATTESTATION_MISSING"
        session.rollback()

def test_qdkt_issued_pdf_binding_exact_version_and_case_readback(pg_engine):
    """One decision = one existing external PDF version, no invented bytes."""
    from backend.app.db.enums import DocumentVariantType
    from backend.app.db.models.phase1 import (
        DocumentVariant, DocumentVersion, StorageBinding,
        QdKtIssuedDocumentBinding, InspectionDecision,
    )
    from sqlalchemy import update
    from contextlib import contextmanager
    from hashlib import sha256
    from io import BytesIO
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    pdf_hash = sha256(pdf_bytes).hexdigest()
    case_id, _ = seed(pg_engine)
    other_case_id, _ = seed(pg_engine)
    plan = write(pg_engine, SERVICE.upsert_inspection_plan, case_id=case_id,
                 plan_start_on=DAY, plan_end_on=DAY,
                 planning_sheet_name="QDKT issued PDF owner",
                 decision_document_hint=None, reason="Case plan")
    decision_id = str(uuid4())
    write(
        pg_engine, SERVICE.record_qdkt_issued_decision,
        case_id=case_id, decision_id=decision_id,
        expected_plan_version=plan["row_version"],
        reference="QDKT-PDF-OWNER", decision_on=DAY,
        source_text="Operator-transcribed external decision",
        relation_type="INITIAL", related_decision_id=None,
        external_approval_confirmed=True,
        approval_basis="External document examined by operator",
        team_confirmed=True, roster_source="USER_ENTERED",
        draft_id=None, draft_team_id=None, draft_team_revision=None,
        acknowledged_changes=False,
        members=[dict(source_member_id=str(uuid4()),
                      display_name="Inspector", role_code="LEADER",
                      job_title="Inspector")],
        reason="Operator recording",
    )
    with Session(pg_engine) as session:
        folder = "qdkt-" + case_id
        binding = StorageBinding(
            case_id=case_id, relative_path=folder,
            storage_class="local_filesystem_fake",
        )
        session.add(binding); session.flush()
        doc = Document(
            case_id=case_id, family_code="INSPECTION_QD_KT",
            document_type_code="INSPECTION_QD_KT",
        )
        session.add(doc); session.flush()
        variant = DocumentVariant(
            document_id=doc.id, variant_type=DocumentVariantType.SIGNED_PDF,
            language_code="vi",
        )
        session.add(variant); session.flush()
        version = DocumentVersion(
            document_variant_id=variant.id, version_no=1,
            storage_binding_id=binding.id, storage_root="inspection",
            storage_relative_path=folder + "/issued/q.pdf",
            checksum_sha256=pdf_hash,
        )
        session.add(version); session.commit()
        version_id = version.id
    candidate_id = str(uuid4())
    recorded = write(
        pg_engine, SERVICE.bind_qdkt_issued_pdf_version,
        case_id=case_id, decision_id=decision_id, binding_id=candidate_id,
        document_version_id=version_id, reason="Link exact external PDF source",
    )
    assert recorded["binding_id"] == candidate_id
    assert recorded["document_version_id"] == version_id
    assert recorded["recorded_checksum_sha256"] == pdf_hash
    assert recorded["variant_type"] == "signed_pdf"
    assert recorded["binary_checksum_verified"] is False
    assert recorded["independent_signature_verified"] is False
    assert recorded["legal_issuance_verified"] is False
    assert recorded["ready_to_render"] is False
    with Session(pg_engine) as session:
        pending = CapaCycle(case_id=other_case_id, round_no=1,
                            requested_on=DAY, notes="not flushed")
        session.add(pending)
        # Canonical binary audit must not refresh or flush a caller-owned
        # pending InspectionDecision; it reads persisted scalar columns only.
        with session.no_autoflush:
            dirty_decision = session.get(InspectionDecision, decision_id)
            dirty_decision.reference = "pending-uncommitted-local-reference"
        exact = SERVICE.get_qdkt_issued_pdf_binding(
            session, case_id=case_id, decision_id=decision_id, user=USER,
        )
        assert exact == recorded
        assert pending in session.new
        class LocalStorage:
            def __init__(self, payload):
                self.payload = payload
                self.calls = []
            @contextmanager
            def read_stream(self, path, *, root):
                self.calls.append((path, root))
                yield BytesIO(self.payload)
        storage = LocalStorage(pdf_bytes)
        inspected = SERVICE.audit_qdkt_issued_pdf_binary(
            session, case_id=case_id, decision_id=decision_id,
            storage=storage, user=USER,
        )
        assert inspected["verified_sha256"] == pdf_hash
        assert inspected["verified_pdf_bytes"] == len(pdf_bytes)
        assert inspected["actual_binary_checksum_verified"] is True
        assert inspected["signature_cryptographically_verified"] is False
        assert inspected["independent_legal_issuance_verified"] is False
        assert inspected["ready_to_render"] is False
        assert storage.calls == [(folder + "/issued/q.pdf", "inspection")] * 2
        assert dirty_decision.reference == "pending-uncommitted-local-reference"
        assert dirty_decision in session.dirty
        assert pending in session.new
        with pytest.raises(HTTPException) as binary_crossed:
            SERVICE.audit_qdkt_issued_pdf_binary(
                session, case_id=other_case_id, decision_id=decision_id,
                storage=storage, user=USER,
            )
        assert binary_crossed.value.status_code == 404
        assert len(storage.calls) == 2
        broken = LocalStorage(pdf_bytes.replace(b"Catalog", b"CatalogChanged"))
        with pytest.raises(HTTPException) as corrupted:
            SERVICE.audit_qdkt_issued_pdf_binary(
                session, case_id=case_id, decision_id=decision_id,
                storage=broken, user=USER,
            )
        assert corrupted.value.status_code == 409
        assert corrupted.value.detail == "QDKT_ISSUED_BINARY_CHECKSUM_MISMATCH"
        assert len(broken.calls) == 1
        with pytest.raises(HTTPException) as crossed:
            SERVICE.get_qdkt_issued_pdf_binding(
                session, case_id=other_case_id, decision_id=decision_id, user=USER,
            )
        assert crossed.value.status_code == 404
        session.rollback()
    with Session(pg_engine) as session:
        assert session.scalar(select(func.count()).select_from(
            QdKtIssuedDocumentBinding).where(
                QdKtIssuedDocumentBinding.inspection_decision_id == decision_id,
            )) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_type == "qdkt_issued_document_binding",
            AuditEvent.entity_id == candidate_id,
            AuditEvent.action == "qdkt_issued_pdf_version.bind",
        )) == 1
        with pytest.raises(HTTPException) as duplicate:
            SERVICE.bind_qdkt_issued_pdf_version(
                session, case_id=case_id, decision_id=decision_id,
                binding_id=str(uuid4()), document_version_id=version_id,
                reason="Ambiguous retry", user=USER,
            )
        assert duplicate.value.status_code == 409
        session.rollback()
    # Link recovery GET must also verify the operator audit belonging to this
    # specific binding, before declaring the metadata or binary healthy.
    from sqlalchemy import delete
    link_audit = select(AuditEvent.id).where(
        AuditEvent.entity_type == "qdkt_issued_document_binding",
        AuditEvent.entity_id == candidate_id,
        AuditEvent.action == "qdkt_issued_pdf_version.bind",
    )
    with Session(pg_engine) as session:
        source_audit_id = session.scalar(link_audit)
        assert source_audit_id
        session.execute(update(AuditEvent).where(AuditEvent.id == source_audit_id)
                        .values(payload_redacted='{"case_id": "forged-case"}'))
        with pytest.raises(HTTPException) as forged:
            SERVICE.get_qdkt_issued_pdf_binding(
                session, case_id=case_id, decision_id=decision_id, user=USER,
            )
        assert forged.value.status_code == 409
        assert forged.value.detail == "QDKT_ISSUED_PDF_AUDIT_INVALID"
        session.rollback()
    with Session(pg_engine) as session:
        source_audit_id = session.scalar(link_audit)
        session.execute(update(AuditEvent).where(AuditEvent.id == source_audit_id)
                        .values(actor_user_id=None))
        with pytest.raises(HTTPException) as wrong_actor:
            SERVICE.get_qdkt_issued_pdf_binding(
                session, case_id=case_id, decision_id=decision_id, user=USER,
            )
        assert wrong_actor.value.status_code == 409
        assert wrong_actor.value.detail == "QDKT_ISSUED_PDF_AUDIT_INVALID"
        session.rollback()
    with Session(pg_engine) as session:
        source_audit_id = session.scalar(link_audit)
        session.execute(delete(AuditEvent).where(AuditEvent.id == source_audit_id))
        with pytest.raises(HTTPException) as missing:
            SERVICE.get_qdkt_issued_pdf_binding(
                session, case_id=case_id, decision_id=decision_id, user=USER,
            )
        assert missing.value.status_code == 409
        assert missing.value.detail == "QDKT_ISSUED_PDF_AUDIT_MISSING"
        session.rollback()
    with Session(pg_engine) as session:
        audit = session.get(AuditEvent, session.scalar(link_audit))
        duplicate = AuditEvent(
            actor_type=audit.actor_type, actor_user_id=audit.actor_user_id,
            entity_type=audit.entity_type, entity_id=audit.entity_id,
            action=audit.action, reason=audit.reason,
            payload_redacted=audit.payload_redacted,
        )
        session.add(duplicate)
        session.flush()
        with pytest.raises(HTTPException) as ambiguous:
            SERVICE.get_qdkt_issued_pdf_binding(
                session, case_id=case_id, decision_id=decision_id, user=USER,
            )
        assert ambiguous.value.status_code == 409
        assert ambiguous.value.detail == "QDKT_ISSUED_PDF_AUDIT_AMBIGUOUS"
        session.rollback()

    # Even metadata drift after linking is not silently updated to 'latest'.
    with Session(pg_engine) as session:
        source = session.get(DocumentVersion, version_id)
        source.checksum_sha256 = "b" * 64
        session.flush()
        with pytest.raises(HTTPException) as drift:
            SERVICE.get_qdkt_issued_pdf_binding(
                session, case_id=case_id, decision_id=decision_id, user=USER)
        assert drift.value.status_code == 409
        assert drift.value.detail == "QDKT_ISSUED_PDF_SOURCE_DRIFT"
        session.rollback()
    # The link itself is append-only in the migrated PostgreSQL schema.
    with Session(pg_engine) as session:
        with pytest.raises(Exception, match="QDKT_SNAPSHOT_APPEND_ONLY"):
            session.execute(update(QdKtIssuedDocumentBinding).where(
                QdKtIssuedDocumentBinding.id == candidate_id,
            ).values(reason="unauthorized rewrite"))
        session.rollback()


def test_qdkt_issuance_roster_failure_cannot_be_committed_after_caught_exception(pg_engine):
    """A direct owner caller cannot commit a source-only issuance after roster 409."""
    from backend.app.db.enums import InspectionEventType
    from backend.app.db.models.phase1 import (
        InspectionPlan, InspectionDecision, InspectionEvent,
        QdKtIssuedRoster, QdKtIssuedRosterMember,
    )

    case_id, _ = seed(pg_engine)
    plan = write(pg_engine, SERVICE.upsert_inspection_plan,
                 case_id=case_id, plan_start_on=DAY, plan_end_on=DAY,
                 planning_sheet_name="Official decision recording gate",
                 decision_document_hint=None, reason="Plan")
    decision_id = str(uuid4())
    args = dict(
        case_id=case_id, decision_id=decision_id,
        expected_plan_version=plan["row_version"], reference="QDKT-ATOMIC",
        decision_on=DAY, source_text="Verbatim approved external QDKT",
        relation_type="INITIAL", related_decision_id=None,
        external_approval_confirmed=True,
        approval_basis="Human reviewed external source", team_confirmed=True,
        roster_source="DRAFT_UNCHANGED", draft_id=str(uuid4()),
        draft_team_id=str(uuid4()), draft_team_revision=1,
        acknowledged_changes=False,
        members=[dict(source_member_id=str(uuid4()), display_name="Inspector",
                      role_code="LEADER", job_title="Lead inspector")],
        reason="Explicit attempted issuance",
    )
    with Session(pg_engine) as session:
        with pytest.raises(HTTPException) as failed:
            SERVICE.record_qdkt_issued_decision(session, user=USER, **args)
        assert failed.value.status_code == 409
        assert "QDKT_DRAFT_SNAPSHOT_NOT_FOUND" in str(failed.value.detail)
        # Proves the owner does not rely exclusively on endpoint-level
        # rollback; the direct caller catches the failure and commits.
        session.commit()

    with Session(pg_engine) as session:
        original_plan = session.scalar(select(InspectionPlan).where(
            InspectionPlan.case_id == case_id
        ))
        assert original_plan.row_version == plan["row_version"]
        assert original_plan.decision_reference is None
        assert original_plan.decision_date is None
        assert original_plan.decision_legacy_raw is None
        assert session.scalar(select(func.count()).select_from(InspectionDecision).where(
            InspectionDecision.inspection_plan_id == original_plan.id
        )) == 0
        assert session.scalar(select(func.count()).select_from(QdKtIssuedRoster).where(
            QdKtIssuedRoster.inspection_decision_id == decision_id
        )) == 0
        assert session.scalar(select(func.count()).select_from(QdKtIssuedRosterMember).where(
            QdKtIssuedRosterMember.issued_roster_id.in_(select(QdKtIssuedRoster.id).where(
                QdKtIssuedRoster.inspection_decision_id == decision_id
            ))
        )) == 0
        assert session.scalar(select(func.count()).select_from(InspectionEvent).where(
            InspectionEvent.case_id == case_id,
            InspectionEvent.event_type == InspectionEventType.DECISION_ISSUED,
        )) == 0
        assert session.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == decision_id,
        )) == 0

    # An accepted submission remains possible with the original version
    # and a new UUID; the invalid intent was not silently made official.
    success = write(pg_engine, SERVICE.record_qdkt_issued_decision,
                    **dict(args, decision_id=str(uuid4()), roster_source="USER_ENTERED",
                           draft_id=None, draft_team_id=None, draft_team_revision=None))
    assert success["ordinal"] == 1
    assert success["roster_id"]
    assert success["legal_issuance_verified"] is False
    assert success["ready_to_render"] is False


def test_qdkt_draft_version_binding_is_case_scoped_scalar_read_and_preserves_dirty_orm(pg_engine):
    from backend.app.db.models.phase1 import (
        Document, DocumentVariant, DocumentVersion, StorageBinding,
    )
    from backend.app.db.enums import DocumentVariantType
    from backend.app.document.inspection_qd_kt_draft_version_binding import (
        QdKtDraftVersionBindingBlocked, require_qdkt_draft_version_binding,
    )
    from backend.app.document.inspection_qd_kt_team_snapshot_review import (
        DraftTeamSnapshot, TeamMemberAtDraft,
    )

    case_id, _ = seed(pg_engine)
    foreign_case, _ = seed(pg_engine)
    with Session(pg_engine) as db:
        document = Document(
            case_id=case_id, family_code="INSPECTION_QD_KT",
            document_type_code="QDKT", title="Synthetic QDKT editable source",
        )
        db.add(document); db.flush()
        variant = DocumentVariant(
            document_id=document.id, variant_type=DocumentVariantType.EDITABLE_DOCX,
            language_code="vi",
        )
        db.add(variant); db.flush()
        storage = StorageBinding(
            case_id=case_id, relative_path="case/qdkt/synthetic.docx",
            storage_class="synology_legacy",
        )
        other_storage = StorageBinding(
            case_id=foreign_case, relative_path="foreign/qdkt/forbidden.docx",
            storage_class="synology_legacy",
        )
        db.add_all((storage, other_storage)); db.flush()
        version = DocumentVersion(
            document_variant_id=variant.id, version_no=1,
            storage_binding_id=storage.id, checksum_sha256="a" * 64,
            original_filename="synthetic.docx",
        )
        db.add(version); db.commit()
        version_id, storage_id, other_storage_id = version.id, storage.id, other_storage.id

    def proposal(owner=case_id):
        return DraftTeamSnapshot(
            case_id=owner, draft_id=str(uuid4()),
            document_version_id=version_id, team_id=str(uuid4()),
            team_revision=1,
            members=(TeamMemberAtDraft(
                str(uuid4()), "Synthetic inspector", "LEADER", "Inspector",
            ),),
        )
    with Session(pg_engine) as db:
        cached = db.get(DocumentVersion, version_id)
        cached.checksum_sha256 = "f" * 64  # pending modification must survive
        before = cached.checksum_sha256
        flushed = []
        def fail_flush(*_):
            flushed.append(True)
            raise AssertionError("Version check may not autoflush dirty ORM rows")
        event.listen(db, "before_flush", fail_flush)
        try:
            result = require_qdkt_draft_version_binding(db, snapshot=proposal())
            assert result.document_version_id == version_id
            assert result.stored_checksum_sha256 == "a" * 64
            assert result.confirmed_binary_roster_match is False
            assert result.approved_decision_link is False
            assert cached.checksum_sha256 == before
            assert cached in db.dirty
            assert not flushed
            with pytest.raises(QdKtDraftVersionBindingBlocked, match="OWNER_MISMATCH"):
                require_qdkt_draft_version_binding(db, snapshot=proposal(foreign_case))
            assert cached.checksum_sha256 == before
        finally:
            event.remove(db, "before_flush", fail_flush)
            db.rollback()
    # The storage-binding owner must match the registered Case, even when
    # the document and variant IDs are otherwise valid.
    with Session(pg_engine) as db:
        version = db.get(DocumentVersion, version_id)
        version.storage_binding_id = other_storage_id
        db.commit()
    with Session(pg_engine) as db:
        with pytest.raises(QdKtDraftVersionBindingBlocked, match="STORAGE_OWNER_MISMATCH"):
            require_qdkt_draft_version_binding(db, snapshot=proposal())
    # Correct Case/storage/checksum cannot reclassify a signed PDF or scan
    # into an editable draft DOCX. Type is persisted at variant owner.
    with Session(pg_engine) as db:
        version = db.get(DocumentVersion, version_id)
        variant = db.get(DocumentVariant, version.document_variant_id)
        version.storage_binding_id = storage_id
        variant.variant_type = DocumentVariantType.SCANNED_PDF
        db.commit()
    with Session(pg_engine) as db:
        with pytest.raises(QdKtDraftVersionBindingBlocked, match="NOT_EDITABLE_DOCX"):
            require_qdkt_draft_version_binding(db, snapshot=proposal())



def test_qdkt_preparation_exact_readback_preserves_foreign_pending_drafts(pg_engine):
    """Case-scoped readback never auto-flushes or overwrites unrelated ORM work."""
    case_id, _ = seed(pg_engine)
    other_case_id, _ = seed(pg_engine)
    preparation_id = str(uuid4())
    saved = write(
        pg_engine, SERVICE.save_qdkt_preparation,
        case_id=case_id, preparation_id=preparation_id, purpose="INITIAL",
        notes="Only this Case", expected_version=None, reason="Prepare",
    )
    with Session(pg_engine) as session:
        draft = CapaCycle(case_id=other_case_id, round_no=1, requested_on=DAY,
                          notes="Must remain pending")
        session.add(draft)
        flushes = []
        def forbid_flush(*_):
            flushes.append(True)
            raise AssertionError("Preparation readback must never autoflush")
        event.listen(session, "before_flush", forbid_flush)
        try:
            read = SERVICE.get_qdkt_preparation(
                session, case_id=case_id, preparation_id=preparation_id, user=USER,
            )
            assert read == saved
            assert draft in session.new
            assert not flushes
            with pytest.raises(HTTPException) as crossed:
                SERVICE.get_qdkt_preparation(
                    session, case_id=other_case_id,
                    preparation_id=preparation_id, user=USER,
                )
            assert crossed.value.status_code == 404
            with pytest.raises(HTTPException) as missing:
                SERVICE.get_qdkt_preparation(
                    session, case_id=case_id,
                    preparation_id=str(uuid4()), user=USER,
                )
            assert missing.value.status_code == 404
            assert draft in session.new
            assert not flushes
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


def test_case_transition_refuses_pending_nonissuance_before_autoflush(pg_engine):
    """A state transition cannot implicitly persist a staged legal refusal."""
    case_id, _site_id = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as session:
        case = session.get(Case, case_id)
        version = case.row_version
        actor_id = session.scalar(
            select(AuditEvent.actor_user_id)
            .where(AuditEvent.actor_user_id.is_not(None))
            .limit(1)
        )
        assert actor_id is not None
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        pending = CaseCertificateNonissuanceDecision(
            case_id=case_id, decided_on=DAY,
            decision_reference="UNSAVED-TRANSITION-REFUSAL",
            explanation="Synthetic unsubmitted decision",
            recorded_by_user_id=actor_id,
        )
        session.add(pending)
        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Case transition autoflushed a legal refusal draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.transition_case(
                    session, case_id=case_id,
                    target_state=CaseState.AWAITING_CERTIFICATE_DECISION.value,
                    expected_version=version, reason="synthetic pending refusal",
                    user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert pending in session.new
            assert case.state == CaseState.INSPECTION_COMPLETED
            with session.no_autoflush:
                assert session.scalar(
                    select(Case.state).where(Case.id == case_id)
                ) == CaseState.INSPECTION_COMPLETED
                assert session.scalar(
                    select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                    .where(CaseCertificateNonissuanceDecision.case_id == case_id)
                ) == 0
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize(
    "draft_kind",
    [
        "other_case_pending_capa",
        "other_case_pending_nonissuance",
        "other_case_pending_approval",
        "other_case_dirty",
        "other_case_deleted",
    ],
)
def test_case_transition_rejects_unrelated_session_drafts_before_autoflush(pg_engine, draft_kind):
    """A Case transition cannot implicitly persist drafts for a different Case.

    The transition's eligibility SELECT is autoflush-capable. Its Session-wide
    mutation gate must reject unrelated intents before any flush or Case audit.
    """
    case_id, _site_id = seed(pg_engine)
    other_case_id, _other_site = seed(pg_engine)
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as session:
        case = session.get(Case, case_id)
        other = session.get(Case, other_case_id)
        version = case.row_version
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        original_other_scope = other.scope_code

        if draft_kind == "other_case_pending_capa":
            staged = CapaCycle(
                case_id=other_case_id, round_no=1, status="requested",
                requested_on=DAY, incoming_reference="UNSAVED-OTHER-CAPA",
            )
            session.add(staged)
        elif draft_kind == "other_case_pending_nonissuance":
            actor_id = session.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            assert actor_id is not None
            staged = CaseCertificateNonissuanceDecision(
                case_id=other_case_id, decided_on=DAY,
                decision_reference="UNSAVED-OTHER-REFUSAL",
                explanation="Synthetic unrelated legal refusal",
                recorded_by_user_id=actor_id,
            )
            session.add(staged)
        elif draft_kind == "other_case_pending_approval":
            staged = InspectionApprovalSubmission(
                case_id=other_case_id, stage="PCT", round_no=1,
                reference="UNSAVED-OTHER-PCT", submitted_on=DAY,
            )
            session.add(staged)
        elif draft_kind == "other_case_dirty":
            staged = other
            other.scope_code = "UNSAVED-OTHER-CASE-CHANGE"
        else:
            staged = other
            session.delete(other)

        flushes = []

        def forbid_flush(*_args):
            flushes.append(True)
            raise AssertionError("Case transition autoflushed an unrelated draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            with pytest.raises(HTTPException) as blocked:
                SERVICE.transition_case(
                    session, case_id=case_id,
                    target_state=CaseState.AWAITING_CERTIFICATE_DECISION.value,
                    expected_version=version,
                    reason="synthetic unrelated Session draft",
                    user=USER,
                )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            assert case.state == CaseState.INSPECTION_COMPLETED
            if draft_kind.startswith("other_case_pending"):
                assert staged in session.new
            elif draft_kind == "other_case_dirty":
                assert other in session.dirty
                assert other.scope_code == "UNSAVED-OTHER-CASE-CHANGE"
            else:
                assert other in session.deleted
            with session.no_autoflush:
                assert session.scalar(
                    select(Case.state).where(Case.id == case_id)
                ) == CaseState.INSPECTION_COMPLETED
                assert session.scalar(
                    select(Case.scope_code).where(Case.id == other_case_id)
                ) == original_other_scope
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
                if draft_kind == "other_case_pending_capa":
                    assert session.scalar(
                        select(func.count()).select_from(CapaCycle)
                        .where(CapaCycle.case_id == other_case_id)
                    ) == 0
                elif draft_kind == "other_case_pending_nonissuance":
                    assert session.scalar(
                        select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                        .where(CaseCertificateNonissuanceDecision.case_id == other_case_id)
                    ) == 0
                elif draft_kind == "other_case_pending_approval":
                    assert session.scalar(
                        select(func.count()).select_from(InspectionApprovalSubmission)
                        .where(InspectionApprovalSubmission.case_id == other_case_id)
                    ) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()


@pytest.mark.parametrize("operation", ["prepare", "render"])
@pytest.mark.parametrize(
    "draft_kind",
    ["pending_capa", "pending_nonissuance", "pending_approval", "dirty_case", "deleted_case"],
)
def test_document_generation_rejects_unrelated_session_drafts_without_flush(
    pg_engine, operation, draft_kind,
):
    """A document create/render may not autoflush another Case's operator draft."""
    from types import SimpleNamespace
    from backend.app.services.document_api import DocumentWorkflowService

    case_id, _site_id = seed(pg_engine)
    other_case_id, _other_site = seed(pg_engine)
    with Session(pg_engine) as session:
        other = session.get(Case, other_case_id)
        original_scope = other.scope_code
        audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
        documents_before = session.scalar(select(func.count()).select_from(Document))
        if draft_kind == "pending_capa":
            staged = CapaCycle(
                case_id=other_case_id, round_no=1, status="requested",
                requested_on=DAY, incoming_reference="UNSAVED-DOC-CAPA",
            )
            session.add(staged)
        elif draft_kind == "pending_nonissuance":
            actor_id = session.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            # The owner table can be empty on a disposable schema.
            if actor_id is None:
                from backend.app.db.models.phase1 import AppUser
                actor = AppUser(username=f"doc-test-{uuid4()}", display_name="Synthetic")
                session.add(actor)
                session.flush()
                actor_id = actor.id
                audits_before = session.scalar(select(func.count()).select_from(AuditEvent))
            staged = CaseCertificateNonissuanceDecision(
                case_id=other_case_id, decided_on=DAY,
                decision_reference="UNSAVED-DOC-REFUSAL",
                explanation="Synthetic pending decision",
                recorded_by_user_id=actor_id,
            )
            session.add(staged)
        elif draft_kind == "pending_approval":
            staged = InspectionApprovalSubmission(
                case_id=other_case_id, stage="PCT", round_no=1,
                reference="UNSAVED-DOC-PCT", submitted_on=DAY,
            )
            session.add(staged)
        elif draft_kind == "dirty_case":
            staged = other
            other.scope_code = "UNSAVED-DOC-OTHER-CASE"
        else:
            staged = other
            session.delete(other)

        flushes = []

        def reject_flush(*_args):
            flushes.append(True)
            raise AssertionError("Document command autoflushed a separate operator draft")

        event.listen(session, "before_flush", reject_flush)
        try:
            service = DocumentWorkflowService()
            with pytest.raises(HTTPException) as blocked:
                if operation == "prepare":
                    service.prepare_generation(
                        session, storage=None,
                        payload={"family_code": "SYNTHETIC_DOC",
                                 "case_id": case_id},
                        user=USER,
                    )
                else:
                    service.render_template_docx(
                        session, storage=SimpleNamespace(),
                        payload={"family_code": "SYNTHETIC_DOC",
                                 "case_id": case_id},
                        user=USER,
                    )
            assert blocked.value.status_code == 409
            assert "uncommitted" in str(blocked.value.detail).lower()
            assert not flushes
            if draft_kind.startswith("pending_"):
                assert staged in session.new
            elif draft_kind == "dirty_case":
                assert other in session.dirty
                assert other.scope_code == "UNSAVED-DOC-OTHER-CASE"
            else:
                assert other in session.deleted
            with session.no_autoflush:
                assert session.scalar(select(func.count()).select_from(AuditEvent)) == audits_before
                assert session.scalar(select(func.count()).select_from(Document)) == documents_before
                assert session.scalar(
                    select(Case.scope_code).where(Case.id == other_case_id)
                ) == original_scope
                assert session.scalar(
                    select(Case.state).where(Case.id == case_id)
                ) == CaseState.INSPECTION_IN_PROGRESS
        finally:
            event.remove(session, "before_flush", reject_flush)
            session.rollback()


@pytest.mark.parametrize(
    "read_kind",
    ["document", "generation_run", "khkt_readiness"],
)
@pytest.mark.parametrize(
    "draft_kind",
    ["pending_capa", "pending_nonissuance", "dirty_other_case", "deleted_other_case"],
)
def test_document_read_only_entrypoints_do_not_flush_unrelated_drafts(
    pg_engine, read_kind, draft_kind,
):
    """GET paths must not persist another Case's edits, inserts or deletes."""
    from backend.app.services.document_api import DocumentWorkflowService

    case_id, _site_id = seed(pg_engine)
    other_case_id, _other_site_id = seed(pg_engine)
    # Ensure a committed audit actor exists for the non-issuance fixture.
    transition(pg_engine, case_id, "inspection_completed")
    with Session(pg_engine) as session:
        other_case = session.get(Case, other_case_id)
        original_scope = other_case.scope_code
        audit_before = session.scalar(select(func.count()).select_from(AuditEvent))
        if draft_kind == "pending_capa":
            staged = CapaCycle(
                case_id=other_case_id,
                round_no=1, status="requested", requested_on=DAY,
                incoming_reference="UNSAVED-DOC-GET-CAPA",
            )
            session.add(staged)
        elif draft_kind == "pending_nonissuance":
            actor_id = session.scalar(
                select(AuditEvent.actor_user_id)
                .where(AuditEvent.actor_user_id.is_not(None)).limit(1)
            )
            assert actor_id is not None
            staged = CaseCertificateNonissuanceDecision(
                case_id=other_case_id,
                decided_on=DAY, decision_reference="UNSAVED-DOC-GET-REFUSAL",
                explanation="Synthetic read-only safety check",
                recorded_by_user_id=actor_id,
            )
            session.add(staged)
        elif draft_kind == "dirty_other_case":
            staged = other_case
            other_case.scope_code = "UNSAVED-DOC-GET-DRAFT"
        else:
            staged = other_case
            session.delete(other_case)

        flush_events = []

        def forbid_flush(*_args):
            flush_events.append(True)
            raise AssertionError("Read-only document operation autoflushed a draft")

        event.listen(session, "before_flush", forbid_flush)
        try:
            service = DocumentWorkflowService()
            # Missing resources exercise actual select/get paths without
            # preparing a render, allocating output or modifying storage.
            with pytest.raises(HTTPException) as error:
                if read_kind == "document":
                    service.get_document(session, document_id=str(uuid4()))
                elif read_kind == "generation_run":
                    service.get_generation_run(session, generation_run_id=str(uuid4()))
                else:
                    service.get_case_inspection_plan_runtime_readiness(
                        session, case_id=str(uuid4()), storage=None,
                    )
            assert error.value.status_code == 404
            assert flush_events == []
            if draft_kind.startswith("pending_"):
                assert staged in session.new
            elif draft_kind == "dirty_other_case":
                assert other_case in session.dirty
                assert other_case.scope_code == "UNSAVED-DOC-GET-DRAFT"
            else:
                assert other_case in session.deleted
            with session.no_autoflush:
                assert session.scalar(
                    select(Case.scope_code).where(Case.id == other_case_id)
                ) == original_scope
                assert session.scalar(
                    select(func.count()).select_from(AuditEvent)
                ) == audit_before
                if draft_kind == "pending_capa":
                    assert session.scalar(
                        select(func.count()).select_from(CapaCycle)
                        .where(CapaCycle.case_id == other_case_id)
                    ) == 0
                elif draft_kind == "pending_nonissuance":
                    assert session.scalar(
                        select(func.count()).select_from(CaseCertificateNonissuanceDecision)
                        .where(CaseCertificateNonissuanceDecision.case_id == other_case_id)
                    ) == 0
        finally:
            event.remove(session, "before_flush", forbid_flush)
            session.rollback()
