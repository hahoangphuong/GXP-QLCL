# V137 — Trust-boundary quarantine, no operational issuer configured

Baseline: V136 candidate `abc9466a8b2c91c0d31c535c2c78cfabbd5aada7`; all 10 CI jobs SUCCESS in [run 48298043944](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48298043944), including 104 V136 no-skip tests.

## Threat model and explicit limitations

V135 and V136 test public Ed25519 keys, deterministic fixture epochs and simulated revocation. Their signatures are **not** attestation of a real issuer. Caller-supplied issuer IDs, key IDs, keys, policy documents, timestamps, replay assertions, account links, email and self-declared `verified_claim` flags cannot create a trusted directory, establish four independent natural persons or authorize business approval.

V137 deliberately supplies an isolated **deny-only quarantine function**. It has no configured production trust anchor, no trusted issuer policy, no real OIDC request, no authoritative canonical RBAC lookup, no trusted system clock, and no atomic durable replay register. It does not parse a signature or claim to prevent real replay; it treats even signed-fixture summaries as untrusted inputs. Input values are never reflected in decisions or logs. This is a refusal contract, **not a complete signature verifier** and **not an operational authentication system**.

Before any production verifier could be considered, independent authority onboarding would require issuer-specific key provenance and auditable rotation/revocation semantics; pinned application audience; authenticated current OIDC session; independently maintained server time and atomic replay records; identity resolution and conflict checks; current RBAC and supervisory approvals; security review and explicit change approval. None is provided or inferred here.

## Test and change boundary

96 parametrized no-skip scenarios: 64 possible account-link graphs, 16 forged issuer/key/time/replay/authorization assertions, and 16 malformed or adversarial input shapes. Dedicated GitHub CI gate; regression V131–V136 retained.

No runtime routes, database/ledger/storage writes, Synology access, private keys, migration, rehearsal changes, permission elevation, merge or deployment. PR #755 remains Draft.
