"""V119 isolated PostgreSQL 16 idempotency reservation rehearsal (CI ONLY).

No ledger/business tables; no Alembic migration, no session/OIDC authentication.
Each synthetic NOLOGIN actor is a DB SET LOCAL ROLE simulation, not a real user.
"""
from __future__ import annotations

import os
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from tools.legacy_reconciliation_v119_disposable_idempotency import (
    classify_reservation,
)

DATABASE="gxp_qlcl_test"


def _url():
    if os.getenv("GXP_V119_DISPOSABLE_POSTGRES") != "1":
        pytest.skip("requires separately enabled disposable PostgreSQL service")
    assert os.getenv("GITHUB_ACTIONS") == "true"
    url=make_url(os.environ["DATABASE_URL"])
    assert url.get_backend_name()=="postgresql"
    assert url.host=="127.0.0.1" and url.port==5432
    assert url.database==DATABASE and url.username=="postgres" and url.password=="postgres"
    return url


@pytest.fixture(scope="module")
def pg_reservation():
    url=_url()
    schema="v119_"+uuid4().hex[:16]
    roles=["v119_actor_"+uuid4().hex[:12] for _ in range(2)]
    root=sa.create_engine(url,isolation_level="AUTOCOMMIT",future=True)
    engine=None
    schema_created=False
    created=[]
    try:
        with root.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_database()"))==DATABASE
            conn.exec_driver_sql('CREATE SCHEMA "'+schema+'"')
            schema_created=True
            conn.exec_driver_sql("""
                CREATE TABLE """+'"'+schema+'".reservation_demo'+""" (
                    actor_role text NOT NULL,
                    command_key text NOT NULL,
                    request_digest char(64) NOT NULL,
                    status text NOT NULL DEFAULT 'RESERVED_NO_LEDGER_WRITE',
                    PRIMARY KEY(actor_role,command_key),
                    CHECK(status = 'RESERVED_NO_LEDGER_WRITE'),
                    CHECK(length(request_digest)=64)
                )
            """)
            conn.exec_driver_sql(
                'ALTER TABLE "'+schema+'".reservation_demo ENABLE ROW LEVEL SECURITY'
            )
            conn.exec_driver_sql(
                'ALTER TABLE "'+schema+'".reservation_demo FORCE ROW LEVEL SECURITY'
            )
            conn.exec_driver_sql(
                'CREATE POLICY v119_actor_scope ON "'+schema+'".reservation_demo '
                'FOR ALL USING (actor_role = current_user) '
                'WITH CHECK (actor_role = current_user)'
            )
            for role in roles:
                conn.exec_driver_sql('CREATE ROLE "'+role+'" NOLOGIN NOSUPERUSER '
                                     'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION')
                created.append(role)
                conn.exec_driver_sql('GRANT USAGE ON SCHEMA "'+schema+'" TO "'+role+'"')
                conn.exec_driver_sql('GRANT SELECT,INSERT ON "'+schema+
                                     '".reservation_demo TO "'+role+'"')
        engine=sa.create_engine(url,future=True,connect_args={
            "options":"-csearch_path="+schema},pool_size=4,max_overflow=1)
        yield engine,schema,roles
    finally:
        if engine is not None:
            engine.dispose()
        with root.connect() as conn:
            if schema_created:
                conn.exec_driver_sql('DROP SCHEMA "'+schema+'" CASCADE')
            for role in reversed(created):
                conn.exec_driver_sql('DROP ROLE "'+role+'"')
        root.dispose()


def _reserve(conn,role,key,digest):
    conn.exec_driver_sql('SET LOCAL ROLE "'+role+'"')
    assert conn.scalar(sa.text("SELECT current_user"))==role
    assert conn.scalar(sa.text(
        "SELECT has_schema_privilege(current_user,current_schema(),'CREATE')"
    )) is False
    inserted=conn.execute(sa.text("""
        INSERT INTO reservation_demo(actor_role,command_key,request_digest)
        VALUES (current_user,:key,:digest)
        ON CONFLICT (actor_role,command_key) DO NOTHING
        RETURNING request_digest
    """),{"key":key,"digest":digest}).scalar_one_or_none()
    if inserted is not None:
        return "NEW_RESERVATION_ONLY"
    stored=conn.execute(sa.text("""
        SELECT request_digest FROM reservation_demo
        WHERE actor_role=current_user AND command_key=:key
    """),{"key":key}).scalar_one()
    return classify_reservation(
        trusted_session_role=role,stored_digest=stored,
        proposed_digest=digest,caller_actor_claim="untrusted-synthetic-user",
    )


def test_v119_pg_replay_scope_and_payload_conflict(pg_reservation):
    engine,schema,roles=pg_reservation
    key="synthetic-idempotency-key"
    with engine.begin() as conn:
        assert _reserve(conn,roles[0],key,"a"*64)=="NEW_RESERVATION_ONLY"
    with engine.begin() as conn:
        assert _reserve(conn,roles[0],key,"a"*64)=="IDENTICAL_REPLAY_NO_WRITE"
    with engine.begin() as conn:
        assert _reserve(conn,roles[0],key,"b"*64)=="CONFLICT_DIFFERENT_PAYLOAD_DENIED"
    # A synthetic actor cannot directly INSERT another actor's reservation.
    with engine.connect() as conn:
        tx=conn.begin()
        try:
            conn.exec_driver_sql('SET LOCAL ROLE "'+roles[0]+'"')
            with pytest.raises(sa.exc.DBAPIError) as exc:
                conn.execute(sa.text("""
                    INSERT INTO reservation_demo(actor_role,command_key,request_digest)
                    VALUES (:forged,:key,:digest)
                """),{"forged":roles[1],"key":"unauthorized-forgery","digest":"b"*64})
            assert getattr(exc.value.orig,"sqlstate",None)=="42501"
        finally:
            tx.rollback()
    # The same idempotency token cannot impersonate a different DB actor.
    with engine.begin() as conn:
        assert _reserve(conn,roles[1],key,"b"*64)=="NEW_RESERVATION_ONLY"
    with engine.connect() as conn:
        rows=conn.execute(sa.text(
            "SELECT actor_role,command_key,request_digest,status FROM reservation_demo"
        )).all()
        assert len(rows)==2
        assert all(r.status=="RESERVED_NO_LEDGER_WRITE" for r in rows)
        assert {r.actor_role for r in rows}==set(roles)
        assert all(r.command_key==key for r in rows)


def test_v119_concurrent_duplicate_never_reserves_two_rows(pg_reservation):
    engine,schema,roles=pg_reservation
    role=roles[0]
    key="concurrent-"+uuid4().hex
    first_inserted=Event()
    second_started=Event()
    first_may_commit=Event()
    outcomes=[]
    errors=[]

    def first():
        try:
            with engine.begin() as conn:
                assert _reserve(conn,role,key,"c"*64)=="NEW_RESERVATION_ONLY"
                first_inserted.set()
                assert first_may_commit.wait(timeout=12)
        except Exception as exc:
            errors.append(type(exc).__name__)
            first_inserted.set()

    def second():
        try:
            assert first_inserted.wait(timeout=12)
            with engine.begin() as conn:
                conn.exec_driver_sql("SET LOCAL lock_timeout='7s'")
                second_started.set()
                outcomes.append(_reserve(conn,role,key,"c"*64))
        except Exception as exc:
            errors.append(type(exc).__name__)
            second_started.set()

    t1=Thread(target=first,daemon=True)
    t2=Thread(target=second,daemon=True)
    t1.start()
    t2.start()
    assert second_started.wait(timeout=12)
    first_may_commit.set()
    t1.join(timeout=15)
    t2.join(timeout=15)
    assert not t1.is_alive() and not t2.is_alive()
    assert errors==[]
    assert outcomes==["IDENTICAL_REPLAY_NO_WRITE"]
    with engine.connect() as conn:
        assert conn.scalar(sa.text("""
            SELECT count(*) FROM reservation_demo
            WHERE actor_role=:actor AND command_key=:key
        """),{"actor":role,"key":key})==1
