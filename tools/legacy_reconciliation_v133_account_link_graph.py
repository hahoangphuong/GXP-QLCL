"""V133 offline graph of untrusted possible same-person account links.

A hint from an imported directory, shared device or human note is not verified
identity or proof of independence. Only structural ambiguity is calculated.
No DB, HTTP, cryptography, login, ledger, StorageBinding or approval path.
"""
from __future__ import annotations

from dataclasses import dataclass

from tools.legacy_reconciliation_v129_untrusted_separation import (
    ROLES, UntrustedDuties, assess_untrusted_separation,
)

SCHEMA = "gxp-legacy-v133-untrusted-cross-account-link-graph/v1"
SOURCES = frozenset((
    "USER_ASSERTION",
    "DIRECTORY_IMPORT_HINT",
    "SHARED_DEVICE_HINT",
    "HUMAN_REVIEW_NOTE",
))
DENIAL = "DENY_CLAIMED_ACCOUNT_LINKS_NOT_VERIFIED_PERSONHOOD"


@dataclass(frozen=True, slots=True)
class ClaimedAccountLink:
    left_actor_user_id: str
    right_actor_user_id: str
    source_kind: str = "USER_ASSERTION"
    claimed_verified: bool = False


def inspect_untrusted_account_links(
    duties: UntrustedDuties, links: tuple[ClaimedAccountLink, ...],
) -> dict:
    """Map potential conflicts among four roles, ALWAYS deny all approvals.

    All links, their purported verification, and role identity inputs are
    caller-controlled. Never use this result as a positive identity assertion.
    """
    structural = assess_untrusted_separation(duties)
    if type(links) is not tuple or len(links) > 16:
        raise ValueError("BLOCKED=V133_LINK_COLLECTION_SHAPE")
    ids = tuple(getattr(duties, role).actor_user_id for role in ROLES)
    known = set(ids)
    parent = {id_: id_ for id_ in known}

    def root(x: str) -> str:
        while parent[x] != x:
            x = parent[x]
        return x

    seen_edges: set[frozenset[str]] = set()
    for link in links:
        if type(link) is not ClaimedAccountLink:
            raise ValueError("BLOCKED=V133_LINK_TYPE")
        if (
            type(link.left_actor_user_id) is not str
            or type(link.right_actor_user_id) is not str
            or type(link.claimed_verified) is not bool
            or type(link.source_kind) is not str
            or link.source_kind not in SOURCES
        ):
            raise ValueError("BLOCKED=V133_LINK_FIELDS")
        if (
            link.left_actor_user_id not in known
            or link.right_actor_user_id not in known
            or link.left_actor_user_id == link.right_actor_user_id
        ):
            raise ValueError("BLOCKED=V133_LINK_ENDPOINT")
        edge = frozenset((link.left_actor_user_id, link.right_actor_user_id))
        seen_edges.add(edge)
        a, b = root(link.left_actor_user_id), root(link.right_actor_user_id)
        if a != b:
            parent[b] = a

    connected_pairs = sum(
        root(ids[i]) == root(ids[j])
        for i in range(4) for j in range(i + 1, 4)
    )
    # Distinct account claims may still belong to one person without a link.
    return {
        "schema": SCHEMA,
        "claimant_roles": 4,
        "syntactically_distinct_actors": structural[
            "syntactically_distinct_actors"
        ],
        "unique_claimed_link_edges": len(seen_edges),
        "possible_same_person_role_pairs": connected_pairs,
        "possible_same_person_groups": len({root(id_) for id_ in ids}),
        "possible_supervisor_reviewer_conflict": root(ids[1]) == root(ids[2]),
        "possible_supervisor_submitter_conflict": root(ids[0]) == root(ids[2]),
        "possible_verifier_reviewer_conflict": root(ids[1]) == root(ids[3]),
        "independent_personhood_verified": False,
        "source_of_link_authenticated": False,
        "trusted_directory_attestation": False,
        "organizational_conflicts_verified": False,
        "current_role_grants_verified": False,
        "allow_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "authorized_ledger_writes": 0,
        "authorized_storage_binding_writes": 0,
        "decision": DENIAL,
    }
