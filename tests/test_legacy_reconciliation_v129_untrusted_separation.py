"""V129 synthetically claimed four-way separation stays deny-all."""
from __future__ import annotations

from dataclasses import replace
from itertools import combinations, product

import pytest

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties, assess_untrusted_separation, DENIAL, ROLES,
)
from tools.legacy_reconciliation_intake_v118_offline import (
    DraftIntakeCommand, REVIEW_ROUTE_CODES, SNAPSHOT_SHA,
)
from tools.legacy_reconciliation_v128_untrusted_release_matrix import (
    UntrustedReleaseClaims, evaluate_untrusted_release, DECISION,
)


IDS = (
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
)


def actor(i):
    return ClaimedActor(
        actor_user_id=IDS[i],
        external_subject=f"synthetic-subject-{i}",
        email=f"operator{i}@example.invalid",
        verified_claim=True,
    )


def duties(indices=(0,1,2,3)):
    return UntrustedDuties(*(actor(i) for i in indices),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


@pytest.mark.parametrize("indices",list(product(range(4),repeat=3)))
def test_v129_all_64_role_assignment_variations_denied(indices):
    # Every possible triple for submitter/reviewer/supervisor; a fourth
    # independent source-verifier position is held fixed.
    report=assess_untrusted_separation(duties((*indices,3)))
    distinct=len(set((*indices,3)))==4
    assert report["syntactically_distinct_actors"] is distinct
    assert report["claimed_subject_collision"] is (not distinct)
    assert report["claimed_user_id_collision"] is (not distinct)
    assert report["claimed_email_collision"] is (not distinct)
    assert report["allow_ledger_write"] is False
    assert report["allow_approval"] is False
    assert report["allow_storage_binding_write"] is False
    assert report["reason"]==DENIAL


@pytest.mark.parametrize("flags",list(product((False,True),repeat=3)))
def test_v129_eight_independent_evidence_flag_vectors_still_denied(flags):
    fields=("original_document_verified_claim",
            "case_site_lineage_verified_claim",
            "independent_rbac_verified_claim")
    claim=replace(duties(),**dict(zip(fields,flags)))
    result=assess_untrusted_separation(claim)
    assert result["syntactically_distinct_actors"] is True
    assert result["source_custody_verified"] is False
    assert result["case_site_lineage_verified"] is False
    assert result["current_rbac_verified"] is False
    assert result["allow_ledger_write"] is False


@pytest.mark.parametrize("malformed",[
    None,{},True,"admin",object(),[duties()],
])
def test_v129_six_untyped_claim_objects_refused(malformed):
    with pytest.raises(ValueError,match="BLOCKED=V129_DUTIES_TYPE"):
        assess_untrusted_separation(malformed)


@pytest.mark.parametrize("left,right",list(combinations(range(4),2)))
def test_v129_six_cross_role_email_alias_collisions(left,right):
    principals=[actor(i) for i in range(4)]
    principals[right]=replace(principals[right],
        email=principals[left].email.upper())
    outcome=assess_untrusted_separation(UntrustedDuties(*principals))
    assert outcome["claimed_subject_collision"] is False
    assert outcome["claimed_user_id_collision"] is False
    assert outcome["claimed_email_collision"] is True
    assert outcome["syntactically_distinct_actors"] is False
    assert outcome["allow_approval"] is False


def test_v129_distinct_user_subject_email_never_establish_trust():
    result=assess_untrusted_separation(duties())
    assert result["claimed_distinct_actor_count"]==4
    assert result["syntactically_distinct_actors"] is True
    assert result["authenticated_principal_binding_verified"] is False
    assert result["supervisor_independence_verified"] is False
    assert result["independent_source_verifier_verified"] is False
    assert all(v is False for k,v in result.items() if k.startswith("allow_"))
    assert all(ID not in str(result) for ID in IDS)
    assert "example.invalid" not in str(result)


def test_v129_all_true_v128_and_distinct_v129_cannot_authorize_release():
    untrusted=UntrustedReleaseClaims(*([True]*6))
    command=DraftIntakeCommand(
        case_id=IDS[0],site_id=IDS[1],
        source_snapshot_sha256=SNAPSHOT_SHA,
        evidence_route=REVIEW_ROUTE_CODES[0],
        actor_claim=IDS[2],idempotency_key="v129-original",
    )
    predecessor=evaluate_untrusted_release(
        command,untrusted,operation="APPROVE",
    )
    separation=assess_untrusted_separation(duties())
    assert predecessor["decision"]==DECISION
    assert predecessor["authorization_to_write"] is False
    assert separation["allow_ledger_write"] is False
    assert separation["allow_approval"] is False
    assert separation["database_writes"]==0
