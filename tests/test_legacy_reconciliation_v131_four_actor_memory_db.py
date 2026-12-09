"""V131 disposable-memory canonical RBAC and four-actor denial regression."""
from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRole, RbacRolePermission,
)
from backend.app.services.legacy_reconciliation_v131_four_actor_db_probe import (
    REQUIRED_PERMISSIONS, SCHEMA, inspect_untrusted_four_actor_db,
)
from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties,
)


@pytest.fixture
def fixture_db():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[
            AppUser.__table__, RbacRole.__table__, AppUserRole.__table__,
            RbacPermission.__table__, RbacRolePermission.__table__,
        ],
    )
    actors, rows = [], []
    with engine.begin() as conn:
        for index, permission in enumerate(REQUIRED_PERMISSIONS):
            user_id, role_id, perm_id, membership_id, grant_id = (
                str(uuid4()) for _ in range(5)
            )
            subject = f"synthetic-v131-subject-{index}"
            email = f"synthetic-v131-{index}@example.invalid"
            conn.execute(text("""
                INSERT INTO app_user
                    (id,username,external_subject,external_email,is_active)
                VALUES (:id,:username,:subject,:email,1)
            """), dict(id=user_id, username=f"v131-test-{index}",
                       subject=subject, email=email))
            conn.execute(text("""
                INSERT INTO rbac_role(id,role_code)
                VALUES (:id,:code)
            """),dict(id=role_id,code=f"v131-role-{index}"))
            conn.execute(text("""
                INSERT INTO rbac_permission(id,permission_code)
                VALUES (:id,:code)
            """),dict(id=perm_id,code=permission))
            conn.execute(text("""
                INSERT INTO app_user_role(id,app_user_id,rbac_role_id)
                VALUES (:id,:user,:role)
            """),dict(id=membership_id,user=user_id,role=role_id))
            conn.execute(text("""
                INSERT INTO rbac_role_permission(id,rbac_role_id,rbac_permission_id)
                VALUES (:id,:role,:permission)
            """),dict(id=grant_id,role=role_id,permission=perm_id))
            actors.append(ClaimedActor(
                actor_user_id=user_id,
                external_subject=subject,
                email=email,
                verified_claim=True,
            ))
            rows.append(dict(user=user_id,role=role_id,permission=perm_id,
                             membership=membership_id,grant=grant_id))
    with Session(engine,autoflush=False,expire_on_commit=False) as session:
        yield session,actors,rows
    engine.dispose()


def _duties(actors):
    return UntrustedDuties(*actors,
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


def _assert_denied(report):
    assert report["schema"] == SCHEMA
    assert report["trusted_oidc_request_verified"] is False
    assert report["actual_human_independence_verified"] is False
    assert report["independent_supervisory_approval_verified"] is False
    assert report["allow_write"] is False
    assert report["authorized_ledger_writes"] == 0
    assert report["authorized_storage_binding_writes"] == 0
    assert "example.invalid" not in str(report)
    assert "synthetic-v131-subject" not in str(report)


def test_v131_four_exact_canonical_users_with_all_grants_still_denied(fixture_db):
    session, actors, _rows=fixture_db
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==4
    assert report["observed_exact_role_grants"]==4
    assert report["syntactically_distinct_claimed_actors"] is True
    assert report["all_four_actor_rows_match"] is True
    assert report["all_four_requested_grants_exist"] is True
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_wrong_subject_denied(fixture_db,index):
    session,actors,_rows=fixture_db
    actors[index]=replace(actors[index],external_subject="unknown-subject")
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==3
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_email_claim_mismatch_denied(fixture_db,index):
    session,actors,_rows=fixture_db
    actors[index]=replace(actors[index],email="unrelated@example.invalid")
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==3
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_claimed_user_id_mismatch_denied(fixture_db,index):
    session,actors,_rows=fixture_db
    actors[index]=replace(actors[index],actor_user_id=str(uuid4()))
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==3
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_inactive_canonical_user_denied(fixture_db,index):
    session,actors,rows=fixture_db
    session.execute(text(
        "UPDATE app_user SET is_active=0 WHERE id=:id"
    ),{"id":rows[index]["user"]})
    session.commit()
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==3
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_membership_revocation_denied(fixture_db,index):
    session,actors,rows=fixture_db
    session.execute(text(
        "DELETE FROM app_user_role WHERE id=:id"
    ),{"id":rows[index]["membership"]})
    session.commit()
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==4
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_explicit_grant_revocation_denied(fixture_db,index):
    session,actors,rows=fixture_db
    session.execute(text(
        "DELETE FROM rbac_role_permission WHERE id=:id"
    ),{"id":rows[index]["grant"]})
    session.commit()
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==4
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("index",range(4))
def test_v131_permission_code_rebinding_denied(fixture_db,index):
    session,actors,rows=fixture_db
    session.execute(text(
        "UPDATE rbac_permission SET permission_code=:code WHERE id=:id"
    ),{"code":f"revoked-v131-{index}","id":rows[index]["permission"]})
    session.commit()
    report=inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    assert report["matched_canonical_actor_rows"]==4
    assert report["observed_exact_role_grants"]==3
    _assert_denied(report)


@pytest.mark.parametrize("pending",["new","dirty","deleted"])
def test_v131_pending_session_changes_fail_before_queries(fixture_db,pending):
    session,actors,rows=fixture_db
    actor=session.get(AppUser,rows[0]["user"])
    if pending=="new":
        session.add(AppUser(username="pending-v131",is_active=True))
    elif pending=="dirty":
        actor.display_name="uncommitted-v131"
    else:
        session.delete(actor)
    with pytest.raises(ValueError,match="BLOCKED=V131_PENDING_SESSION_CHANGES"):
        inspect_untrusted_four_actor_db(session,duties=_duties(actors))
    session.rollback()
