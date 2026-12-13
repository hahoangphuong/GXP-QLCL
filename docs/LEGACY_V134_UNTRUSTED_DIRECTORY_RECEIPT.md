# V134 — Directory-attestation receipt syntax is not signature verification

V133 baseline `a5e4ba79b7f4d170e9bd47241298e4f8557316da` qualified with all 10/10 CI jobs SUCCESS in [workflow #48292988052](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48292988052).

V134 introduces an offline **untrusted receipt** describing a purported directory source: issuer, audience, signing key identifier, claimed payload SHA-256, signature-shaped string, issuance/expiry timestamps and four asserted check flags. Each field is caller-controlled. The module has no key store, trusted clock, authoritative source bytes, revocation directory, cryptographic verifier or OIDC session and **does not authenticate any link or person**.

The module composes V133's account-link graph and returns only redacted counts/booleans, preserving `allow_write=false`, `allow_approval=false`, `allow_storage_binding_write=false` and zero database writes even if issuer/key/digest/signature-shaped strings appear correct and all flags are true. The syntactic time ordering check is not an expiry/freshness judgment.

The **100 synthetic cases** consist of 64 complete link graphs paired with an apparently signed but unverified receipt, 16 forged-verification boolean vectors, 12 malformed receipt fields and eight claimed time-window orderings. CI requires **100 PASS, 0 SKIP** alongside every earlier gate.

**Actual release prerequisites remain unimplemented**: an isolated trusted adapter with pinned issuer/audience and rotating public keys, cryptographic signature verification against original canonical bytes, revocation and key lifecycle checks, freshness against a server clock, independent authoritative person/account links, verified Google OIDC session/identity, current RBAC and conflict-of-interest controls. Implementing any such service must not automatically introduce a writer or approve the pending reconciliation.

PR #755 remains Draft. No merge/deploy; no Alembic `0035` on rehearsal; no `gxp_app` privilege changes; no ledger/API/StorageBinding/Synology writes.
