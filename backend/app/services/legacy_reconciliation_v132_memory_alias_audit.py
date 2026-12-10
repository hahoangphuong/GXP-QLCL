"""V132 disposable memory-only account-alias diagnostics, never authorization.

Email/username similarity is an ambiguity signal, NOT proof of shared personhood
or independence. No writer, no token verifier, no real database connections.
"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models.phase1 import AppUser
from backend.app.services.legacy_reconciliation_v131_four_actor_db_probe import (
    inspect_untrusted_four_actor_db,
)
from tools.legacy_reconciliation_v129_untrusted_separation import (
    UntrustedDuties, ROLES,
)

SCHEMA = "gxp-legacy-v132-memory-only-account-alias-audit/v1"


def inspect_untrusted_account_aliases(
    session: Session, *, duties: UntrustedDuties,
) -> dict:
    """Inspect synthetic ACTIVE account aliases, always deny all business writes.

    Re-use V131's strict in-memory Session and claim-shape checks, then compare
    active provisioned users by normalized email/username. Same normalized
    attribute on two accounts is a suspicious signal, not a verified identity.
    No cross-user identity federation, supervisor independence, or source
    custody is established by this offline code.
    """
    base = inspect_untrusted_four_actor_db(session, duties=duties)
    with session.no_autoflush:
        rows = session.scalars(
            select(AppUser).where(AppUser.is_active.is_(True))
            .execution_options(populate_existing=True)
        ).all()

    email_groups: dict[str, set[str]] = defaultdict(set)
    username_groups: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if isinstance(row.external_email, str) and row.external_email.strip():
            email_groups[row.external_email.strip().casefold()].add(row.id)
        if isinstance(row.username, str) and row.username.strip():
            username_groups[row.username.strip().casefold()].add(row.id)

    def ambiguous_pairs(groups: dict[str, set[str]]) -> set[tuple[str, str]]:
        return {
            tuple(sorted((a, b)))
            for ids in groups.values()
            if len(ids) > 1
            for i, a in enumerate(sorted(ids))
            for b in sorted(ids)[i+1:]
        }

    email_pairs = ambiguous_pairs(email_groups)
    username_pairs = ambiguous_pairs(username_groups)
    suspicious_pairs = email_pairs | username_pairs
    role_ids = {getattr(duties, role).actor_user_id for role in ROLES}
    return {
        "schema": SCHEMA,
        "claimed_role_count": 4,
        "matched_canonical_actor_rows": base["matched_canonical_actor_rows"],
        "observed_exact_role_grants": base["observed_exact_role_grants"],
        "active_email_alias_pairs": len(email_pairs),
        "active_username_alias_pairs": len(username_pairs),
        "distinct_suspicious_account_pairs": len(suspicious_pairs),
        "suspicious_pairs_touching_claimed_accounts": sum(
            a in role_ids or b in role_ids for a, b in suspicious_pairs
        ),
        "canonical_personhood_verified": False,
        "independent_supervisor_verified": False,
        "independent_source_verifier_verified": False,
        "fresh_verified_request_principal": False,
        "document_source_verified": False,
        "authorization_to_write": False,
        "allow_approval": False,
        "allow_storage_binding_write": False,
        "database_writes": 0,
    }
