# V121 — Non-routed, read-only Google OIDC subject to canonical RBAC assessment

## Existing authenticated identity and the trust gap

The GXP application already implements `backend/app/auth.py` with `get_authenticated_user`, Google OIDC verification, and canonical `AppUser` provisioning/roles. A separate GMP coverage intake workflow demonstrates how trusted identity is coupled to an active, provisioned Google subject and fresh DB permissions. **V121 does not implement another OIDC verifier.** It does not add an endpoint or alter existing authentication, and it cannot prove that a caller-constructed `AuthenticatedUser` came from the trusted request dependency.

`backend/app/services/legacy_reconciliation_review_auth_v121_readonly.py` introduces the non-routed `assess_candidate_review_identity` function. It:

- rejects sessions with any pending ORM writes **before** SELECT (autoflush defense);
- accepts only an `AuthenticatedUser` object with `auth_mode='google_oidc'`, nonblank subject and email. `header_stub`, IAP mode, anonymous and malformed subjects/emails are rejected for this design preview;
- performs a read-only, exact stable subject lookup of **one active** canonical `AppUser` and independently checks that the database-provisioned email matches; it **never falls back from subject to email**;
- queries **only explicit** `AppUserRole -> RbacRolePermission -> RbacPermission` DB grants, for the proposed `legacy_reconciliation.evidence_review` and `legacy_reconciliation.supervisory_approval` permissions; role names and `AuthenticatedUser.permissions` from the argument cannot substitute for fresh DB membership;
- returns a **redacted** report with booleans. It never returns a username, email, subject, Case/Site IDs, source reference, token, or role assignments. `allow_write=false`, zero authorized ledger/StorageBinding writes, no alleged authenticated token/session provenance, no document verification and no supervisory decision even if the explicit permission is present.

**Crucial limitation:** this is an input inspection and read-only RBAC candidate assessment, **not a trusted authorization guard**. Any caller can construct `AuthenticatedUser` or pass a stale object. A real writer must receive a server-owned identity from the existing verified request dependency within an authenticated route, recheck DB grants under a transaction and bind the actor to an independently controlled write role. V121 does none of this, and explicit grants to existing roles must not be issued merely to make a test PASS.

## Offline acceptance gate

`tests/test_legacy_reconciliation_review_auth_v121_readonly.py` uses a fresh in-memory SQLite database with canonical GXP `AppUser`, `RbacRole`, `AppUserRole`, `RbacPermission`, and `RbacRolePermission` tables. The matrix tests 21 scenarios: valid subject without grant, explicit DB grant still not authorization, revocation despite claimed role, non-OIDC modes, missing or mismatching subject/email, pending ORM mutations, inactive users, subject reassignment, invalid frozen snapshot and untyped context. A dedicated CI gate requires **exactly 21 PASS, 0 SKIP**.

This test proves only offline query behavior and denial, not proof of signed Google tokens. V117 PostgreSQL role ownership, V119 synthetic RLS idempotency, V118 deny-all draft intake, V120 spoofed-claim rejection and existing broader CI gates remain independently required.

## Operational safeguards

Do not attach this service to HTTP routes, accept direct writes, register/seed new review permissions, grant role memberships, change StorageBinding, execute Alembic 0035 on rehearsal, read NAS documents, merge or deploy on the basis of this design. The rehearsal source state remains 1,496 frozen Cases, 144 scoped audits, 112 exact folder metadata matches (not verified documents), and 32 unresolved; V116 VM read-only privileges passed and showed ledger tables not installed.

PR #755 stays **Draft**. V121 still requires full CI qualification of its **latest** candidate. Future production design requires a separately approved, genuinely verified identity-to-DB-actor boundary, transactional conflict/idempotency checks and independent supervisor/evidence decisions. All historical writes remain prohibited.
