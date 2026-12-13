# V119 — Disposable actor-scoped idempotency transaction experiment

## Dependency and purpose

V117 isolated PostgreSQL role separation CI previously produced **4 PASS / 1 FAIL**: the disposable `migrator` role lacked schema `USAGE` while the test tried introspecting qualified table privileges; cleanup checked the string `"owner"` against the list of generated role identifiers, so it failed to return ownership before dropping that role. Both errors have now been corrected on the Draft PR #755 branch. A complete current-candidate CI PASS is **not yet established**.

V118 provides an immutable, **untrusted** draft intake/evidence/review-event command format. V119 tests idempotency semantics **without creating any runtime writer**, granting any live permission, verifying a user identity or opening any document. The only writes V119 makes are synthetically inserted reservations in a random PostgreSQL schema inside the GitHub Actions disposable `gxp_qlcl_test` service DB; they are cleaned up by deleting that disposable schema.

## Actor scope and idempotency contract

`tools/legacy_reconciliation_v119_disposable_idempotency.py` contains a pure status classifier that distinguishes `NEW_RESERVATION_ONLY`, `IDENTICAL_REPLAY_NO_WRITE`, and `CONFLICT_DIFFERENT_PAYLOAD_DENIED`. It requires a **synthetic** test role label and a structurally valid digest, and refuses unsafe actor labels or malformed stored digests. The user-supplied `actor_claim` is *never* used as PostgreSQL actor authority; it remains untrusted. `prepare_disposable_reservation` explicitly reports that database identity, end-user authentication, RBAC, supervisory approval, lease persistence and real business writes are **not verified**.

`tests/test_legacy_reconciliation_v119_disposable_idempotency_postgres.py` creates a random isolated schema and two unique, NOLOGIN, non-superuser, no-inheritance PostgreSQL actor roles. It grants these roles only schema USAGE and SELECT/INSERT to a **synthetic reservation table**, not to real ledger tables or StorageBinding. `SET LOCAL ROLE` is used only to simulate two distinct DB role identities; it is **not proof of real OIDC login authentication**. The reservation table uses UNIQUE (actor_role, command_key) and a CHECK forcing the status to `RESERVED_NO_LEDGER_WRITE`.

The first integration case asserts: first reservation succeeds, identical replay is a no-write duplicate, changed digest under the same actor/token is a conflict, and the same token under a different DB actor has independent scope. The second case uses two PostgreSQL connections and coordinated threads to demonstrate that racing same-actor/same-token inserts yield one row and one identical replay (never two reservations). PostgreSQL transactions, not a process-global dictionary, enforce the uniqueness. These are a **prototype of persistence semantics**, not a production lease table, service API or business approval.

The GitHub CI PostgreSQL gate requires **exactly two tests PASS and zero SKIP**, separately from V117's five-role/integrity tests and V118's 70 no-write contract tests. Synthetic offline V119 tests check denial of unsupported actor labels, invalid digests, forged caller claims, and accidental reporting of authentication or write authorization.

## Not implemented and prohibited

No live role grants/revokes, no Alembic migration on `gxp_legacy_rehearsal`, no business table writes, no authenticated user session, no verified document hash, no reviewer/supervisor authorization, no source-lineage verification, no StorageBinding creation and no NAS access. The existing VM role privilege audit V116 remains valid and does not need to run again.

The final production design must bind a **real verified OIDC principal** to an independently constrained DB writer, implement a server-owned transactional idempotency key, enforce exact review/event sequencing and durable append-only audit, and require an independent qualified approval decision. **Do not turn on an event writer from V119 alone.** PR #755 remains Draft; no merge/deploy without owner authorization.
