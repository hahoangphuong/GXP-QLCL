"""V122 isolated PostgreSQL lock/DB grant assessment (CI-service-only).

All writes are synthetic setup/revocation in an isolated random schema of the
disposable Actions service DB. The assessment service itself executes SELECT
only. No real ledger / StorageBinding tables, OIDC or VM database.
"""
from __future__ import annotations

import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app.auth import AuthenticatedUser
from backend.app.db.base import Base
from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRole, RbacRolePermission,
)
from backend.app.services.legacy_reconciliation_review_lock_v122_offline import (
    SCHEMA, REVIEW_PERMISSION, SUPERVISOR_PERMISSION,
    inspect_locked_review_candidate,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, SNAPSHOT_SHA, REVIEW_ROUTE_CODES,
)

DB_NAME="gxp_qlcl_test"
SUBJECT="google-verified-claim-synthetic-v122"
EMAIL="readonly-actor@example.invalid"


def _url():
    if os.environ.get("GXP_V122_DISPOSABLE_POSTGRES") != "1":
        pytest.skip("V122 requires exact disposable GitHub Actions PostgreSQL")
    assert os.environ.get("GITHUB_ACTIONS") == "true"
    url=make_url(os.environ["DATABASE_URL"])
    assert url.get_backend_name() == "postgresql"
    assert (url.host,url.port,url.database,url.username,url.password)==(
        "127.0.0.1",5432,DB_NAME,"postgres","postgres")
    return url


def _command():
    return DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim="33333333-3333-4333-8333-333333333333",
        idempotency_key="v122-synthetic-intake",
    )


def _identity(*, mode="google_oidc",subject=SUBJECT,email=EMAIL):
    return AuthenticatedUser(
        username="caller-claim-not-verification",
        auth_mode=mode,subject=subject,email=email,
        role_codes=("admin",),permissions=frozenset((
            REVIEW_PERMISSION,SUPERVISOR_PERMISSION)),
    )


@pytest.fixture(scope="module")
def pg():
    url=_url()
    schema="v122_"+uuid4().hex[:16]
    admin=sa.create_engine(url,isolation_level="AUTOCOMMIT",future=True)
    scoped=None
    created=False
    ids={name:str(uuid4()) for name in (
        "user","role","grant","permission","other_permission"
    )}
    try:
        with admin.connect() as conn:
            assert conn.scalar(sa.text("SELECT current_database()"))==DB_NAME
            conn.exec_driver_sql('CREATE SCHEMA "'+schema+'"')
            created=True
        scoped=sa.create_engine(url,future=True,connect_args={
            "options":"-csearch_path="+schema},pool_size=3,max_overflow=1)
        tables=[
            AppUser.__table__,RbacRole.__table__,AppUserRole.__table__,
            RbacPermission.__table__,RbacRolePermission.__table__,
        ]
        with scoped.begin() as conn:
            assert conn.scalar(sa.text("SELECT current_schema()"))==schema
            Base.metadata.create_all(bind=conn,tables=tables)
            conn.execute(sa.text("""
                INSERT INTO app_user (id,username,external_subject,external_email,is_active)
                VALUES (:id,'v122-demo-user',:subject,:email,true)
            """),{"id":ids["user"],"subject":SUBJECT,"email":EMAIL})
            conn.execute(sa.text(
                "INSERT INTO rbac_role (id,role_code) VALUES (:id,'v122-demo-role')"
            ),{"id":ids["role"]})
            conn.execute(sa.text("""
                INSERT INTO app_user_role (id,app_user_id,rbac_role_id)
                VALUES (:id,:user,:role)
            """),{"id":str(uuid4()),"user":ids["user"],"role":ids["role"]})
            for key,name in (("permission",REVIEW_PERMISSION),
                             ("other_permission","v122.unrelated")):
                conn.execute(sa.text("""
                    INSERT INTO rbac_permission (id,permission_code)
                    VALUES (:id,:name)
                """),{"id":ids[key],"name":name})
            conn.execute(sa.text("""
                INSERT INTO rbac_role_permission (id,rbac_role_id,rbac_permission_id)
                VALUES (:id,:role,:permission)
            """),{"id":ids["grant"],"role":ids["role"],
                   "permission":ids["permission"]})
        yield scoped,ids,schema
    finally:
        if scoped is not None:
            scoped.dispose()
        if created:
            with admin.connect() as conn:
                conn.exec_driver_sql('DROP SCHEMA "'+schema+'" CASCADE')
        admin.dispose()


def test_v122_pg_grant_lock_blocks_concurrent_revocation_and_refreshes(pg):
    engine,ids,schema=pg
    # Keep the assessment's caller-owned transaction open: a concurrent
    # role-permission update must not cross it.
    with Session(engine) as inspector:
        with inspector.begin():
            output=inspect_locked_review_candidate(
                inspector,candidate=_identity(),command=_command()
            )
            assert output["schema"]==SCHEMA
            assert output["explicit_review_grant_observed"] is True
            assert output["permission_rows_locked_in_caller_transaction"] is True
            assert output["explicit_grant_rows_observed"] == 1
            assert output["explicit_supervisor_grant_observed"] is False
            assert output["allow_write"] is False
            assert output["trusted_request_dependency_verified"] is False
            assert output["authorized_ledger_writes"]==0
            assert output["authorized_storage_binding_writes"]==0
            assert SUBJECT not in str(output) and EMAIL not in str(output)
            with engine.connect() as competitor:
                tx=competitor.begin()
                try:
                    competitor.exec_driver_sql("SET LOCAL lock_timeout = '200ms'")
                    with pytest.raises(sa.exc.DBAPIError) as exc:
                        competitor.execute(sa.text("""
                            UPDATE rbac_role_permission SET rbac_permission_id=:other
                            WHERE id=:grant
                        """),{"other":ids["other_permission"],"grant":ids["grant"]})
                    assert getattr(exc.value.orig,"sqlstate",None)=="55P03"
                finally:
                    tx.rollback()
            assert inspector.execute(sa.text(
                "SELECT count(*) FROM rbac_role_permission WHERE id=:id"
            ),{"id":ids["grant"]}).scalar_one()==1
    # After first transaction closes, revocation succeeds, and new assessment
    # must observe the freshly committed denial rather than cached authority.
    with engine.begin() as conn:
        result=conn.execute(sa.text("""
            UPDATE rbac_role_permission SET rbac_permission_id=:other
            WHERE id=:grant
        """),{"other":ids["other_permission"],"grant":ids["grant"]})
        assert result.rowcount==1
    with Session(engine) as reader:
        with reader.begin():
            again=inspect_locked_review_candidate(
                reader,candidate=_identity(),command=_command()
            )
            assert again["explicit_review_grant_observed"] is False
            assert again["permission_rows_locked_in_caller_transaction"] is False
            assert again["explicit_grant_rows_observed"] == 0
            assert again["allow_write"] is False


def test_v122_pg_stale_or_spoofed_identity_cannot_produce_write(pg):
    engine,ids,_schema=pg
    for actor in (
        _identity(mode="header_stub"),
        _identity(mode="google_iap_jwt"),
        _identity(subject="attacker-subject"),
        _identity(email="mismatched@example.invalid"),
    ):
        with Session(engine) as session:
            with session.begin():
                with pytest.raises(PermissionError,match="BLOCKED=V122_"):
                    inspect_locked_review_candidate(
                        session,candidate=actor,command=_command()
                    )


def test_v122_pg_requires_existing_clean_caller_transaction(pg):
    engine,ids,_schema=pg
    with Session(engine) as session:
        with pytest.raises(ValueError,match="BLOCKED=V122_CALLER_TRANSACTION_REQUIRED"):
            inspect_locked_review_candidate(
                session,candidate=_identity(),command=_command()
            )
    with Session(engine) as session:
        with session.begin():
            session.add(AppUser(
                username="pending-no-flush",external_subject="pending",
                external_email="pending@example.invalid",is_active=True,
            ))
            with pytest.raises(ValueError,match="BLOCKED=V122_SESSION_HAS_PENDING_MUTATIONS"):
                inspect_locked_review_candidate(
                    session,candidate=_identity(),command=_command()
                )
            assert session.new
            session.rollback()



def test_v123_actor_deactivation_waits_for_locked_read_then_is_observed(pg):
    """A stale OIDC-like context cannot outlive committed account deactivation."""
    engine, ids, _schema = pg
    with Session(engine) as assessing:
        with assessing.begin():
            assessment = inspect_locked_review_candidate(
                assessing, candidate=_identity(), command=_command()
            )
            assert assessment["candidate_active_subject_matched"] is True
            assert assessment["allow_write"] is False
            with engine.connect() as competitor:
                tx = competitor.begin()
                try:
                    competitor.exec_driver_sql("SET LOCAL lock_timeout = '250ms'")
                    with pytest.raises(sa.exc.DBAPIError) as exc:
                        competitor.execute(sa.text(
                            "UPDATE app_user SET is_active=false WHERE id=:id"
                        ), {"id": ids["user"]})
                    assert getattr(exc.value.orig, "sqlstate", None) == "55P03"
                finally:
                    tx.rollback()
    try:
        with engine.begin() as conn:
            result = conn.execute(sa.text(
                "UPDATE app_user SET is_active=false WHERE id=:id"
            ), {"id": ids["user"]})
            assert result.rowcount == 1
        with Session(engine) as assessing:
            with assessing.begin():
                with pytest.raises(
                    PermissionError, match="BLOCKED=V122_SUBJECT_NOT_UNIQUE_ACTIVE"
                ):
                    inspect_locked_review_candidate(
                        assessing, candidate=_identity(), command=_command()
                    )
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text(
                "UPDATE app_user SET is_active=true WHERE id=:id"
            ), {"id": ids["user"]})


def test_v123_membership_revocation_waits_for_locked_read_then_denies_grant(pg):
    """Role membership delete serializes with the assessment's shared owner."""
    engine, ids, _schema = pg
    with engine.connect() as conn:
        membership = conn.execute(sa.text(
            "SELECT id FROM app_user_role WHERE app_user_id=:id"
        ), {"id": ids["user"]}).scalar_one()
    with Session(engine) as assessing:
        with assessing.begin():
            assessment = inspect_locked_review_candidate(
                assessing, candidate=_identity(), command=_command()
            )
            assert assessment["current_rbac_membership_present"] is True
            assert assessment["allow_write"] is False
            with engine.connect() as competitor:
                tx = competitor.begin()
                try:
                    competitor.exec_driver_sql("SET LOCAL lock_timeout = '250ms'")
                    with pytest.raises(sa.exc.DBAPIError) as exc:
                        competitor.execute(sa.text(
                            "DELETE FROM app_user_role WHERE id=:id"
                        ), {"id": membership})
                    assert getattr(exc.value.orig, "sqlstate", None) == "55P03"
                finally:
                    tx.rollback()
    try:
        with engine.begin() as conn:
            result = conn.execute(sa.text(
                "DELETE FROM app_user_role WHERE id=:id"
            ), {"id": membership})
            assert result.rowcount == 1
        with Session(engine) as assessing:
            with assessing.begin():
                output = inspect_locked_review_candidate(
                    assessing, candidate=_identity(), command=_command()
                )
                assert output["current_rbac_membership_present"] is False
                assert output["role_membership_rows_locked_in_caller_transaction"] is False
                assert output["permission_rows_locked_in_caller_transaction"] is False
                assert output["explicit_review_grant_observed"] is False
                assert output["allow_write"] is False
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO app_user_role (id,app_user_id,rbac_role_id)
                VALUES (:id,:user,:role)
                ON CONFLICT (id) DO NOTHING
            """), {"id": membership, "user": ids["user"], "role": ids["role"]})



def test_v123_permission_code_rebinding_cannot_cross_locked_grant(pg):
    """A permission-name edit is serialized and fresh assessment sees denial."""
    engine, ids, _schema = pg
    from backend.app.services.legacy_reconciliation_review_lock_v122_offline import (
        REVIEW_PERMISSION,
    )
    altered = "legacy_reconciliation.evidence_review_v123_revoked"
    with engine.begin() as conn:
        conn.execute(sa.text("""
            UPDATE rbac_role_permission SET rbac_permission_id=:permission
            WHERE id=:grant
        """), {"permission": ids["permission"], "grant": ids["grant"]})
    try:
        with Session(engine) as assessing:
            with assessing.begin():
                assessment = inspect_locked_review_candidate(
                    assessing, candidate=_identity(), command=_command()
                )
                assert assessment["explicit_review_grant_observed"] is True
                assert assessment["explicit_grant_rows_observed"] == 1
                assert assessment["allow_write"] is False
                with engine.connect() as competitor:
                    tx = competitor.begin()
                    try:
                        competitor.exec_driver_sql("SET LOCAL lock_timeout = '250ms'")
                        with pytest.raises(sa.exc.DBAPIError) as exc:
                            competitor.execute(sa.text("""
                                UPDATE rbac_permission SET permission_code=:new_code
                                WHERE id=:id
                            """), {"new_code": altered, "id": ids["permission"]})
                        assert getattr(exc.value.orig, "sqlstate", None) == "55P03"
                    finally:
                        tx.rollback()
        with engine.begin() as conn:
            affected = conn.execute(sa.text("""
                UPDATE rbac_permission SET permission_code=:new_code
                WHERE id=:id
            """), {"new_code": altered, "id": ids["permission"]})
            assert affected.rowcount == 1
        with Session(engine) as reader:
            with reader.begin():
                assessment = inspect_locked_review_candidate(
                    reader, candidate=_identity(), command=_command()
                )
                assert assessment["explicit_review_grant_observed"] is False
                assert assessment["permission_rows_locked_in_caller_transaction"] is False
                assert assessment["allow_write"] is False
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text("""
                UPDATE rbac_permission SET permission_code=:original
                WHERE id=:id
            """), {"original": REVIEW_PERMISSION, "id": ids["permission"]})
            conn.execute(sa.text("""
                UPDATE rbac_role_permission SET rbac_permission_id=:unrelated
                WHERE id=:grant
            """), {"unrelated": ids["other_permission"], "grant": ids["grant"]})



def test_v124_new_grant_insert_waits_for_locked_permission_catalog(pg):
    """A missing grant is not a locked row, but its existing FK target is."""
    engine, ids, _schema = pg
    from backend.app.services.legacy_reconciliation_review_lock_v122_offline import (
        REVIEW_PERMISSION,
    )
    new_grant = str(uuid4())
    # Establish the missing-grant precondition locally; do not depend on
    # prior tests having mutated the module-scoped disposable fixture.
    with engine.begin() as conn:
        original_permission = conn.execute(sa.text("""
            SELECT rbac_permission_id FROM rbac_role_permission
            WHERE id=:id
        """), {"id": ids["grant"]}).scalar_one()
        conn.execute(sa.text("""
            UPDATE rbac_role_permission SET rbac_permission_id=:unrelated
            WHERE id=:id
        """), {"unrelated": ids["other_permission"], "id": ids["grant"]})
        assert conn.scalar(sa.text("""
            SELECT count(*) FROM rbac_role_permission rp
            JOIN rbac_permission p ON p.id=rp.rbac_permission_id
            WHERE rp.rbac_role_id=:role AND p.permission_code=:code
        """), {"role": ids["role"], "code": REVIEW_PERMISSION}) == 0

    with Session(engine) as assessing:
        with assessing.begin():
            result = inspect_locked_review_candidate(
                assessing, candidate=_identity(), command=_command()
            )
            assert result["explicit_review_grant_observed"] is False
            assert result["permission_rows_locked_in_caller_transaction"] is False
            assert result["known_permission_catalog_rows_locked"] == 1
            assert result["catalog_insertion_gap_still_possible"] is True
            assert result["allow_write"] is False
            with engine.connect() as competitor:
                tx = competitor.begin()
                try:
                    competitor.exec_driver_sql("SET LOCAL lock_timeout = '250ms'")
                    with pytest.raises(sa.exc.DBAPIError) as exc:
                        competitor.execute(sa.text("""
                            INSERT INTO rbac_role_permission
                                (id,rbac_role_id,rbac_permission_id)
                            VALUES (:id,:role,:permission)
                        """), {
                            "id": new_grant, "role": ids["role"],
                            "permission": ids["permission"],
                        })
                    assert getattr(exc.value.orig, "sqlstate", None) == "55P03"
                finally:
                    tx.rollback()

    try:
        with engine.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO rbac_role_permission
                    (id,rbac_role_id,rbac_permission_id)
                VALUES (:id,:role,:permission)
            """), {
                "id": new_grant, "role": ids["role"],
                "permission": ids["permission"],
            })
        with Session(engine) as assessing:
            with assessing.begin():
                result = inspect_locked_review_candidate(
                    assessing, candidate=_identity(), command=_command()
                )
                assert result["explicit_review_grant_observed"] is True
                assert result["permission_rows_locked_in_caller_transaction"] is True
                assert result["allow_write"] is False
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text(
                "DELETE FROM rbac_role_permission WHERE id=:id"
            ), {"id": new_grant})
            conn.execute(sa.text("""
                UPDATE rbac_role_permission SET rbac_permission_id=:original
                WHERE id=:id
            """), {"original": original_permission, "id": ids["grant"]})



def test_v125_role_membership_insert_blocked_by_actor_fk_lock(pg):
    """Existing subject FOR UPDATE protects FK reference for a new role link."""
    engine, ids, _schema = pg
    new_membership = str(uuid4())
    # Save the original row identity so this test is fully reversible and
    # does not modify the identity of a shared module-scoped fixture.
    with engine.begin() as conn:
        original_memberships = conn.execute(sa.text("""
            DELETE FROM app_user_role WHERE app_user_id=:user
            RETURNING id,app_user_id,rbac_role_id
        """), {"user": ids["user"]}).all()
        assert len(original_memberships) == 1
    try:
        with Session(engine) as assessing:
            with assessing.begin():
                report = inspect_locked_review_candidate(
                    assessing, candidate=_identity(), command=_command()
                )
                assert report["current_rbac_membership_present"] is False
                assert report["permission_rows_locked_in_caller_transaction"] is False
                assert report["allow_write"] is False
                with engine.connect() as competitor:
                    tx = competitor.begin()
                    try:
                        competitor.exec_driver_sql("SET LOCAL lock_timeout='250ms'")
                        with pytest.raises(sa.exc.DBAPIError) as exc:
                            competitor.execute(sa.text("""
                                INSERT INTO app_user_role
                                    (id,app_user_id,rbac_role_id)
                                VALUES (:id,:user,:role)
                            """), {
                                "id": new_membership, "user": ids["user"],
                                "role": ids["role"],
                            })
                        assert getattr(exc.value.orig,"sqlstate",None) == "55P03"
                    finally:
                        tx.rollback()
        with engine.begin() as conn:
            conn.execute(sa.text("""
                INSERT INTO app_user_role (id,app_user_id,rbac_role_id)
                VALUES (:id,:user,:role)
            """), {
                "id": new_membership, "user": ids["user"],
                "role": ids["role"],
            })
        with Session(engine) as assessing:
            with assessing.begin():
                report = inspect_locked_review_candidate(
                    assessing, candidate=_identity(), command=_command()
                )
                assert report["current_rbac_membership_present"] is True
                assert report["allow_write"] is False
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text(
                "DELETE FROM app_user_role WHERE id=:id"
            ), {"id": new_membership})
            for original in original_memberships:
                conn.execute(sa.text("""
                    INSERT INTO app_user_role (id,app_user_id,rbac_role_id)
                    VALUES (:id,:user,:role)
                    ON CONFLICT(id) DO NOTHING
                """), {
                    "id": original.id, "user": original.app_user_id,
                    "role": original.rbac_role_id,
                })


def test_v125_missing_permission_catalog_remains_explicit_gap(pg):
    """Do not claim a lock on catalogue rows which never existed."""
    engine, ids, _schema = pg
    from backend.app.services.legacy_reconciliation_review_lock_v122_offline import (
        SUPERVISOR_PERMISSION,
    )
    new_permission = str(uuid4())
    with Session(engine) as assessing:
        with assessing.begin():
            report = inspect_locked_review_candidate(
                assessing, candidate=_identity(), command=_command()
            )
            assert report["explicit_supervisor_grant_observed"] is False
            assert report["known_permission_catalog_rows_locked"] == 1
            assert report["catalog_insertion_gap_still_possible"] is True
            assert report["allow_write"] is False
            # An ABSENT permission code is not locked by a row lock on some
            # other permission. This succeeds during the assessing TX.
            with engine.begin() as concurrent:
                concurrent.execute(sa.text("""
                    INSERT INTO rbac_permission (id,permission_code)
                    VALUES (:id,:permission)
                """), {"id": new_permission,
                       "permission": SUPERVISOR_PERMISSION})
    try:
        with Session(engine) as assessing:
            with assessing.begin():
                report = inspect_locked_review_candidate(
                    assessing, candidate=_identity(), command=_command()
                )
                assert report["known_permission_catalog_rows_locked"] == 2
                assert report["explicit_supervisor_grant_observed"] is False
                assert report["allow_write"] is False
    finally:
        with engine.begin() as conn:
            conn.execute(sa.text(
                "DELETE FROM rbac_permission WHERE id=:id"
            ), {"id": new_permission})



@pytest.mark.parametrize("disabled_environment", [
    "GITHUB_ACTIONS", "GXP_V122_DISPOSABLE_POSTGRES",
])
def test_v126_locking_service_refuses_non_ci_or_no_optin(
    pg, monkeypatch, disabled_environment,
):
    """Fail closed before querying actor/grant rows in unsupported runtime."""
    engine, _ids, _schema = pg
    monkeypatch.setenv(disabled_environment, "false")
    with Session(engine) as session:
        with session.begin():
            with pytest.raises(
                PermissionError, match="BLOCKED=V126_DISPOSABLE_CI_ONLY"
            ):
                inspect_locked_review_candidate(
                    session, candidate=_identity(), command=_command()
                )
    # The environment change is scoped to the pytest monkeypatch fixture.



def test_v127_wrong_database_identity_is_rejected_before_locking(
    pg, monkeypatch,
):
    """A forged configured URL cannot replace checking current_database()."""
    engine, _ids, _schema = pg
    with Session(engine) as session:
        with session.begin():
            real_execute = session.execute

            class FakeScalarResult:
                def scalar_one(self):
                    return "gxp_legacy_rehearsal"

            def diverted_execute(statement, *args, **kwargs):
                if str(statement).strip() == "SELECT current_database()":
                    return FakeScalarResult()
                raise AssertionError(
                    "V127: actor or grant SQL must not run on blocked database"
                )

            monkeypatch.setattr(session, "execute", diverted_execute)
            with pytest.raises(
                PermissionError, match="BLOCKED=V126_NOT_DISPOSABLE_DATABASE"
            ):
                inspect_locked_review_candidate(
                    session, candidate=_identity(), command=_command()
                )
            monkeypatch.setattr(session, "execute", real_execute)
