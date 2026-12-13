# V136 — Synthetic Ed25519 key rotation, early revocation and expiry

V135 exact SHA `fe9f0adff61db606981ab55fce57eb21d5da41c0` achieved full CI SUCCESS in [run 48296417748](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48296417748). This is the qualified baseline.

V136 extends the isolated cryptographic exercise with **two distinct Ed25519 public test keys** and a frozen test-only rotation schedule. The old key is retired at switch epoch and revoked earlier in a simulated emergency, while the new key starts during an overlap interval. A fixture receipt must have canonical source bytes, pinned fixture issuer/audience, declared `kid` matching the selected test public key, signature verified under that key, an epoch within that key's active and non-revoked window, and a bounded synthetic receipt lifetime. Multiple account-link cases are exercised under rotation. **All signing seeds are public in the tests.**

The injected `fixture_epoch` is **not a trustworthy clock**, the embedded key registry is **not a real identity-provider or directory trust root**, the simulated revocation data is **not a current authority feed**, and the original identities/links remain caller-controlled. Therefore every cryptographically valid fixture returns `production_trust_anchor_verified=false`, `trusted_revocation_registry_verified=false`, `server_clock_attested=false`, `natural_person_independence_verified=false` and **`allow_write=false`, `allow_approval=false`, `allow_storage_binding_write=false`**. This is deliberately neither a production admission service nor a reviewer authorization service.

Tests: **104 isolated synthetic scenarios**, consisting of 64 signed account-link graphs under the rotated key, 16 old/new key lifecycle boundaries, eight payload mutations, eight receipt expiry cases and eight wrong-key or signature-shape failures. The dedicated CI gate requires **104 PASS, no SKIP**, in addition to V118–V135 and all full-suite jobs.

No runtime routes, data migrations, real key downloads, OIDC account connections, database role changes, ledger writes, StorageBinding/Synology changes or deployment. Keep PR #755 Draft.
