"""V112 PostgreSQL-only, CI-service-only ledger integrity qualification.

Never invoke against rehearsal, VM, staging or production. It creates and
drops one random schema inside the isolated GitHub Actions disposable Postgres
service DB. No file or SMB I/O and no alembic upgrade on any existing schema.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from alembic.migration import MigrationContext
from alembic.operations import Operations

ROOT = Path(__file__).resolve().parents[1]
DATABASE_NAME = "gxp_qlcl_test"
REVISION_FILE = ROOT / "migrations/versions/20261209_0035_legacy_reconciliation_review_ledger.py"


def _guard():
    if os.environ.get("GXP_V112_DISPOSABLE_POSTGRES") != "1":
        pytest.skip("V112 requires explicit disposable PostgreSQL opt-in")
    assert os.environ.get("GITHUB_ACTIONS") == "true", "V112 is CI-service-only"
    url = make_url(os.environ["DATABASE_URL"])
    assert url.get_backend_name() == "postgresql"
    assert url.host == "127.0.0.1" and url.port == 5432
    assert url.database == DATABASE_NAME
    assert url.username == "postgres" and url.password == "postgres"
    return url


def _revision():
    spec = importlib.util.spec_from_file_location("v112_revision0035", REVISION_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    assert module.revision == "20261209_0035"
    assert module.down_revision == "20261125_0034"
    return module


def _insert_review(conn, review_id, *, case_id="case-id", sha="a" * 64):
    conn.execute(sa.text("""
        INSERT INTO legacy_reconciliation_review
            (id,case_id,site_id,source_snapshot_sha256,evidence_route,opened_by_user_id)
        VALUES (:id,:case,'site-id',:sha,'EXACT_IDENTITY_FOLDER_METADATA_ONLY','user-id')
    """), {"id": review_id, "case": case_id, "sha": sha})


def _insert_event(conn, event_id, review_id, number=1, previous=None, kind="INTAKE_RECORDED"):
    conn.execute(sa.text("""
        INSERT INTO legacy_reconciliation_review_event
            (id,review_id,sequence_no,previous_event_id,event_type,actor_user_id,rationale)
        VALUES (:id,:review,:seq,:prev,:kind,'user-id','synthetic justification')
    """), {"id": event_id, "review": review_id, "seq": number,
           "prev": previous, "kind": kind})


@pytest.fixture(scope="module")
def pg():
    url = _guard()
    schema = "v112_" + uuid4().hex[:16]
    # This schema is not 'public', and never names a VM or rehearsal database.
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", future=True)
    scoped = None
    try:
        with admin.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_database()")) == DATABASE_NAME
            conn.exec_driver_sql('CREATE SCHEMA "' + schema + '"')
        scoped = sa.create_engine(
            url, future=True,
            connect_args={"options": "-csearch_path=" + schema},
            pool_size=3, max_overflow=2,
        )
        with scoped.begin() as conn:
            assert conn.scalar(sa.text("SELECT current_schema()")) == schema
            for parent in ("case", "site", "app_user"):
                columns = "id UUID PRIMARY KEY"
                if parent == "case":
                    columns += ", site_id UUID NOT NULL"
                conn.exec_driver_sql('CREATE TABLE "' + parent + '" (' + columns + ')')
            ids = {
                "case-id": str(uuid4()),
                "site-id": str(uuid4()),
                "user-id": str(uuid4()),
            }
            for parent, alias in (("case", "case-id"), ("site", "site-id"),
                                  ("app_user", "user-id")):
                if parent == "case":
                    conn.execute(sa.text('INSERT INTO "case" (id, site_id) VALUES (:id, :site)'),
                                 {"id": ids[alias], "site": ids["site-id"]})
                else:
                    conn.execute(sa.text(
                        'INSERT INTO "' + parent + '" (id) VALUES (:id)'
                    ), {"id": ids[alias]})
            revision = _revision()
            with Operations.context(MigrationContext.configure(conn)):
                revision.upgrade()
        yield scoped, schema, ids
    finally:
        if scoped is not None:
            scoped.dispose()
        with admin.connect() as conn:
            conn.exec_driver_sql('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        admin.dispose()


def _review(conn, ids, review_id, *, snapshot="a" * 64):
    conn.execute(sa.text("""
        INSERT INTO legacy_reconciliation_review
          (id,case_id,site_id,source_snapshot_sha256,evidence_route,opened_by_user_id)
        VALUES (:id,:case,:site,:sha,'EXACT_IDENTITY_FOLDER_METADATA_ONLY',:user)
    """), {"id": review_id, "case": ids["case-id"],
           "site": ids["site-id"], "sha": snapshot, "user": ids["user-id"]})


def _event(conn, ids, review_id, event_id, number=1, previous=None, kind="INTAKE_RECORDED"):
    conn.execute(sa.text("""
        INSERT INTO legacy_reconciliation_review_event
          (id,review_id,sequence_no,previous_event_id,event_type,actor_user_id,rationale)
        VALUES (:id,:review,:seq,:prev,:type,:user,'synthetic review')
    """), {"id": event_id, "review": review_id, "seq": number,
           "prev": previous, "type": kind, "user": ids["user-id"]})


def test_v112_postgres_constraints_triggers_concurrency_and_downgrade(pg):
    engine, schema, ids = pg
    revision = _revision()
    with engine.connect() as conn:
        assert conn.scalar(sa.text("SELECT current_schema()")) == schema
        assert set(revision.TABLES).issubset(set(sa.inspect(conn).get_table_names()))
        assert conn.scalar(sa.text("""
            SELECT count(*) FROM pg_trigger t
            JOIN pg_class c ON c.oid=t.tgrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND NOT t.tgisinternal
              AND t.tgname LIKE 'trg_legacy_reconciliation_%_append_only'
        """), {"schema": schema}) == 3
        assert conn.scalar(sa.text("""
            SELECT count(*) FROM pg_trigger t
            JOIN pg_class c ON c.oid=t.tgrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND NOT t.tgisinternal
              AND t.tgname LIKE 'trg_legacy_reconciliation_%_truncate_block'
        """), {"schema": schema}) == 3
        for table in revision.TABLES:
            assert conn.scalar(sa.text("SELECT count(*) FROM " + table)) == 0

    review1, review2, event1, event2, event3 = [str(uuid4()) for _ in range(5)]
    with engine.begin() as conn:
        _review(conn, ids, review1, snapshot="a" * 64)
        _review(conn, ids, review2, snapshot="b" * 64)
        _event(conn, ids, review1, event1)

    # V139: real PostgreSQL FK rejects a different existing Site and reparenting.
    other_site = str(uuid4())
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO site (id) VALUES (:id)"), {"id": other_site})
    for sql, params in (
        ("""INSERT INTO legacy_reconciliation_review
           (id,case_id,site_id,source_snapshot_sha256,evidence_route,opened_by_user_id)
           VALUES (:id,:case,:site,:sha,'EXACT_IDENTITY_FOLDER_METADATA_ONLY',:user)""",
         {"id": str(uuid4()), "case": ids["case-id"], "site": other_site,
          "sha": "c" * 64, "user": ids["user-id"]}),
        ('UPDATE "case" SET site_id=:site WHERE id=:case',
         {"site": other_site, "case": ids["case-id"]}),
    ):
        with pytest.raises(IntegrityError) as exc:
            with engine.begin() as conn:
                conn.execute(sa.text(sql), params)
        assert getattr(exc.value.orig, "sqlstate", None) == "23503"
        assert "fk_legacy_review_case_site" in str(exc.value)
    with engine.connect() as conn:
        assert str(conn.scalar(sa.text('SELECT site_id FROM "case" WHERE id=:id'),
                               {"id": ids["case-id"]})) == ids["site-id"]

    # Test invalid writes without changing real table state.
    checks = [
        ("UPDATE legacy_reconciliation_review SET intake_version=2", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("DELETE FROM legacy_reconciliation_review WHERE id=:review", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("UPDATE legacy_reconciliation_review_event SET event_type='REVIEW_NOTE'", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("DELETE FROM legacy_reconciliation_review_event WHERE id=:event", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("TRUNCATE TABLE legacy_reconciliation_review CASCADE", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("TRUNCATE TABLE legacy_reconciliation_evidence CASCADE", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("TRUNCATE TABLE legacy_reconciliation_review_event CASCADE", "LEGACY_RECONCILIATION_APPEND_ONLY"),
        ("""INSERT INTO legacy_reconciliation_review_event
          (id,review_id,sequence_no,previous_event_id,event_type,actor_user_id,rationale)
          VALUES (:newid,:review2,2,:event,'REVIEW_NOTE',:user,'cross review')""",
          "LEGACY_RECONCILIATION_EVENT_CHAIN_GAP"),
        ("""INSERT INTO legacy_reconciliation_review_event
          (id,review_id,sequence_no,event_type,actor_user_id,rationale)
          VALUES (:newid,:review,1,'INTAKE_RECORDED',:user,'duplicate')""",
          "uq_legacy_review_event_sequence"),
        ("""INSERT INTO legacy_reconciliation_review_event
          (id,review_id,sequence_no,previous_event_id,event_type,actor_user_id,rationale)
          VALUES (:newid,:review,9,:event,'REVIEW_NOTE',:user,'gap')""",
          "LEGACY_RECONCILIATION_EVENT_CHAIN_GAP"),
        ("""INSERT INTO legacy_reconciliation_review_event
          (id,review_id,sequence_no,event_type,actor_user_id,rationale)
          VALUES (:newid,:review,1,'REVIEW_NOTE',:user,'wrong first kind')""",
          "legacy_review_event_first_kind"),
        ("""INSERT INTO legacy_reconciliation_review_event
          (id,review_id,sequence_no,previous_event_id,event_type,actor_user_id,rationale)
          VALUES (:newid,:review,2,:event,'APPROVED',:user,'fake approval')""",
          "legacy_review_event_type_known"),
        ("""INSERT INTO legacy_reconciliation_evidence
          (id,review_id,evidence_kind,claimed_content_sha256,source_system,
           source_reference,verification_status,recorded_by_user_id)
          VALUES (:newid,:review,'ISSUED_DECISION',:sha,'synthetic','source',
                  'VERIFIED',:user)""", "legacy_evidence_unverified_only"),
    ]
    for sql, expected in checks:
        with engine.connect() as conn:
            trans = conn.begin()
            try:
                with pytest.raises(DBAPIError) as exc:
                    conn.execute(sa.text(sql), {
                        "review": review1, "review2": review2,
                        "event": event1, "newid": str(uuid4()),
                        "user": ids["user-id"], "sha": "a" * 64,
                    })
                assert expected in str(exc.value)
            finally:
                trans.rollback()

    # The draft downgrade must refuse a nonempty ledger before dropping data.
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            with Operations.context(MigrationContext.configure(conn)):
                with pytest.raises(RuntimeError, match="V111_LEDGER_DOWNGRADE_REQUIRES_EMPTY_TABLES"):
                    revision.downgrade()
        finally:
            trans.rollback()
    with engine.connect() as conn:
        assert set(revision.TABLES).issubset(sa.inspect(conn).get_table_names())

    # Two concurrent writers compete for the SAME (review_id, sequence_no).
    # First transaction is held until the second attempts the insert. PG must
    # block and eventually reject the duplicate, never append two successors.
    first_has_inserted = Event()
    second_has_started = Event()
    first_can_commit = Event()
    second_errors = []

    def first_writer():
        with engine.begin() as conn:
            _event(conn, ids, review1, event2, number=2, previous=event1,
                   kind="REVIEW_NOTE")
            first_has_inserted.set()
            assert first_can_commit.wait(timeout=12)

    def second_writer():
        assert first_has_inserted.wait(timeout=12)
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
                second_has_started.set()
                _event(conn, ids, review1, event3, number=2, previous=event1,
                       kind="REVIEW_NOTE")
                second_errors.append("UNEXPECTED_ACCEPT")
            except DBAPIError:
                second_errors.append("UNIQUE_CONFLICT_OR_LOCK_TIMEOUT")
            finally:
                tx.rollback()

    first = Thread(target=first_writer, daemon=True)
    second = Thread(target=second_writer, daemon=True)
    first.start()
    second.start()
    assert second_has_started.wait(timeout=12)
    first_can_commit.set()
    first.join(timeout=15)
    second.join(timeout=15)
    assert not first.is_alive() and not second.is_alive()
    assert second_errors == ["UNIQUE_CONFLICT_OR_LOCK_TIMEOUT"]
    with engine.connect() as conn:
        assert conn.scalar(sa.text(
            "SELECT count(*) FROM legacy_reconciliation_review_event "
            "WHERE review_id=:review AND sequence_no=2"
        ), {"review": review1}) == 1
        assert conn.scalar(sa.text(
            "SELECT count(*) FROM legacy_reconciliation_review_event "
            "WHERE review_id=:review"
        ), {"review": review2}) == 0

    # Empty-only downgrade: isolated new schema is used in a separate test,
    # since this schema contains meaningful synthetic rows by design.


def test_v112_empty_ledger_downgrade_reupgrade(pg):
    """Prove reversible schema on a DIFFERENT, always-empty isolated schema.

    TRUNCATE on a populated ledger is deliberately prohibited. Never disable
    triggers, bypass them, or destroy the populated concurrency-test schema.
    """
    _engine, _schema, _ids = pg
    url = _guard()
    schema = "v112_empty_" + uuid4().hex[:16]
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", future=True)
    empty = None
    created = False
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql('CREATE SCHEMA "' + schema + '"')
            created = True
        empty = sa.create_engine(
            url, future=True, connect_args={"options": "-csearch_path=" + schema},
        )
        with empty.begin() as conn:
            assert conn.scalar(sa.text("SELECT current_schema()")) == schema
            for parent in ("case", "site", "app_user"):
                columns = "id UUID PRIMARY KEY"
                if parent == "case":
                    columns += ", site_id UUID NOT NULL"
                conn.exec_driver_sql('CREATE TABLE "' + parent + '" (' + columns + ')')
            revision = _revision()
            with Operations.context(MigrationContext.configure(conn)):
                revision.upgrade()
                assert set(revision.TABLES).issubset(
                    sa.inspect(conn).get_table_names()
                )
                assert all(conn.scalar(sa.text(
                    "SELECT count(*) FROM " + table
                )) == 0 for table in revision.TABLES)
                revision.downgrade()
                assert not set(revision.TABLES).intersection(
                    sa.inspect(conn).get_table_names()
                )
                revision.upgrade()
                assert set(revision.TABLES).issubset(
                    sa.inspect(conn).get_table_names()
                )
    finally:
        if empty is not None:
            empty.dispose()
        if created:
            with admin.connect() as conn:
                conn.exec_driver_sql(
                    'DROP SCHEMA "' + schema + '" CASCADE'
                )
        admin.dispose()


def test_v114_readonly_operational_role_cannot_mutate_or_bypass_ledger(pg):
    """Least-privilege role with SELECT, but no table owner or DDL powers.

    This is a disposable CI role only: not a grant to live app users or VM.
    """
    engine, schema, _ids = pg
    url = _guard()
    role = "v114_reader_" + uuid4().hex[:16]
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", future=True)
    created = False
    try:
        with admin.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_database()")) == DATABASE_NAME
            conn.exec_driver_sql('CREATE ROLE "' + role + '" NOLOGIN NOSUPERUSER '
                                 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION')
            created = True
            assert conn.scalar(sa.text(
                "SELECT rolsuper FROM pg_roles WHERE rolname=:role"
            ), {"role": role}) is False
            assert conn.scalar(sa.text(
                "SELECT pg_has_role(:role, 'postgres', 'MEMBER')"
            ), {"role": role}) is False
            conn.exec_driver_sql('GRANT USAGE ON SCHEMA "' + schema +
                                 '" TO "' + role + '"')
            for table in _revision().TABLES:
                conn.exec_driver_sql(
                    'GRANT SELECT ON TABLE "' + schema + '"."' + table +
                    '" TO "' + role + '"'
                )

        # Exercise every ledger table, not only the intake anchor.
        denied_sql = [
            "CREATE TABLE v114_unauthorized (id int)",
            "ALTER TABLE legacy_reconciliation_review DISABLE TRIGGER ALL",
            "ALTER TABLE legacy_reconciliation_evidence DISABLE TRIGGER ALL",
            "ALTER TABLE legacy_reconciliation_review_event DISABLE TRIGGER ALL",
            "DROP TABLE legacy_reconciliation_review",
            "DROP TABLE legacy_reconciliation_evidence",
            "DROP TABLE legacy_reconciliation_review_event",
        ]
        for table in _revision().TABLES:
            denied_sql.extend([
                "INSERT INTO " + table + " (id) VALUES (:fake_id)",
                "UPDATE " + table + " SET id=:fake_id",
                "DELETE FROM " + table,
                "TRUNCATE TABLE " + table,
            ])
        for statement in denied_sql:
            with engine.connect() as conn:
                tx = conn.begin()
                try:
                    conn.exec_driver_sql('SET LOCAL ROLE "' + role + '"')
                    assert conn.scalar(sa.text("SELECT current_user")) == role
                    assert conn.scalar(sa.text(
                        "SELECT has_schema_privilege(current_user, :s, 'CREATE')"
                    ), {"s": schema}) is False
                    assert conn.scalar(sa.text(
                        "SELECT has_table_privilege(current_user, :t, 'SELECT')"
                    ), {"t": schema + ".legacy_reconciliation_review"}) is True
                    for table in _revision().TABLES:
                        qualified = schema + "." + table
                        assert conn.scalar(sa.text(
                            "SELECT has_table_privilege(current_user, :t, 'SELECT')"
                        ), {"t": qualified}) is True
                        for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE",
                                          "REFERENCES", "TRIGGER"):
                            assert conn.scalar(sa.text(
                                "SELECT has_table_privilege(current_user, :t, :p)"
                            ), {"t": qualified, "p": privilege}) is False
                    with pytest.raises(DBAPIError) as exc:
                        conn.execute(sa.text(statement), {"fake_id": str(uuid4())})
                    assert getattr(exc.value.orig, "sqlstate", None) == "42501", (
                        "Expected PostgreSQL insufficient_privilege, not a "
                        "different integrity or syntax failure"
                    )
                finally:
                    tx.rollback()

        with engine.connect() as conn:
            assert set(_revision().TABLES).issubset(
                sa.inspect(conn).get_table_names()
            )
    finally:
        if created:
            with admin.connect() as conn:
                for table in _revision().TABLES:
                    conn.exec_driver_sql(
                        'REVOKE SELECT ON TABLE "' + schema + '"."' + table +
                        '" FROM "' + role + '"'
                    )
                conn.exec_driver_sql(
                    'REVOKE USAGE ON SCHEMA "' + schema + '" FROM "' + role + '"'
                )
                conn.exec_driver_sql('DROP ROLE "' + role + '"')
        admin.dispose()


def test_v117_separate_no_login_owner_reader_writer_and_migrator(pg):
    """Schema test: separate NOLOGIN roles, no runtime DDL or direct DML grants.

    Uses isolated GitHub Actions service database. SET LOCAL ROLE checks
    effective PostgreSQL privileges but is NOT real password/login verification.
    """
    engine, schema, ids = pg
    url = _guard()
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", future=True)
    labels = ("owner", "reader", "writer", "migrator")
    roles = {
        kind: "v117_" + kind + "_" + uuid4().hex[:12]
        for kind in labels
    }
    created = []
    tables = _revision().TABLES
    functions = (
        "legacy_reconciliation_reject_mutation",
        "legacy_reconciliation_check_chain",
    )
    try:
        with admin.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_database()")) == DATABASE_NAME
            for kind in labels:
                role = roles[kind]
                conn.exec_driver_sql(
                    'CREATE ROLE "' + role + '" NOLOGIN NOSUPERUSER '
                    'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION'
                )
                created.append(role)
                flags = conn.execute(sa.text("""
                    SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
                           rolreplication, rolbypassrls
                    FROM pg_roles WHERE rolname = :name
                """), {"name": role}).one()
                assert all(value is False for value in flags)
                assert conn.scalar(sa.text(
                    "SELECT pg_has_role(:name,'postgres','MEMBER')"
                ), {"name": role}) is False
            # All objects created by the migration actor must be *transferred*
            # to a separate NOLOGIN owner before runtime use.
            for table in tables:
                conn.exec_driver_sql(
                    'ALTER TABLE "' + schema + '"."' + table +
                    '" OWNER TO "' + roles["owner"] + '"'
                )
            for function in functions:
                conn.exec_driver_sql(
                    'ALTER FUNCTION "' + schema + '"."' + function +
                    '"() OWNER TO "' + roles["owner"] + '"'
                )
            for kind in ("reader", "writer", "migrator"):
                conn.exec_driver_sql(
                    'GRANT USAGE ON SCHEMA "' + schema +
                    '" TO "' + roles[kind] + '"'
                )
            for table in tables:
                conn.exec_driver_sql(
                    'GRANT SELECT ON TABLE "' + schema + '"."' + table +
                    '" TO "' + roles["reader"] + '"'
                )
        with engine.connect() as conn:
            owned = conn.execute(sa.text("""
                SELECT c.relname, pg_get_userbyid(c.relowner)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname=:schema AND c.relname=ANY(:tables)
            """), {"schema": schema, "tables": list(tables)}).all()
            assert len(owned) == 3
            assert all(role == roles["owner"] for _, role in owned)
            function_owners = conn.execute(sa.text("""
                SELECT p.proname, pg_get_userbyid(p.proowner)
                FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                WHERE n.nspname=:schema AND p.proname=ANY(:names)
            """), {"schema": schema, "names": list(functions)}).all()
            assert len(function_owners) == 2
            assert all(role == roles["owner"] for _, role in function_owners)

        for kind in ("reader", "writer", "migrator"):
            role = roles[kind]
            with engine.connect() as conn:
                tx = conn.begin()
                try:
                    conn.exec_driver_sql('SET LOCAL ROLE "' + role + '"')
                    assert conn.scalar(sa.text("SELECT current_user")) == role
                    assert conn.scalar(sa.text(
                        "SELECT has_schema_privilege(current_user,:name,'CREATE')"
                    ), {"name": schema}) is False
                    for table in tables:
                        qualified = schema + "." + table
                        assert conn.scalar(sa.text(
                            "SELECT has_table_privilege(current_user,:name,'SELECT')"
                        ), {"name": qualified}) is (kind == "reader")
                        for privilege in ("INSERT","UPDATE","DELETE",
                                          "TRUNCATE","TRIGGER","REFERENCES"):
                            assert conn.scalar(sa.text(
                                "SELECT has_table_privilege(current_user,:name,:priv)"
                            ), {"name": qualified,"priv": privilege}) is False
                    with pytest.raises(DBAPIError) as exc:
                        conn.execute(sa.text(
                            "ALTER TABLE legacy_reconciliation_review DISABLE TRIGGER ALL"
                        ))
                    assert getattr(exc.value.orig, "sqlstate", None) == "42501"
                finally:
                    tx.rollback()
    finally:
        with admin.connect() as conn:
            # Reverse only changes to this disposable CI schema/roles.
            # The owner role must not hold objects when DROP ROLE is attempted.
            if roles["owner"] in created:
                for table in tables:
                    conn.exec_driver_sql(
                        'ALTER TABLE "' + schema + '"."' + table +
                        '" OWNER TO postgres'
                    )
                for function in functions:
                    conn.exec_driver_sql(
                        'ALTER FUNCTION "' + schema + '"."' + function +
                        '"() OWNER TO postgres'
                    )
            for kind in ("reader", "writer", "migrator"):
                if roles[kind] in created:
                    for table in tables:
                        conn.exec_driver_sql(
                            'REVOKE ALL PRIVILEGES ON TABLE "' + schema +
                            '"."' + table + '" FROM "' + roles[kind] + '"'
                        )
                    conn.exec_driver_sql(
                        'REVOKE ALL PRIVILEGES ON SCHEMA "' + schema +
                        '" FROM "' + roles[kind] + '"'
                    )
            for role in reversed(created):
                conn.exec_driver_sql('DROP ROLE "' + role + '"')
        admin.dispose()


def test_v117_migration_rejects_runtime_application_actor(pg):
    """Reject gxp_app before any DDL, independently of app table grants."""
    engine, schema, _ids = pg
    url = _guard()
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", future=True)
    role_created = False
    try:
        with admin.connect() as conn:
            exists = conn.scalar(sa.text(
                "SELECT 1 FROM pg_roles WHERE rolname='gxp_app'"
            ))
            if not exists:
                conn.exec_driver_sql(
                    'CREATE ROLE "gxp_app" NOLOGIN NOSUPERUSER '
                    'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION'
                )
                role_created = True
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                conn.exec_driver_sql('SET LOCAL ROLE "gxp_app"')
                assert conn.scalar(sa.text("SELECT current_user")) == "gxp_app"
                with pytest.raises(
                    RuntimeError, match="V117_RUNTIME_ROLE_CANNOT_OWN_LEDGER"
                ):
                    _revision().require_separate_migration_actor(conn)
            finally:
                tx.rollback()
        with engine.connect() as conn:
            assert set(_revision().TABLES).issubset(sa.inspect(conn).get_table_names())
    finally:
        if role_created:
            with admin.connect() as conn:
                conn.exec_driver_sql('DROP ROLE "gxp_app"')
        admin.dispose()
