"""V140 real PostgreSQL concurrency; disposable CI schema only."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError
from test_legacy_reconciliation_ledger_v112_postgres import pg, _review

UPDATE = sa.text('UPDATE "case" SET site_id=:site WHERE id=:case')
READ = sa.text('SELECT site_id FROM "case" WHERE id=:case')
INSERT = sa.text("""
    INSERT INTO legacy_reconciliation_review
      (id,case_id,site_id,source_snapshot_sha256,evidence_route,opened_by_user_id)
    VALUES (:id,:case,:site,:sha,'EXACT_IDENTITY_FOLDER_METADATA_ONLY',:user)
""")


def wait_for_block(engine, waiter, blocker):
    deadline = monotonic() + 8
    with engine.connect() as observer:
        while monotonic() < deadline:
            if observer.scalar(sa.text(
                "SELECT :blocker = ANY(pg_blocking_pids(:waiter))"
            ), {"blocker": blocker, "waiter": waiter}):
                return
            sleep(.025)
    pytest.fail("expected actual PostgreSQL blocking relationship not observed")


@pytest.mark.parametrize("first", ["insert", "move"])
@pytest.mark.parametrize("first_commit", [True, False])
@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"])
def test_v140_case_site_concurrent_transactions(pg, first, first_commit, isolation):
    engine, schema, ids = pg
    old, new, case, review = [str(uuid4()) for _ in range(4)]
    with engine.begin() as conn:
        for site in (old, new):
            conn.execute(sa.text("INSERT INTO site(id) VALUES (:id)"), {"id": site})
        conn.execute(sa.text('INSERT INTO "case"(id,site_id) VALUES (:id,:site)'),
                     {"id": case, "site": old})
    params = {"id": review, "case": case, "site": old, "sha": "d"*64,
              "user": ids["user-id"]}
    move = {"case": case, "site": new}
    ready = Event()
    waiter_pid = []

    def execute(conn, operation):
        if operation == "insert":
            conn.execute(INSERT, params)
        else:
            conn.execute(UPDATE, move)

    def competitor():
        with engine.connect().execution_options(isolation_level=isolation) as conn:
            tx = conn.begin()
            try:
                conn.exec_driver_sql("SET LOCAL lock_timeout = '15s'")
                conn.exec_driver_sql("SET LOCAL statement_timeout = '20s'")
                waiter_pid.append(conn.scalar(sa.text("SELECT pg_backend_pid()")))
                ready.set()
                execute(conn, "move" if first == "insert" else "insert")
                tx.commit()
                return "COMMITTED"
            except DBAPIError as exc:
                tx.rollback()
                return getattr(exc.orig, "sqlstate", None)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.connect().execution_options(isolation_level=isolation) as conn:
            tx = conn.begin()
            conn.exec_driver_sql("SET LOCAL statement_timeout = '20s'")
            blocker = conn.scalar(sa.text("SELECT pg_backend_pid()"))
            execute(conn, first)
            future = pool.submit(competitor)
            try:
                assert ready.wait(5)
                wait_for_block(engine, waiter_pid[0], blocker)
                if first_commit:
                    tx.commit()
                else:
                    tx.rollback()
            finally:
                if tx.is_active:
                    tx.rollback()
            outcome = future.result(timeout=25)
    # At higher isolation PostgreSQL may abort the waiter with serialization
    # failure rather than a FK violation. Lock timeouts are NOT accepted.
    if first_commit:
        assert outcome in ({"23503"} if isolation == "READ COMMITTED" else {"23503", "40001"})
    else:
        assert outcome == "COMMITTED"
    winner = first if first_commit else ("move" if first == "insert" else "insert")
    with engine.connect() as conn:
        assert str(conn.scalar(READ, {"case": case})) == (old if winner == "insert" else new)
        count = conn.scalar(sa.text("SELECT count(*) FROM legacy_reconciliation_review WHERE id=:id"),
                            {"id": review})
        assert count == int(winner == "insert")
        assert conn.scalar(sa.text("""
            SELECT count(*) FROM legacy_reconciliation_review r
            LEFT JOIN "case" c ON c.id=r.case_id AND c.site_id=r.site_id
            WHERE c.id IS NULL
        """)) == 0


@pytest.mark.parametrize("first_commit", [True, False])
def test_v140_duplicate_intake_reservation(pg, first_commit):
    engine, schema, ids = pg
    site, case = str(uuid4()), str(uuid4())
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO site(id) VALUES (:id)"), {"id": site})
        conn.execute(sa.text('INSERT INTO "case"(id,site_id) VALUES (:id,:site)'),
                     {"id": case, "site": site})
    p = {"case": case, "site": site, "sha": "e"*64, "user": ids["user-id"]}
    ready = Event()
    waiter_pid = []
    first_id, second_id = str(uuid4()), str(uuid4())

    def competitor():
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                conn.exec_driver_sql("SET LOCAL lock_timeout = '15s'")
                conn.exec_driver_sql("SET LOCAL statement_timeout = '20s'")
                waiter_pid.append(conn.scalar(sa.text("SELECT pg_backend_pid()")))
                ready.set()
                conn.execute(INSERT, dict(p, id=second_id))
                tx.commit()
                return "COMMITTED"
            except DBAPIError as exc:
                tx.rollback()
                assert getattr(exc.orig, "sqlstate", None) == "23505"
                assert "uq_legacy_review_case_snapshot" in str(exc)
                return "DUPLICATE"

    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.connect() as conn:
            tx = conn.begin()
            blocker = conn.scalar(sa.text("SELECT pg_backend_pid()"))
            conn.execute(INSERT, dict(p, id=first_id))
            future = pool.submit(competitor)
            try:
                assert ready.wait(5)
                wait_for_block(engine, waiter_pid[0], blocker)
                if first_commit:
                    tx.commit()
                else:
                    tx.rollback()
            finally:
                if tx.is_active:
                    tx.rollback()
            assert future.result(timeout=25) == ("DUPLICATE" if first_commit else "COMMITTED")
    with engine.connect() as conn:
        rows = conn.scalars(sa.text("""
            SELECT id FROM legacy_reconciliation_review
            WHERE case_id=:case AND source_snapshot_sha256=:sha
        """), p).all()
        assert [str(row) for row in rows] == [first_id if first_commit else second_id]
