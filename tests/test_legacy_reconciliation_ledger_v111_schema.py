"""V111 disposable SQLite schema qualification, no rehearsal DB or SMB usage."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError, OperationalError

from backend.app.db.base import Base
from backend.app.db.models.legacy_reconciliation import (
    LegacyReconciliationReview, LegacyReconciliationEvidence,
    LegacyReconciliationReviewEvent, REVIEW_ROUTE_CODES, EVENT_TYPES,
)


def _revision():
    p = (Path(__file__).parents[1] / "migrations/versions" /
         "20261209_0035_legacy_reconciliation_review_ledger.py")
    spec = importlib.util.spec_from_file_location("v111_revision_test", p)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_v111_model_metadata_exactly_matches_revision_and_no_writable_state():
    tables = Base.metadata.tables
    assert {t.__tablename__ for t in (
        LegacyReconciliationReview, LegacyReconciliationEvidence,
        LegacyReconciliationReviewEvent,
    )}.issubset(tables)
    assert _revision().revision == "20261209_0035"
    assert _revision().down_revision == "20261125_0034"
    assert len(REVIEW_ROUTE_CODES) == 6
    assert "APPROVED" not in EVENT_TYPES
    assert "MIGRATED" not in EVENT_TYPES
    assert "APPROVED_FOR_STORAGE_WRITE" not in EVENT_TYPES
    assert str(LegacyReconciliationEvidence.__table__.c.verification_status.server_default.arg) == "UNVERIFIED"
    assert len(_revision().TABLES) == 3
    for table in _revision().TABLES:
        assert table in tables
    assert set(_revision().ROUTES) == set(REVIEW_ROUTE_CODES)


@pytest.fixture
def db():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        for table in ("case", "site", "app_user"):
            columns = "id VARCHAR(36) PRIMARY KEY"
            if table == "case":
                columns += ", site_id VARCHAR(36) NOT NULL"
            conn.exec_driver_sql(f'CREATE TABLE "{table}" ({columns})')
        for table in ("case", "site", "app_user"):
            if table == "case":
                conn.execute(sa.text('INSERT INTO "case" (id, site_id) VALUES (:id, :site)'),
                             {"id": "case-id", "site": "site-id"})
            else:
                conn.execute(sa.text(f'INSERT INTO "{table}" (id) VALUES (:id)'),
                             {"id": table + "-id"})
        revision = _revision()
        context = MigrationContext.configure(conn)
        with Operations.context(context):
            revision.upgrade()
    yield engine
    engine.dispose()


def _review(db, *, case="case-id", site="site-id", user="app_user-id"):
    with db.begin() as conn:
        conn.execute(sa.text("""
            INSERT INTO legacy_reconciliation_review
            (id, case_id, site_id, source_snapshot_sha256, evidence_route,
             opened_by_user_id)
            VALUES (:id, :case, :site, :sha, :route, :user)
        """), {"id": "review-id", "case": case, "site": site, "sha": "a"*64,
               "route": "EXACT_IDENTITY_FOLDER_METADATA_ONLY", "user": user})


def test_v111_fresh_migration_creates_empty_intake_only_tables(db):
    with db.connect() as conn:
        for table in _revision().TABLES:
            assert conn.scalar(sa.text("SELECT count(*) FROM " + table)) == 0
        assert set(_revision().TABLES).issubset(sa.inspect(conn).get_table_names())
        triggers = conn.execute(sa.text(
            "SELECT name FROM sqlite_master WHERE type='trigger' "
            "AND (name LIKE 'trg_legacy_reconciliation_%' "
            "OR name = 'trg_legacy_review_event_insert_chain')"
        )).scalars().all()
        assert len(triggers) == 7


def test_v111_intake_is_pending_and_append_only(db):
    _review(db)
    with db.begin() as conn:
        assert conn.scalar(sa.text(
            "SELECT initial_state FROM legacy_reconciliation_review"
        )) == "AWAITING_INDEPENDENT_EVIDENCE"
    with pytest.raises((IntegrityError, OperationalError)):
        with db.begin() as conn:
            conn.execute(sa.text(
                "UPDATE legacy_reconciliation_review SET intake_version=2"
            ))
    with pytest.raises((IntegrityError, OperationalError)):
        with db.begin() as conn:
            conn.execute(sa.text("DELETE FROM legacy_reconciliation_review"))


def test_v111_no_approval_or_verified_claim_even_with_insert(db):
    _review(db)
    for bad_route in ("APPROVED", "MIGRATED"):
        with pytest.raises(IntegrityError):
            with db.begin() as conn:
                conn.execute(sa.text("""
                    INSERT INTO legacy_reconciliation_review
                    (id,case_id,site_id,source_snapshot_sha256,evidence_route,
                     opened_by_user_id)
                    VALUES (:id,'case-id','site-id',:sha,:route,'app_user-id')
                """), {"id": str(uuid.uuid4()), "sha": "b"*64, "route": bad_route})
    with pytest.raises(IntegrityError):
        with db.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO legacy_reconciliation_evidence
                (id,review_id,evidence_kind,claimed_content_sha256,
                 source_system,source_reference,verification_status,recorded_by_user_id)
                VALUES ('evidence-1','review-id','ISSUED_DECISION',:sha,
                        'mock','synthetic','VERIFIED','app_user-id')
            """), {"sha": "a"*64})
    with pytest.raises(IntegrityError):
        with db.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO legacy_reconciliation_review_event
                (id,review_id,sequence_no,event_type,actor_user_id,rationale)
                VALUES ('event-1','review-id',1,'APPROVED','app_user-id','fake')
            """))


def test_v111_append_only_evidence_events_and_sequence(db):
    _review(db)
    with db.begin() as conn:
        conn.execute(sa.text("""
            INSERT INTO legacy_reconciliation_evidence
            (id,review_id,evidence_kind,claimed_content_sha256,
             source_system,source_reference,recorded_by_user_id)
            VALUES ('evidence-1','review-id','ISSUED_DECISION',:sha,
                    'synthetic','evidence-ref','app_user-id')
        """), {"sha": "a"*64})
        conn.execute(sa.text("""
            INSERT INTO legacy_reconciliation_review_event
            (id,review_id,sequence_no,event_type,actor_user_id,rationale)
            VALUES ('event-1','review-id',1,'INTAKE_RECORDED','app_user-id','intake')
        """))
        conn.execute(sa.text("""
            INSERT INTO legacy_reconciliation_review_event
            (id,review_id,sequence_no,previous_event_id,event_type,
             actor_user_id,rationale)
            VALUES ('event-2','review-id',2,'event-1','REVIEW_NOTE',
                    'app_user-id','metadata note')
        """))
    for sql in (
        "UPDATE legacy_reconciliation_evidence SET verification_status='VERIFIED'",
        "DELETE FROM legacy_reconciliation_evidence",
        "UPDATE legacy_reconciliation_review_event SET event_type='REVIEW_REJECTED'",
        "DELETE FROM legacy_reconciliation_review_event",
    ):
        with pytest.raises((IntegrityError, OperationalError)):
            with db.begin() as conn:
                conn.execute(sa.text(sql))
    with pytest.raises(IntegrityError):
        with db.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO legacy_reconciliation_review_event
                (id,review_id,sequence_no,previous_event_id,event_type,
                 actor_user_id,rationale)
                VALUES ('event-3','review-id',2,'event-1','REVIEW_NOTE',
                        'app_user-id','duplicate sequence')
            """))


def test_v111_downgrade_rejects_nonempty_ledger(db):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    _review(db)
    with db.begin() as conn:
        context = MigrationContext.configure(conn)
        with Operations.context(context):
            with pytest.raises(RuntimeError, match="V111_LEDGER_DOWNGRADE_REQUIRES_EMPTY_TABLES"):
                _revision().downgrade()


def test_v111_downgrade_empty_tables_is_reversible():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as conn:
        for table in ("case", "site", "app_user"):
            columns = "id VARCHAR(36) PRIMARY KEY"
            if table == "case":
                columns += ", site_id VARCHAR(36) NOT NULL"
            conn.exec_driver_sql(f'CREATE TABLE "{table}" ({columns})')
        with Operations.context(MigrationContext.configure(conn)):
            r = _revision()
            r.upgrade()
            r.downgrade()
        for table in _revision().TABLES:
            assert table not in sa.inspect(conn).get_table_names()
    engine.dispose()


def test_v111_predecessor_cannot_cross_review_scope(db):
    _review(db)
    with db.begin() as conn:
        conn.execute(sa.text("""
            INSERT INTO legacy_reconciliation_review
            (id,case_id,site_id,source_snapshot_sha256,evidence_route,
             opened_by_user_id)
            VALUES ('second-review','case-id','site-id',:sha,
                    'SOURCE_YEAR_NOT_ACCESSIBLE','app_user-id')
        """), {"sha": "b" * 64})
        conn.execute(sa.text("""
            INSERT INTO legacy_reconciliation_review_event
            (id,review_id,sequence_no,event_type,actor_user_id,rationale)
            VALUES ('event-first','review-id',1,'INTAKE_RECORDED',
                    'app_user-id','first event')
        """))
    with pytest.raises(IntegrityError):
        with db.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO legacy_reconciliation_review_event
                (id,review_id,sequence_no,previous_event_id,event_type,
                 actor_user_id,rationale)
                VALUES ('cross-review-event','second-review',2,'event-first',
                        'REVIEW_NOTE','app_user-id','cross review rejected')
            """))
