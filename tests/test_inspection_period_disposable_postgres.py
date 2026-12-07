"""Disposable PostgreSQL transaction contract for inspection period materialization.

Opt-in only, isolated schema, localhost/gxp_qlcl_test only.
DO NOT run against rehearsal or production. This test proves rollback,
source-ordered visits, idempotency and atomic failure on real PostgreSQL.
"""
from __future__ import annotations

from datetime import date
from ipaddress import ip_address
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.enums import CaseState, LegacyEntityType
from backend.app.db.models.phase1 import (
    Company, Site, ProductionLine, Case, LegacyIdMap, InspectionOutcome,
    InspectionPeriodSegment, AppUser, AuditEvent, InspectionEvent,
)
from tools.materialize_inspection_period_segments import (
    PeriodMaterializationConflict, materialize_approved_periods,
)
from tools.plan_inspection_period_segment_reconciliation import plan_segments
from tools.backfill_inspection_outcome_periods import _case_record


def _require_disposable_local_url():
    if os.getenv("GXP_QA_DISPOSABLE_POSTGRES") != "YES_DISPOSABLE_ONLY":
        pytest.skip("disposable PostgreSQL explicit opt-in required")
    value = os.getenv("DATABASE_URL", "")
    if not value:
        pytest.fail("BLOCKED=DATABASE_URL_REQUIRED")
    url = make_url(value)
    if (not url.drivername.startswith("postgresql")
            or url.database != "gxp_qlcl_test"
            or url.host not in {"localhost", "127.0.0.1"}):
        pytest.fail("BLOCKED=NOT_LOCAL_DISPOSABLE_POSTGRES")
    return value


def _require_actual_loopback_server(db_name, server_addr):
    """Validate backend-reported endpoint; never trust URL hostname alone."""
    if db_name != "gxp_qlcl_test" or server_addr is None:
        raise RuntimeError("BLOCKED=POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE")
    try:
        address = ip_address(server_addr)
    except ValueError as exc:
        raise RuntimeError(
            "BLOCKED=POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE"
        ) from exc
    if address not in {ip_address("127.0.0.1"), ip_address("::1")}:
        raise RuntimeError("BLOCKED=POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE")




@pytest.fixture
def disposable_connection():
    url = _require_disposable_local_url()
    schema = "gxp_period_qa_" + uuid4().hex[:16]
    engine = create_engine(url, pool_pre_ping=True)
    # Connection outside any Case transaction owns isolated schema creation
    # and deletion. The random schema is never shared or used for production.
    with engine.connect() as conn:
        try:
            # A local hostname could be a TCP-forwarded remote server.
            # Refuse to create the isolated test schema unless PostgreSQL
            # itself attests to the exact disposable DB and loopback endpoint.
            # PostgreSQL inet::text may include /32 or /128 CIDR notation.
            # host(inet) returns the plain address suitable for exact matching.
            db_name, server_addr = conn.execute(text(
                "SELECT current_database(), host(inet_server_addr())"
            )).one()
            _require_actual_loopback_server(db_name, server_addr)
            conn.rollback()
            conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            conn.commit()
            conn.exec_driver_sql(f'SET search_path TO "{schema}", public')
            conn.commit()
            Base.metadata.create_all(conn, tables=[
                Company.__table__, Site.__table__, ProductionLine.__table__,
                Case.__table__,
                LegacyIdMap.__table__, InspectionOutcome.__table__,
                InspectionPeriodSegment.__table__,
                # Runtime service owns audit actor and visit events. Construct
                # this entire isolated schema in ONE metadata pass: a second
                # create_all(checkfirst=False) re-emits shared PG ENUM DDL.
                AppUser.__table__, AuditEvent.__table__,
                InspectionEvent.__table__,
            ], checkfirst=False)
            conn.commit()
            yield conn
        finally:
            if conn.in_transaction():
                conn.rollback()
            conn.exec_driver_sql("RESET search_path")
            conn.commit()
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            conn.commit()
    engine.dispose()


def _source(legacy_id, dates):
    return {"__source_ktra": {
        "ID": str(legacy_id), "Ngày K.tra": dates,
    }}


def _seed(conn):
    with Session(bind=conn, autoflush=False) as session:
        company = Company(legal_name="Disposable QA Company")
        session.add(company)
        session.flush()
        site = Site(company_id=company.id, site_name="Disposable QA Site")
        session.add(site)
        session.flush()
        cases = [
            (41, None, None, "20-21/10/2011"),
            (42, None, None, "20/10/2011; 23-24/10/2011"),
            (43, date(2011, 10, 21), None, "20-21/10/2011"),
        ]
        for ident, start, end, _ in cases:
            case = Case(
                legacy_inspection_id=ident, site_id=site.id,
                gxp_type="GMP", state=CaseState.APPLICATION_RECEIVED,
            )
            session.add(case)
            session.flush()
            session.add(LegacyIdMap(
                entity_type=LegacyEntityType.CASE, legacy_id=str(ident),
                target_table="case", target_entity_id=case.id,
            ))
            session.add(InspectionOutcome(
                case_id=case.id, inspected_on=start, inspected_to_on=end,
                inspection_period_state=None,
            ))
        session.flush()
        # Critical: Session.close() can ROLLBACK a Connection transaction
        # opened by that Session. Commit the disposable seed on the
        # Connection WHILE the Session is still open, before context exit.
        conn.commit()
    return [_source(ident, dates) for ident, _, _, dates in cases]


def _owner_projection(conn):
    with Session(bind=conn, autoflush=False) as session:
        cases = list(session.scalars(select(Case).order_by(Case.legacy_inspection_id)))
        mappings = list(session.scalars(select(LegacyIdMap)))
        outcomes = list(session.scalars(select(InspectionOutcome)))
        segments = list(session.scalars(select(InspectionPeriodSegment)))
        return [
            _case_record(
                case,
                [m for m in mappings if m.target_entity_id == case.id],
                [o for o in outcomes if o.case_id == case.id],
                [s for s in segments if any(
                    o.id == s.inspection_outcome_id for o in outcomes
                    if o.case_id == case.id
                )],
            )
            for case in cases
        ]


def _inspect(conn):
    with Session(bind=conn, autoflush=False) as session:
        outcomes = list(session.scalars(select(InspectionOutcome).join(
            Case, InspectionOutcome.case_id == Case.id
        ).order_by(Case.legacy_inspection_id)))
        visits = list(session.scalars(select(InspectionPeriodSegment)
            .order_by(InspectionPeriodSegment.inspection_outcome_id,
                      InspectionPeriodSegment.ordinal)))
        return {
            "scalars": [
                (o.inspected_on, o.inspected_to_on, o.inspection_period_state)
                for o in outcomes
            ],
            "visits": [(s.inspection_outcome_id, s.ordinal, s.started_on, s.ended_on)
                       for s in visits],
        }


def test_real_postgres_rollback_atomicity_and_idempotency(disposable_connection, monkeypatch):
    conn = disposable_connection
    sources = _seed(conn)
    initial = _inspect(conn)
    conn.rollback()
    assert len(initial["visits"]) == 0
    assert initial["scalars"][-1] == (date(2011, 10, 21), None, None)

    plan = plan_segments(sources, _owner_projection(conn))
    conn.rollback()
    assert plan["summary"]["statuses"] == {
        "CANDIDATE_SINGLE_SOURCE_VERIFIED": 1,
        "CANDIDATE_MULTI_SOURCE_VERIFIED": 1,
        "CONFLICT_SCALAR_DATE": 1,
    }

    # Successful stage of two approved owners; rollback must remove both.
    txn = conn.begin()
    with Session(bind=conn, autoflush=False) as session:
        result = materialize_approved_periods(
            session, audited_legacy_rows=sources,
            approved_legacy_ids={41, 42}, expected_plan=plan,
        )
        assert result["visits_inserted"] == 3
        assert result["outcomes_updated"] == 2
        assert result["already_materialized"] == 0
    assert len(_inspect(conn)["visits"]) == 3
    txn.rollback()
    assert _inspect(conn) == initial
    conn.rollback()

    # If the second owner fails AFTER the first one was staged, the caller
    # rollback must atomically undo that first owner's updates and segment.
    from tools import materialize_inspection_period_segments as writer
    original_locked = writer._locked_case_projection
    seen = []
    def fail_second(session, legacy_id):
        seen.append(legacy_id)
        if legacy_id == 42:
            raise PeriodMaterializationConflict("injected second-owner failure")
        return original_locked(session, legacy_id)
    txn = conn.begin()
    with monkeypatch.context() as patch:
        patch.setattr(writer, "_locked_case_projection", fail_second)
        with Session(bind=conn, autoflush=False) as session:
            with pytest.raises(PeriodMaterializationConflict,
                               match="injected second-owner failure"):
                materialize_approved_periods(
                    session, audited_legacy_rows=sources,
                    approved_legacy_ids={41, 42}, expected_plan=plan,
                )
    assert seen == [41, 42]
    assert len(_inspect(conn)["visits"]) == 1
    txn.rollback()
    assert _inspect(conn) == initial
    conn.rollback()

    # Repeat with commit IN DISPOSABLE SCHEMA ONLY, then assert idempotency.
    txn = conn.begin()
    with Session(bind=conn, autoflush=False) as session:
        materialize_approved_periods(
            session, audited_legacy_rows=sources,
            approved_legacy_ids={41, 42}, expected_plan=plan,
        )
    txn.commit()
    final = _inspect(conn)
    conn.rollback()
    assert len(final["visits"]) == 3
    assert final["scalars"] == [
        (date(2011, 10, 20), date(2011, 10, 21), "KNOWN"),
        (None, None, "KNOWN"),
        (date(2011, 10, 21), None, None),
    ]
    txn = conn.begin()
    with Session(bind=conn, autoflush=False) as session:
        second = materialize_approved_periods(
            session, audited_legacy_rows=sources,
            approved_legacy_ids={41, 42}, expected_plan=plan,
        )
        assert second["already_materialized"] == 2
        assert second["visits_inserted"] == 0
    txn.rollback()
    assert _inspect(conn) == final
    conn.rollback()

    # Conflict ID 43 can never be admitted using the source-approved plan.
    txn = conn.begin()
    with Session(bind=conn, autoflush=False) as session:
        with pytest.raises(PeriodMaterializationConflict, match="unqualified"):
            materialize_approved_periods(
                session, audited_legacy_rows=sources,
                approved_legacy_ids={43}, expected_plan=plan,
            )
    txn.rollback()
    assert _inspect(conn) == final


def test_real_postgres_lineage_only_case_owner(disposable_connection):
    from sqlalchemy import update

    conn = disposable_connection
    sources = _seed(conn)
    # A real historical Case may be linked only through LegacyIdMap.
    # Keep its mapping unchanged while clearing the nullable direct key.
    with conn.begin():
        conn.execute(update(Case).where(Case.legacy_inspection_id == 41)
                     .values(legacy_inspection_id=None))
    preview = plan_segments(sources, _owner_projection(conn))
    conn.rollback()
    eligible = {item["legacy_inspection_id"]: item for item in preview["records"]}
    assert eligible[41]["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED"

    txn = conn.begin()
    with Session(bind=conn, autoflush=False) as session:
        staged = materialize_approved_periods(
            session, audited_legacy_rows=sources,
            approved_legacy_ids={41}, expected_plan=preview,
        )
        assert staged["visits_inserted"] == 1
        assert staged["outcomes_updated"] == 1
    txn.rollback()
    assert _inspect(conn)["visits"] == []
    conn.rollback()


# Real authenticated runtime inspection-period writer, not the historical
# approved-source materializer. All writes stay inside the ephemeral schema.
@pytest.fixture
def runtime_period_owner(disposable_connection):
    conn = disposable_connection
    # Base schema, PG enum types, audit actor and inspection event tables were
    # created in one pass by disposable_connection before this seed.
    # No secondary metadata.create_all: checkfirst=False would recreate ENUMs.
    with Session(bind=conn, autoflush=False) as db:
        company = Company(legal_name="Synthetic runtime period company")
        db.add(company)
        db.flush()
        site = Site(company_id=company.id, site_name="Synthetic runtime period site")
        db.add(site)
        db.flush()
        case = Case(
            site_id=site.id, gxp_type="GMP",
            state=CaseState.INSPECTION_COMPLETED,
        )
        db.add(case)
        db.flush()
        outcome = InspectionOutcome(
            case_id=case.id,
            inspection_period_state="KNOWN",
            inspected_on=date(2026, 11, 11),
            inspected_to_on=date(2026, 11, 11),
        )
        db.add(outcome)
        db.flush()
        original = InspectionPeriodSegment(
            inspection_outcome_id=outcome.id, ordinal=1,
            started_on=date(2026, 11, 11),
            ended_on=date(2026, 11, 11),
        )
        db.add(original)
        db.flush()
        identity = (case.id, outcome.id, original.id, outcome.row_version)
        # Seed owns ONLY this freshly generated ephemeral cluster/schema.
        conn.commit()
    return conn, identity


def _runtime_replace(db, case_id, version, visits):
    from backend.app.auth import build_authenticated_user
    from backend.app.services.workflow import CaseWorkflowService

    user = build_authenticated_user(
        "ephemeral-period-operator", "manager",
        permissions={"inspection.edit"},
    )
    return CaseWorkflowService().upsert_inspection_period_segments(
        db, case_id=case_id, expected_version=version,
        segments=visits, reason="Disposable Postgres runtime visit check",
        user=user,
    )


@pytest.mark.parametrize("invalid", [
    [
        {"ordinal": 1, "started_on": date(2026, 11, 12),
         "ended_on": date(2026, 11, 13)},
        {"ordinal": 2, "started_on": date(2026, 11, 13),
         "ended_on": date(2026, 11, 14)},
    ],
    [
        {"ordinal": 1, "started_on": date(2026, 11, 12),
         "ended_on": date(2026, 11, 15)},
        {"ordinal": 2, "started_on": date(2026, 11, 13),
         "ended_on": date(2026, 11, 14)},
    ],
    [
        {"ordinal": 1, "started_on": date(2026, 11, 15),
         "ended_on": date(2026, 11, 15)},
        {"ordinal": 2, "started_on": date(2026, 11, 12),
         "ended_on": date(2026, 11, 13)},
    ],
])
def test_postgres_runtime_rejects_overlapping_visits_before_write(
        runtime_period_owner, invalid):
    from fastapi import HTTPException
    from sqlalchemy import event, func
    from backend.app.db.models.phase1 import AuditEvent, InspectionEvent

    conn, (case_id, outcome_id, segment_id, version) = runtime_period_owner
    with Session(bind=conn, autoflush=True) as db:
        pending = Company(legal_name="Pending unrelated Company draft")
        db.add(pending)
        executed = []
        flushed = []

        def capture_sql(_conn, _cursor, statement, _params, _ctx, _many):
            executed.append(statement.lstrip().split(None, 1)[0].upper())

        def capture_flush(_session, _ctx, _instances):
            flushed.append(True)

        event.listen(conn, "before_cursor_execute", capture_sql)
        event.listen(db, "before_flush", capture_flush)
        try:
            with pytest.raises(HTTPException) as err:
                _runtime_replace(db, case_id, version, invalid)
        finally:
            event.remove(conn, "before_cursor_execute", capture_sql)
            event.remove(db, "before_flush", capture_flush)
        assert err.value.status_code == 422
        assert "non-overlapping" in str(err.value.detail)
        assert not flushed and set(executed) <= {"SELECT"}
        assert pending in db.new
        db.rollback()

    with Session(bind=conn) as db:
        outcome = db.get(InspectionOutcome, outcome_id)
        segment = db.get(InspectionPeriodSegment, segment_id)
        assert outcome.row_version == version
        assert outcome.inspected_on == date(2026, 11, 11)
        assert outcome.inspected_to_on == date(2026, 11, 11)
        assert segment.started_on == date(2026, 11, 11)
        assert segment.ended_on == date(2026, 11, 11)
        assert db.scalar(select(func.count(AuditEvent.id))) == 0
        assert db.scalar(select(func.count(InspectionEvent.id))) == 0
        assert db.scalar(select(func.count(Company.id))) == 1
        db.rollback()


def test_postgres_runtime_valid_distinct_visits_commit_and_audit(
        runtime_period_owner):
    import json
    from sqlalchemy import func
    from backend.app.db.models.phase1 import AuditEvent, InspectionEvent

    conn, (case_id, outcome_id, _, version) = runtime_period_owner
    visits = [
        {"ordinal": 1, "started_on": date(2026, 11, 12),
         "ended_on": date(2026, 11, 13)},
        {"ordinal": 2, "started_on": date(2026, 11, 14),
         "ended_on": date(2026, 11, 15)},
    ]
    with Session(bind=conn, autoflush=False) as db:
        result = _runtime_replace(db, case_id, version, visits)
        assert result["row_version"] > version
        assert result["inspection_period_state"] == "KNOWN"
        assert result["inspected_on"] is None
        assert result["inspected_to_on"] is None
        # External connection owns test-schema commit, mirroring the
        # existing disposable materializer transaction contract.
        conn.commit()
    with Session(bind=conn, autoflush=False) as db:
        outcome = db.get(InspectionOutcome, outcome_id)
        actual = list(db.scalars(select(InspectionPeriodSegment).where(
            InspectionPeriodSegment.inspection_outcome_id == outcome_id,
        ).order_by(InspectionPeriodSegment.ordinal)))
        assert outcome.row_version > version
        assert outcome.inspection_period_state == "KNOWN"
        assert outcome.inspected_on is None and outcome.inspected_to_on is None
        assert [(x.ordinal, x.started_on, x.ended_on) for x in actual] == [
            (x["ordinal"], x["started_on"], x["ended_on"]) for x in visits
        ]
        audit = db.scalar(select(AuditEvent).where(
            AuditEvent.action == "inspection_period_segments.replace",
        ))
        assert audit is not None
        assert json.loads(audit.old_values_json)["segments"] == [
            {"ordinal": 1, "started_on": "2026-11-11",
             "ended_on": "2026-11-11"},
        ]
        assert json.loads(audit.new_values_json)["segments"] == [
            {"ordinal": 1, "started_on": "2026-11-12",
             "ended_on": "2026-11-13"},
            {"ordinal": 2, "started_on": "2026-11-14",
             "ended_on": "2026-11-15"},
        ]
        assert db.scalar(select(func.count(AuditEvent.id))) == 1
        assert db.scalar(select(func.count(InspectionEvent.id))) == 0
        db.rollback()


def test_postgres_runtime_valid_write_rollback_restores_owner(
        runtime_period_owner):
    from sqlalchemy import func
    from backend.app.db.models.phase1 import AuditEvent

    conn, (case_id, outcome_id, segment_id, version) = runtime_period_owner
    visits = [
        {"ordinal": 1, "started_on": date(2026, 11, 12),
         "ended_on": date(2026, 11, 12)},
        {"ordinal": 2, "started_on": date(2026, 11, 15),
         "ended_on": date(2026, 11, 15)},
    ]
    txn = conn.begin()
    with Session(bind=conn, autoflush=False) as db:
        changed = _runtime_replace(db, case_id, version, visits)
        assert changed["row_version"] > version
        assert len(list(db.scalars(select(InspectionPeriodSegment).where(
            InspectionPeriodSegment.inspection_outcome_id == outcome_id,
        )))) == 2
    txn.rollback()
    with Session(bind=conn) as db:
        original = db.get(InspectionPeriodSegment, segment_id)
        assert original is not None
        assert original.started_on == date(2026, 11, 11)
        assert original.ended_on == date(2026, 11, 11)
        outcome = db.get(InspectionOutcome, outcome_id)
        assert outcome.row_version == version
        assert outcome.inspected_on == date(2026, 11, 11)
        assert outcome.inspected_to_on == date(2026, 11, 11)
        assert db.scalar(select(func.count(InspectionPeriodSegment.id))) == 1
        assert db.scalar(select(func.count(AuditEvent.id))) == 0
        db.rollback()


def test_postgres_runtime_stale_version_denied_before_replace(
        runtime_period_owner):
    from fastapi import HTTPException
    from sqlalchemy import func
    from backend.app.db.models.phase1 import AuditEvent

    conn, (case_id, outcome_id, segment_id, version) = runtime_period_owner
    visits = [
        {"ordinal": 1, "started_on": date(2026, 11, 17),
         "ended_on": date(2026, 11, 18)},
    ]
    with Session(bind=conn, autoflush=False) as db:
        with pytest.raises(HTTPException) as err:
            _runtime_replace(db, case_id, version + 1, visits)
        assert err.value.status_code == 409
        db.rollback()
    with Session(bind=conn, autoflush=False) as db:
        segment = db.get(InspectionPeriodSegment, segment_id)
        outcome = db.get(InspectionOutcome, outcome_id)
        assert segment.started_on == date(2026, 11, 11)
        assert outcome.row_version == version
        assert db.scalar(select(func.count(AuditEvent.id))) == 0
        db.rollback()


def test_postgres_runtime_source_owned_unknown_state_denied(
        runtime_period_owner):
    from fastapi import HTTPException
    from sqlalchemy import func, update
    from backend.app.db.models.phase1 import AuditEvent

    conn, (case_id, outcome_id, segment_id, version) = runtime_period_owner
    conn.execute(update(InspectionOutcome).where(
        InspectionOutcome.id == outcome_id
    ).values(inspection_period_state=None))
    conn.commit()
    visits = [
        {"ordinal": 1, "started_on": date(2026, 11, 17),
         "ended_on": date(2026, 11, 18)},
    ]
    with Session(bind=conn) as db:
        with pytest.raises(HTTPException) as err:
            _runtime_replace(db, case_id, version, visits)
        assert err.value.status_code == 409
        db.rollback()
    with Session(bind=conn) as db:
        outcome = db.get(InspectionOutcome, outcome_id)
        segment = db.get(InspectionPeriodSegment, segment_id)
        assert outcome.inspection_period_state is None
        assert outcome.row_version == version
        assert segment.started_on == date(2026, 11, 11)
        assert db.scalar(select(func.count(AuditEvent.id))) == 0
        db.rollback()
