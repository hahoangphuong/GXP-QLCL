"""100 V133 synthetic account-link configurations, always deny."""
from __future__ import annotations

from itertools import combinations, product
from uuid import uuid4

import pytest

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ClaimedActor, UntrustedDuties,
)
from tools.legacy_reconciliation_v133_account_link_graph import (
    ClaimedAccountLink, DENIAL, inspect_untrusted_account_links,
)

IDS = (
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
)
PAIRS = tuple(combinations(range(4),2))


def _duties():
    return UntrustedDuties(*(ClaimedActor(
        actor_user_id=IDS[i],
        external_subject=f"untrusted-subject-{i}",
        email=f"untrusted-actor-{i}@example.invalid",
        verified_claim=True,
    ) for i in range(4)),
        original_document_verified_claim=True,
        case_site_lineage_verified_claim=True,
        independent_rbac_verified_claim=True,
    )


def _link(i, j, *, reverse=False, verified=False):
    a,b = (j,i) if reverse else (i,j)
    return ClaimedAccountLink(
        IDS[a],IDS[b],
        source_kind="DIRECTORY_IMPORT_HINT",
        claimed_verified=verified,
    )


def _assert_denied(report):
    assert report["decision"]==DENIAL
    assert report["independent_personhood_verified"] is False
    assert report["source_of_link_authenticated"] is False
    assert report["trusted_directory_attestation"] is False
    assert report["current_role_grants_verified"] is False
    assert report["allow_write"] is False
    assert report["allow_approval"] is False
    assert report["allow_storage_binding_write"] is False
    assert report["authorized_ledger_writes"]==0
    assert report["authorized_storage_binding_writes"]==0
    assert all(x not in str(report) for x in IDS)
    assert "example.invalid" not in str(report)


@pytest.mark.parametrize("mask",range(64))
def test_v133_every_six_edge_graph_denied(mask):
    edges = tuple(_link(i,j,verified=True)
                  for bit,(i,j) in enumerate(PAIRS) if mask & (1<<bit))
    report=inspect_untrusted_account_links(_duties(),edges)
    assert report["unique_claimed_link_edges"]==mask.bit_count()
    # Independent model for component count and pairwise reachability.
    groups=[{i} for i in range(4)]
    for bit,(i,j) in enumerate(PAIRS):
        if mask & (1<<bit):
            left=next(g for g in groups if i in g)
            right=next(g for g in groups if j in g)
            if left is not right:
                left.update(right)
                groups.remove(right)
    expected=sum(any({i,j}.issubset(g) for g in groups)
                 for i,j in PAIRS)
    assert report["possible_same_person_groups"]==len(groups)
    assert report["possible_same_person_role_pairs"]==expected
    assert report["possible_supervisor_reviewer_conflict"] is any(
        {1,2}.issubset(g) for g in groups
    )
    assert report["possible_supervisor_submitter_conflict"] is any(
        {0,2}.issubset(g) for g in groups
    )
    _assert_denied(report)


@pytest.mark.parametrize("flags",tuple(product((False,True),repeat=4)))
def test_v133_sixteen_fake_directory_verified_flag_vectors_denied(flags):
    links=tuple(_link(*PAIRS[i],verified=flags[i]) for i in range(4))
    report=inspect_untrusted_account_links(_duties(),links)
    assert report["unique_claimed_link_edges"]==4
    _assert_denied(report)


@pytest.mark.parametrize("pair",PAIRS)
def test_v133_six_reversed_edges_are_symmetric(pair):
    direct=inspect_untrusted_account_links(_duties(),(_link(*pair),))
    reverse=inspect_untrusted_account_links(
        _duties(),(_link(*pair,reverse=True),)
    )
    assert direct==reverse
    _assert_denied(direct)


@pytest.mark.parametrize("pair",PAIRS)
def test_v133_six_duplicate_or_reversed_edges_deduplicated(pair):
    report=inspect_untrusted_account_links(_duties(),(
        _link(*pair),_link(*pair),_link(*pair,reverse=True),
    ))
    assert report["unique_claimed_link_edges"]==1
    assert report["possible_same_person_role_pairs"]==1
    _assert_denied(report)


@pytest.mark.parametrize("pair",PAIRS)
def test_v133_six_unknown_link_endpoints_refused(pair):
    link=ClaimedAccountLink(IDS[pair[0]],str(uuid4()))
    with pytest.raises(ValueError,match="BLOCKED=V133_LINK_ENDPOINT"):
        inspect_untrusted_account_links(_duties(),(link,))


def test_v133_no_visible_link_never_proves_independence():
    report=inspect_untrusted_account_links(_duties(),())
    assert report["possible_same_person_role_pairs"]==0
    assert report["possible_same_person_groups"]==4
    assert report["independent_personhood_verified"] is False
    _assert_denied(report)


def test_v133_all_six_claimed_links_are_not_identity_proof():
    report=inspect_untrusted_account_links(_duties(),tuple(
        _link(i,j,verified=True) for i,j in PAIRS
    ))
    assert report["possible_same_person_role_pairs"]==6
    assert report["possible_same_person_groups"]==1
    assert report["independent_personhood_verified"] is False
    _assert_denied(report)
