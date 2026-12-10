"""V121 canonical subject + DB RBAC *assessment*, never event authorization.

All SQL uses disposable in-memory SQLite; no runtime DB/HTTP/OIDC/network.
"""
from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.app.auth import AuthenticatedUser
from backend.app.db.base import Base
from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRole, RbacRolePermission,
)
from backend.app.services.legacy_reconciliation_review_auth_v121_readonly import (
    SCHEMA, REVIEW_PERMISSION, SUPERVISOR_PERMISSION,
    assess_candidate_review_identity,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, REVIEW_ROUTE_CODES, SNAPSHOT_SHA,
)

SUBJECT = "google-subject-v121"
EMAIL = "reviewer@example.invalid"


def _command():
    return DraftIntakeCommand(
        case_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim="33333333-3333-4333-8333-333333333333",
        idempotency_key="synthetic-v121",
    )


def _auth(mode="google_oidc", subject=SUBJECT, email=EMAIL,
          roles=("admin",), permissions=(REVIEW_PERMISSION,SUPERVISOR_PERMISSION)):
    return AuthenticatedUser(
        username="forged-looking-user",
        auth_mode=mode,
        email=email, subject=subject,
        role_codes=roles, permissions=frozenset(permissions),
    )


@pytest.fixture
def db():
    engine=create_engine("sqlite+pysqlite:///:memory:",future=True)
    tables=[
        AppUser.__table__, RbacRole.__table__, AppUserRole.__table__,
        RbacPermission.__table__, RbacRolePermission.__table__,
    ]
    Base.metadata.create_all(engine,tables=tables)
    user,role,perms=[str(uuid4()) for _ in range(3)]
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO app_user (id,username,external_subject,external_email,is_active)
            VALUES (:id,'synthetic-user',:subject,:email,1)
        """),{"id":user,"subject":SUBJECT,"email":EMAIL})
        conn.execute(text("INSERT INTO rbac_role(id,role_code) VALUES (:id,'reader')"),
                     {"id":role})
        conn.execute(text("""
            INSERT INTO app_user_role (id,app_user_id,rbac_role_id)
            VALUES (:id,:user,:role)
        """),{"id":str(uuid4()),"user":user,"role":role})
        conn.execute(text("""
            INSERT INTO rbac_permission (id,permission_code)
            VALUES (:id,:permission)
        """),{"id":perms,"permission":REVIEW_PERMISSION})
    with Session(engine,autoflush=False,expire_on_commit=False) as session:
        yield session,user,role,perms
    engine.dispose()


def _review_grant(session,role,permission_id):
    session.execute(text("""
        INSERT INTO rbac_role_permission (id,rbac_role_id,rbac_permission_id)
        VALUES (:id,:role,:permission)
    """),{"id":str(uuid4()),"role":role,"permission":permission_id})
    session.commit()


def test_v121_forged_authenticated_user_and_permissions_never_write(db):
    session,_user,_role,_permission=db
    result=assess_candidate_review_identity(session,candidate=_auth(),command=_command())
    assert result["schema"]==SCHEMA
    assert result["canonical_subject_matched"] is True
    assert result["email_bound_to_subject"] is True
    assert result["explicit_review_grant_present"] is False
    assert result["explicit_supervisor_grant_present"] is False
    assert result["oidc_token_verified_by_this_service"] is False
    assert result["trusted_session_provenance_attested"] is False
    assert result["allow_write"] is False
    assert result["authorized_ledger_writes"]==0
    assert result["authorized_storage_binding_writes"]==0
    assert SUBJECT not in str(result) and EMAIL not in str(result)


def test_v121_explicit_database_permission_still_not_authority(db):
    session,_user,role,permission=db
    _review_grant(session,role,permission)
    result=assess_candidate_review_identity(
        session,candidate=_auth(roles=(),permissions=()),command=_command()
    )
    assert result["explicit_review_grant_present"] is True
    assert result["allow_write"] is False
    assert result["oidc_token_verified_by_this_service"] is False
    assert result["independent_supervisory_approval_verified"] is False


def test_v121_revoked_grant_not_reused_from_claimed_roles(db):
    session,_user,role,permission=db
    _review_grant(session,role,permission)
    result=assess_candidate_review_identity(session,candidate=_auth(),command=_command())
    assert result["explicit_review_grant_present"] is True
    session.execute(text("DELETE FROM rbac_role_permission"))
    session.commit()
    again=assess_candidate_review_identity(session,candidate=_auth(),command=_command())
    assert again["explicit_review_grant_present"] is False
    assert again["allow_write"] is False


@pytest.mark.parametrize("mode",[
    "header_stub","google_iap_jwt","anonymous","",None,
])
def test_v121_non_google_oidc_mode_denied(db,mode):
    session,*_=db
    with pytest.raises(PermissionError,match="BLOCKED=V121_OIDC_CONTEXT_NOT_TRUSTED"):
        assess_candidate_review_identity(session,candidate=_auth(mode=mode),command=_command())


@pytest.mark.parametrize("subject,email",[
    (None,EMAIL),("",EMAIL),("wrong-subject",EMAIL),
    (SUBJECT,None),(SUBJECT,""),(SUBJECT,"wrong@example.invalid"),
])
def test_v121_subject_email_required_exactly(db,subject,email):
    session,*_=db
    with pytest.raises(PermissionError,match="BLOCKED=V121_"):
        assess_candidate_review_identity(
            session,candidate=_auth(subject=subject,email=email),command=_command()
        )


@pytest.mark.parametrize("field",["new","dirty","deleted"])
def test_v121_rejects_existing_pending_session_mutations(db,field):
    session,user,*_=db
    existing=session.get(AppUser,user)
    if field=="new":
        session.add(AppUser(id=str(uuid4()),username="pending",is_active=True))
    elif field=="dirty":
        existing.display_name="not-committed"
    else:
        session.delete(existing)
    with pytest.raises(ValueError,match="BLOCKED=V121_SESSION_HAS_PENDING_MUTATIONS"):
        assess_candidate_review_identity(session,candidate=_auth(),command=_command())
    session.rollback()


def test_v121_inactive_subject_denied(db):
    session,user,*_=db
    session.execute(text("UPDATE app_user SET is_active=0 WHERE id=:id"),{"id":user})
    session.commit()
    with pytest.raises(PermissionError,match="BLOCKED=V121_SUBJECT_NOT_UNIQUE_ACTIVE"):
        assess_candidate_review_identity(session,candidate=_auth(),command=_command())


def test_v121_ambiguous_subject_denied(db):
    session,user,*_=db
    # SQLite unique key normally rejects duplicates. Remove/rebuild only
    # within disposable test DB to simulate a corrupted provisioning snapshot.
    session.execute(text("UPDATE app_user SET external_subject=NULL WHERE id=:id"),{"id":user})
    session.execute(text("""
        INSERT INTO app_user(id,username,external_subject,external_email,is_active)
        VALUES (:id,'second-user',:subject,'second@example.invalid',1)
    """),{"id":str(uuid4()),"subject":SUBJECT})
    session.commit()
    with pytest.raises(PermissionError,match="BLOCKED=V121_SUBJECT_EMAIL_MISMATCH"):
        assess_candidate_review_identity(session,candidate=_auth(),command=_command())


def test_v121_invalid_draft_rejected_before_query(db):
    session,*_=db
    with pytest.raises(ValueError,match="BLOCKED=V118_FROZEN_SNAPSHOT"):
        assess_candidate_review_identity(
            session,candidate=_auth(),
            command=replace(_command(),source_snapshot_sha256="a"*64)
        )


def test_v121_untyped_candidate_denied(db):
    session,*_=db
    with pytest.raises(PermissionError,match="BLOCKED=V121_OIDC_CONTEXT_NOT_TRUSTED"):
        assess_candidate_review_identity(session,candidate={"auth_mode":"google_oidc"},
                                         command=_command())
