"""Real ASGI HTTP contract for actual visits on a disposable SQLite Case.

This qualifies the frontend-facing route, not browser UI or live Google OIDC.
Only synthetic Case data is used; no historic source rows are imported.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.enums import CaseState
from backend.app.db.models.phase1 import (
    AuditEvent, Case, Company, InspectionOutcome, InspectionPeriodSegment, Site,
)
from backend.app.main import create_app


@pytest.fixture
def endpoint(tmp_path):
    database = tmp_path / "inspection-period-asgi.sqlite"
    url = f"sqlite:///{database.as_posix()}"
    engine = create_engine(url, future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(legal_name="ASGI synthetic company")
        db.add(company)
        db.flush()
        site = Site(company_id=company.id, site_name="ASGI synthetic site")
        db.add(site)
        db.flush()
        case = Case(site_id=site.id, gxp_type="GMP",
                    state=CaseState.INSPECTION_COMPLETED)
        db.add(case)
        db.flush()
        outcome = InspectionOutcome(
            case_id=case.id, inspection_period_state="KNOWN",
            inspected_on=None, inspected_to_on=None,
        )
        db.add(outcome)
        db.flush()
        db.add(InspectionPeriodSegment(
            inspection_outcome_id=outcome.id, ordinal=1,
            started_on=date(2026, 11, 11),
            ended_on=date(2026, 11, 11),
        ))
        db.commit()
        case_id, outcome_id, version = case.id, outcome.id, outcome.row_version
    app = create_app(url, app_env={"AUTH_MODE": "header_stub"})

    def call(method, path, payload=None, *, role="admin"):
        async def invoke():
            body = b"" if payload is None else json.dumps(payload).encode()
            messages = []
            received = False

            async def receive():
                nonlocal received
                if not received:
                    received = True
                    return {"type": "http.request", "body": body,
                            "more_body": False}
                await asyncio.Future()

            async def send(message):
                messages.append(message)

            headers = [
                (b"content-type", b"application/json"),
                (b"x-auth-user", b"period-asgi-synthetic"),
                (b"x-auth-role", role.encode()),
            ]
            await app({
                "type": "http", "asgi": {"version": "3.0"},
                "http_version": "1.1", "method": method,
                "scheme": "http", "path": path, "raw_path": path.encode(),
                "query_string": b"", "headers": headers,
                "client": ("127.0.0.1", 12345),
                "server": ("localhost", 80), "root_path": "",
            }, receive, send)
            response = next(m for m in messages
                            if m["type"] == "http.response.start")
            raw = b"".join(m.get("body", b"") for m in messages
                           if m["type"] == "http.response.body")
            return response["status"], (json.loads(raw) if raw else None)

        return asyncio.run(invoke())

    try:
        yield engine, case_id, outcome_id, version, call
    finally:
        engine.dispose()


def payload(version, segments):
    return {
        "expected_version": version,
        "segments": segments,
        "reason": "Synthetic HTTP UAT period case",
    }


VALID = [
    {"ordinal": 1, "started_on": "2026-11-12", "ended_on": "2026-11-13"},
    {"ordinal": 2, "started_on": "2026-11-14", "ended_on": "2026-11-15"},
]


@pytest.mark.parametrize("segments", [
    [
        {"ordinal": 1, "started_on": "2026-11-12", "ended_on": "2026-11-13"},
        {"ordinal": 2, "started_on": "2026-11-13", "ended_on": "2026-11-14"},
    ],
    [
        {"ordinal": 1, "started_on": "2026-11-12", "ended_on": "2026-11-16"},
        {"ordinal": 2, "started_on": "2026-11-14", "ended_on": "2026-11-15"},
    ],
    [
        {"ordinal": 1, "started_on": "2026-11-15", "ended_on": "2026-11-15"},
        {"ordinal": 2, "started_on": "2026-11-12", "ended_on": "2026-11-13"},
    ],
])
def test_asgi_invalid_multivisit_http_422_preserves_owner(endpoint, segments):
    engine, case_id, outcome_id, version, call = endpoint
    status, response = call(
        "PUT", f"/cases/{case_id}/outcome/period-segments",
        payload(version, segments),
    )
    assert status == 422
    assert "non-overlapping" in str(response)
    with Session(engine) as db:
        stage = db.get(InspectionOutcome, outcome_id)
        saved = list(db.scalars(select(InspectionPeriodSegment).where(
            InspectionPeriodSegment.inspection_outcome_id == outcome_id)))
        assert stage.row_version == version
        assert len(saved) == 1
        assert saved[0].started_on.isoformat() == "2026-11-11"
        assert db.scalar(select(func.count(AuditEvent.id))) == 0


def test_asgi_valid_multivisit_returns_contract_and_persists(endpoint):
    engine, case_id, outcome_id, version, call = endpoint
    status, response = call(
        "PUT", f"/cases/{case_id}/outcome/period-segments",
        payload(version, VALID),
    )
    assert status == 200, response
    assert response["inspection_period_state"] == "KNOWN"
    assert response["row_version"] > version
    assert response["inspected_on"] is None
    assert response["inspected_to_on"] is None
    with Session(engine) as db:
        saved = list(db.scalars(select(InspectionPeriodSegment).where(
            InspectionPeriodSegment.inspection_outcome_id == outcome_id
        ).order_by(InspectionPeriodSegment.ordinal)))
        assert [
            (x.ordinal, x.started_on.isoformat(), x.ended_on.isoformat())
            for x in saved
        ] == [(x["ordinal"], x["started_on"], x["ended_on"]) for x in VALID]
        assert db.scalar(select(func.count(AuditEvent.id))) == 1

    # The HTTP boundary must enforce optimistic concurrency on actual
    # Case/Outcome state, not merely validate date shape.
    status, _ = call(
        "PUT", f"/cases/{case_id}/outcome/period-segments",
        payload(version, VALID),
    )
    assert status == 409
    with Session(engine) as db:
        assert db.scalar(select(func.count(AuditEvent.id))) == 1


def test_asgi_invalid_date_shape_rejected_by_request_contract(endpoint):
    engine, case_id, outcome_id, version, call = endpoint
    status, _ = call(
        "PUT", f"/cases/{case_id}/outcome/period-segments",
        payload(version, [
            {"ordinal": 1, "started_on": "2026-99-99", "ended_on": "2026-11-15"},
        ]),
    )
    assert status == 422
    with Session(engine) as db:
        assert db.get(InspectionOutcome, outcome_id).row_version == version
        assert db.scalar(select(func.count(AuditEvent.id))) == 0


def test_asgi_reader_permission_denies_period_write(endpoint):
    engine, case_id, outcome_id, version, call = endpoint
    status, response = call(
        "PUT", f"/cases/{case_id}/outcome/period-segments",
        payload(version, VALID), role="reader",
    )
    assert status == 403, response
    with Session(engine) as db:
        assert db.get(InspectionOutcome, outcome_id).row_version == version
        assert db.scalar(select(func.count(AuditEvent.id))) == 0


def test_asgi_unknown_case_does_not_create_ghost_outcome(endpoint):
    from uuid import uuid4
    engine, case_id, outcome_id, version, call = endpoint
    status, response = call(
        "PUT", f"/cases/{uuid4()}/outcome/period-segments",
        payload(version, VALID),
    )
    assert status == 404, response
    with Session(engine) as db:
        assert db.scalar(select(func.count(InspectionOutcome.id))) == 1
        assert db.scalar(select(func.count(InspectionPeriodSegment.id))) == 1
        assert db.scalar(select(func.count(AuditEvent.id))) == 0


def test_asgi_rejects_noncontiguous_ordinals_without_write(endpoint):
    engine, case_id, outcome_id, version, call = endpoint
    status, response = call(
        "PUT", f"/cases/{case_id}/outcome/period-segments",
        payload(version, [
            {"ordinal": 1, "started_on": "2026-11-12", "ended_on": "2026-11-13"},
            {"ordinal": 3, "started_on": "2026-11-14", "ended_on": "2026-11-15"},
        ]),
    )
    assert status == 422, response
    with Session(engine) as db:
        assert db.get(InspectionOutcome, outcome_id).row_version == version
        assert db.scalar(select(func.count(AuditEvent.id))) == 0


def test_asgi_write_then_workspace_readback_is_canonical_and_ordered(endpoint):
    """The frontend reads the same authoritative visits after a successful write."""
    engine, case_id, outcome_id, version, call = endpoint
    before_status, before = call("GET", f"/cases/{case_id}/workspace")
    assert before_status == 200, before
    original = before["inspection"]
    assert original["inspection_period_edit_readiness"]["available"] is True
    assert original["inspection_period_edit_readiness"]["expected_version"] == version

    status, updated = call("PUT", f"/cases/{case_id}/outcome/period-segments",
                           payload(version, VALID))
    assert status == 200, updated

    read_status, restored = call("GET", f"/cases/{case_id}/workspace")
    assert read_status == 200, restored
    actual = restored["inspection"]
    assert actual["outcome_row_version"] == updated["row_version"]
    assert actual["inspection_period_edit_readiness"]["available"] is True
    assert actual["inspection_period_edit_readiness"]["expected_version"] == updated["row_version"]
    assert actual["inspection_period_state"] == "KNOWN"
    assert actual["inspected_on"] is None
    assert actual["inspected_to_on"] is None
    assert [(v["ordinal"], v["started_on"], v["ended_on"])
            for v in actual["inspection_period_segments"]] == [
        (v["ordinal"], v["started_on"], v["ended_on"]) for v in VALID
    ]
    assert len({v["id"] for v in actual["inspection_period_segments"]}) == 2


def test_asgi_unclassified_historical_period_is_readonly_even_with_scalar(endpoint):
    """Do not present legacy scalar-only dates as an editable canonical visit."""
    from sqlalchemy import update

    engine, case_id, outcome_id, version, call = endpoint
    with Session(engine) as db:
        db.execute(update(InspectionOutcome)
                   .where(InspectionOutcome.id == outcome_id)
                   .values(inspection_period_state=None,
                           inspected_on=date(2018, 1, 24),
                           inspected_to_on=None))
        db.execute(InspectionPeriodSegment.__table__.delete().where(
            InspectionPeriodSegment.inspection_outcome_id == outcome_id))
        db.commit()

    status, workspace = call("GET", f"/cases/{case_id}/workspace")
    assert status == 200, workspace
    inspection = workspace["inspection"]
    assert inspection["inspection_period_state"] is None
    assert inspection["inspected_on"] == "2018-01-24"
    assert inspection["inspection_period_segments"] == []
    readiness = inspection["inspection_period_edit_readiness"]
    assert readiness["available"] is False
    assert readiness["reason_code"] == "legacy_period_state_unclassified"

    status, response = call("PUT", f"/cases/{case_id}/outcome/period-segments",
                            payload(version, VALID))
    assert status == 409, response
    with Session(engine) as db:
        stage = db.get(InspectionOutcome, outcome_id)
        assert stage.row_version == version
        assert stage.inspection_period_state is None
        assert db.scalar(select(func.count(InspectionPeriodSegment.id))) == 0
        assert db.scalar(select(func.count(AuditEvent.id))) == 0


def test_asgi_readonly_role_gets_unavailable_edit_readiness(endpoint):
    engine, case_id, _, _, call = endpoint
    status, workspace = call("GET", f"/cases/{case_id}/workspace", role="reader")
    assert status == 200, workspace
    readiness = workspace["inspection"]["inspection_period_edit_readiness"]
    assert readiness["available"] is False
    assert readiness["reason_code"] == "missing_permission"
    assert readiness["required_permissions"] == ["inspection.edit"]
