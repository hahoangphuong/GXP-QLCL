"""V130: complete four-role assignment and independent identity-axis tests.

All 286 tests are synthetic, offline, deny-only. They can identify collisions,
but structurally different claims are never verified principal identities.
"""
from __future__ import annotations

from dataclasses import replace
from itertools import combinations, product

import pytest

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties, assess_untrusted_separation, DENIAL,
)

IDS = (
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
)


def _actor(index):
    return ClaimedActor(
        actor_user_id=IDS[index],
        external_subject=f"synthetic-oidc-sub-{index}",
        email=f"synthetic-{index}@example.invalid",
        verified_claim=True,
    )


def _duties(indices):
    return UntrustedDuties(*(_actor(i) for i in indices),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


@pytest.mark.parametrize("assignment",list(product(range(4),repeat=4)))
def test_v130_every_256_complete_four_role_assignment_denies(assignment):
    report=assess_untrusted_separation(_duties(assignment))
    distinct=len(set(assignment))
    assert report["claimed_distinct_actor_count"]==distinct
    assert report["syntactically_distinct_actors"] is (distinct==4)
    assert report["claimed_user_id_collision"] is (distinct<4)
    assert report["claimed_subject_collision"] is (distinct<4)
    assert report["claimed_email_collision"] is (distinct<4)
    assert report["authenticated_principal_binding_verified"] is False
    assert report["independent_source_verifier_verified"] is False
    assert report["allow_ledger_write"] is False
    assert report["allow_approval"] is False
    assert report["allow_storage_binding_write"] is False
    assert report["database_writes"]==0
    assert report["reason"]==DENIAL


@pytest.mark.parametrize("axis",("actor_user_id","external_subject","email"))
@pytest.mark.parametrize("left,right",list(combinations(range(4),2)))
def test_v130_all_18_independent_axis_collisions_denied(axis,left,right):
    actors=[_actor(i) for i in range(4)]
    copied=getattr(actors[left],axis)
    if axis=="email":
        copied=copied.upper()
    actors[right]=replace(actors[right],**{axis:copied})
    report=assess_untrusted_separation(UntrustedDuties(*actors))
    assert report["claimed_user_id_collision"] is (axis=="actor_user_id")
    assert report["claimed_subject_collision"] is (axis=="external_subject")
    assert report["claimed_email_collision"] is (axis=="email")
    assert report["syntactically_distinct_actors"] is False
    assert report["allow_approval"] is False
    assert report["allow_ledger_write"] is False
    assert report["reason"]==DENIAL
    assert copied not in str(report)


@pytest.mark.parametrize("field,value,reason",(
    ("actor_user_id","not-a-uuid","ACTOR_SHAPE"),
    ("actor_user_id","11111111-1111-1111-8111-111111111111","ACTOR_SHAPE"),
    ("actor_user_id",None,"ACTOR_SHAPE"),
    ("external_subject","","ACTOR_SHAPE"),
    ("external_subject","  ","ACTOR_SHAPE"),
    ("external_subject","s"*256,"ACTOR_SHAPE"),
    ("email","","ACTOR_SHAPE"),
    ("email","missing-at-sign","ACTOR_SHAPE"),
    ("email","x"*250+"@example.invalid","ACTOR_SHAPE"),
    ("email",None,"ACTOR_SHAPE"),
    ("verified_claim","true","ACTOR_SHAPE"),
    ("verified_claim",1,"ACTOR_SHAPE"),
))
def test_v130_all_12_malformed_actor_claims_fail_closed(field,value,reason):
    actors=[_actor(i) for i in range(4)]
    actors[0]=replace(actors[0],**{field:value})
    with pytest.raises(ValueError,match="BLOCKED=V129_"+reason):
        assess_untrusted_separation(UntrustedDuties(*actors))
