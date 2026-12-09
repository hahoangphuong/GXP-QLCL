"""V132 synthetic alias-account red flags, always deny in SQLite memory."""
from __future__ import annotations

from dataclasses import replace
from itertools import combinations, product
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.models.phase1 import (
    AppUser, AppUserRole, RbacPermission, RbacRole, RbacRolePermission,
)
from backend.app.services.legacy_reconciliation_v132_memory_alias_audit import (
    inspect_untrusted_account_aliases, SCHEMA,
)
from backend.app.services.legacy_reconciliation_v131_four_actor_db_probe import (
    REQUIRED_PERMISSIONS,
)
from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties,
)


@pytest.fixture
def fixture_db():
    engine=create_engine("sqlite+pysqlite:///:memory:",future=True)
    Base.metadata.create_all(engine,tables=[
        AppUser.__table__,RbacRole.__table__,AppUserRole.__table__,
        RbacPermission.__table__,RbacRolePermission.__table__,
    ])
    actors=[]
    with engine.begin() as conn:
        for i,permission in enumerate(REQUIRED_PERMISSIONS):
            uid,role,perm=(str(uuid4()) for _ in range(3))
            username=f"v132user{i}"
            subject=f"v132-subject-{i}"
            email=f"v132-{i}@example.invalid"
            conn.execute(text("""
                INSERT INTO app_user(id,username,external_subject,external_email,is_active)
                VALUES (:id,:username,:subject,:email,1)
            """),dict(id=uid,username=username,subject=subject,email=email))
            conn.execute(text("""
                INSERT INTO rbac_role(id,role_code) VALUES (:id,:code)
            """),dict(id=role,code=f"v132-role-{i}"))
            conn.execute(text("""
                INSERT INTO rbac_permission(id,permission_code) VALUES (:id,:code)
            """),dict(id=perm,code=permission))
            conn.execute(text("""
                INSERT INTO app_user_role(id,app_user_id,rbac_role_id)
                VALUES (:id,:user,:role)
            """),dict(id=str(uuid4()),user=uid,role=role))
            conn.execute(text("""
                INSERT INTO rbac_role_permission(id,rbac_role_id,rbac_permission_id)
                VALUES (:id,:role,:permission)
            """),dict(id=str(uuid4()),role=role,permission=perm))
            actors.append(ClaimedActor(
                actor_user_id=uid,external_subject=subject,
                email=email,verified_claim=True,
            ))
    with Session(engine,autoflush=False,expire_on_commit=False) as session:
        yield session,actors
    engine.dispose()


def duties(actors,flags=(True,True,True,True)):
    return UntrustedDuties(
        *(replace(a,verified_claim=flag) for a,flag in zip(actors,flags)),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


def check(report):
    assert report["schema"]==SCHEMA
    assert report["canonical_personhood_verified"] is False
    assert report["independent_supervisor_verified"] is False
    assert report["independent_source_verifier_verified"] is False
    assert report["authorization_to_write"] is False
    assert report["allow_approval"] is False
    assert report["allow_storage_binding_write"] is False
    assert report["database_writes"]==0
    assert "example.invalid" not in str(report)
    assert "v132-subject" not in str(report)


def test_v132_four_valid_distinct_accounts_and_grants_are_not_authorization(fixture_db):
    session,actors=fixture_db
    report=inspect_untrusted_account_aliases(session,duties=duties(actors))
    assert report["matched_canonical_actor_rows"]==4
    assert report["observed_exact_role_grants"]==4
    assert report["distinct_suspicious_account_pairs"]==0
    check(report)


@pytest.mark.parametrize("index",range(4))
@pytest.mark.parametrize("alias_kind",["email","username","inactive_email"])
def test_v132_12_secondary_account_aliases(fixture_db,index,alias_kind):
    session,actors=fixture_db
    with session.begin():
        kwargs=dict(
            id=str(uuid4()),username=f"v132-extra-{index}",
            subject=f"v132-extra-subject-{index}",
            email=f"v132-extra-{index}@example.invalid",
            active=1,
        )
        if alias_kind in ("email","inactive_email"):
            kwargs["email"]=actors[index].email.upper()
        else:
            kwargs["username"]=f"V132USER{index}"
        if alias_kind=="inactive_email":
            kwargs["active"]=0
        session.execute(text("""
            INSERT INTO app_user
                (id,username,external_subject,external_email,is_active)
            VALUES (:id,:username,:subject,:email,:active)
        """),kwargs)
    report=inspect_untrusted_account_aliases(session,duties=duties(actors))
    assert report["active_email_alias_pairs"] == (1 if alias_kind=="email" else 0)
    assert report["active_username_alias_pairs"] == (1 if alias_kind=="username" else 0)
    assert report["suspicious_pairs_touching_claimed_accounts"] == (
        0 if alias_kind=="inactive_email" else 1
    )
    check(report)


@pytest.mark.parametrize("left,right",list(combinations(range(4),2)))
@pytest.mark.parametrize("axis",["email","username"])
def test_v132_12_existing_role_account_alias_pairs(fixture_db,left,right,axis):
    session,actors=fixture_db
    if axis=="email":
        session.execute(text("""
            UPDATE app_user SET external_email=:value WHERE id=:id
        """),{"value":actors[left].email.upper(),"id":actors[right].actor_user_id})
    else:
        session.execute(text("""
            UPDATE app_user SET username=:value WHERE id=:id
        """),{"value":f"V132USER{left}","id":actors[right].actor_user_id})
    session.commit()
    report=inspect_untrusted_account_aliases(session,duties=duties(actors))
    assert report["active_email_alias_pairs"]==(1 if axis=="email" else 0)
    assert report["active_username_alias_pairs"]==(1 if axis=="username" else 0)
    assert report["suspicious_pairs_touching_claimed_accounts"]==1
    if axis=="email":
        assert report["matched_canonical_actor_rows"]==3
    else:
        assert report["matched_canonical_actor_rows"]==4
    check(report)


@pytest.mark.parametrize("flags",list(product((False,True),repeat=4)))
def test_v132_16_forged_verified_claim_vectors_cannot_grant(fixture_db,flags):
    session,actors=fixture_db
    report=inspect_untrusted_account_aliases(
        session,duties=duties(actors,flags))
    assert report["matched_canonical_actor_rows"]==4
    assert report["observed_exact_role_grants"]==4
    check(report)


@pytest.mark.parametrize("index",range(4))
def test_v132_four_wrong_provisioned_subjects_never_authorize(fixture_db,index):
    session,actors=fixture_db
    actors[index]=replace(actors[index],external_subject="forged-v132")
    report=inspect_untrusted_account_aliases(session,duties=duties(actors))
    assert report["matched_canonical_actor_rows"]==3
    assert report["observed_exact_role_grants"]==3
    check(report)


def test_v132_file_backed_database_rejected():
    # This contract never probes any disk-backed DB, let alone rehearsal.
    engine=create_engine("sqlite+pysqlite:///not-a-disposable-memory-db.sqlite")
    try:
        with Session(engine) as session:
            actors=[
                ClaimedActor(str(uuid4()),f"subject-{i}",f"a{i}@example.invalid")
                for i in range(4)
            ]
            with pytest.raises(PermissionError,match="BLOCKED=V131_MEMORY_DATABASE_ONLY"):
                inspect_untrusted_account_aliases(session,duties=duties(actors))
    finally:
        engine.dispose()
