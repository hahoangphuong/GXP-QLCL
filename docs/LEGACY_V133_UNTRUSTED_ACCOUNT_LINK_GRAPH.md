# V133 — Untrusted account-link graph and source-personhood boundary

## Qualified predecessor

V132 SHA `6bab22fb7c3ab2ce0fe1cdb078b62b39536ff642` achieved full CI SUCCESS in [workflow #48290992627](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48290992627), including 46/46 alias tests, all backend shards, PostgreSQL gates and final required gate.

## Why this batch

A person may control different OIDC subjects, different emails and usernames. V129–V132 compare syntax, explicit synthetic RBAC and active account aliases, but **absence of a shared attribute is not a trusted finding of independence**. V133 adds a graph of *claimed possible account connections*, with at most sixteen untrusted edges across the four proposed roles. Each input link declares two candidate account IDs, a hint type (user assertion, unverified imported directory information, shared-device hint or manual note) and a caller-provided `claimed_verified` boolean. None is a trusted source.

The graph computes connected components and all six possible role-pair relationships, including transitive connections and possible reviewer–supervisor, submitter–supervisor and reviewer–verifier conflicts. It deduplicates symmetric edges, rejects self-links, unknown actor IDs, malformed link types and oversized collections, and reveals **only aggregate numbers and boolean conflict flags**. No identity string is included in the output. Even all six claimed links and all booleans `true` are not source authentication.

**Never use a link or the lack of one to authorize an action.** The diagnostic always returns `independent_personhood_verified=false`, `trusted_directory_attestation=false`, `source_of_link_authenticated=false`, `allow_write=false`, `allow_approval=false` and zero writes. No actual directory link, identity provider record, supervisory personhood evidence or trusted document is consulted.

## Test contract

`tests/test_legacy_reconciliation_v133_account_link_graph.py` contains exactly **100 offline tests**: 64 complete graph configurations of six possible edges, 16 forged verification-flag vectors, six symmetrical edge reversals, six duplicate-edge cases, six invalid external endpoints, the empty graph and the fully connected graph. The CI gate requires **100 PASS with zero SKIP**, additive to all previous gates and complete backend shards.

This is a non-routed offline diagnostic. PR #755 stays Draft; no merge/deploy, no Alembic 0035 on rehearsal, no role grant, no actual ledger or StorageBinding write, no Synology access.
