# V120 — OIDC trust boundary, V117 teardown and actor-scoped disposable idempotency

## Prior CI evidence and root cause

The V119 candidate `0fa1f66df1de15fca938f6dbc2aaf58748e83b72` **did not PASS**. In PostgreSQL CI, four V112/V114/V117 tests passed and one failed: the V117 temporary `migrator` role's schema `USAGE` grant was not revoked in cleanup, so PostgreSQL refused to `DROP ROLE` due to remaining privilege dependencies. The test's test-schema logic otherwise progressed. V120 fixes the cleanup to include `migrator`, while continuing to restore ownership of all three ledger tables and both trigger functions before role deletion. All changes affect only random GitHub Actions PostgreSQL test schemas and roles.

## V120 identity boundary — still NO runtime writer

`tools/legacy_reconciliation_identity_v120_offline.py` defines data classes `ClaimedOidcContext` and `CandidateBinding` to represent **untrusted** actor/issuer/audience/token/role/permission claims. A caller-supplied token, plausible issuer, supervisor flag, or self-attested verifier is never accepted as authentication or authorization. `evaluate_claimed_principal` always returns `DENY_NO_TRUSTED_AUTHENTICATION_AND_RBAC_BINDING`, no database writes, no permission grants, no API routes, and no StorageBinding operations, even when draft intake syntax is valid.

`tests/test_legacy_reconciliation_identity_v120_offline.py` contains **38 parameterized cases**: forged roles, self-claimed review and supervisory permissions, unauthorized business/storage operations, fake verifier attestations, malformed identity contexts and explicit trust prerequisites. A separate CI gate requires exactly 38 PASS, zero SKIP. This is an offline boundary test **not** an OIDC/JWT verifier, authenticated service, OAuth client, API route or RBAC grant.

Future trust requirements remain unsatisfied: verified JWT signature/algorithm using server-configured keys, issuer/audience/expiry/nonce/session checks, trusted subject-to-user mapping, fresh permissions, authenticated independent reviewer/supervisor, provenance and full Case–Site lineage, transactional idempotency, serializable event state, and independently controlled ledger owner/migrator.

## V119 scope fix

The disposable V119 PostgreSQL experiment now explicitly enables and forces PostgreSQL Row-Level Security on the **synthetic reservation table**, with a policy enforcing `actor_role = current_user` on both read and insert. A test asserts a restricted synthetic actor cannot insert a reservation claiming another actor's identity and must receive SQLSTATE `42501`. Two roles on the same token still get separate reservation scope; concurrent same-token inserts still yield only one record. This change does not create policies on live tables, and it does not authorize any real document or ledger business write.

## Safety and release criteria

CI must validate at least the existing five V117 PostgreSQL tests, two V119 disposable PostgreSQL idempotency tests, 70 V118 offline draft cases and 38 V120 offline identity-denial cases, with all no-skip gates actually passing on the same candidate. Any other required CI failures also block advancement. **Never count a pending or cancelled run as PASS.** V116 live rehearsal privilege audit already passed in read-only mode; there is no need to repeat it.

PR #755 remains **Draft**. No migration 0035 on `gxp_legacy_rehearsal`, no new real database roles or grants, no production OIDC integration, no authenticated event writer, no StorageBinding writes, no Synology access, no merge and no deploy. The latest candidate requires complete CI qualification before any further rollout design can be considered.
