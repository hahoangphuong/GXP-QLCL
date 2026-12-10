# V135 — Cryptographic Ed25519 verification using a PUBLIC test fixture only

## Baseline

V134 commit `0f5ef569e3570c24272c1363df4f7cb370105f46` is the immediate predecessor; V135 is only eligible for qualification after V134's exact-head full CI SUCCESS.

## Purpose and strict limitations

V134 checked the *shape* of purported directory attestations, never signatures. V135 introduces an **actual Ed25519 public-key signature check against exact canonical JSON bytes**, using the already pinned `cryptography` package. The key is embedded solely as a **publicly reproducible test fixture**. The private signing seed `00..1f` is deliberately published in test code, so **anyone can manufacture a mathematically valid fixture signature**. This MUST NOT be interpreted as any trusted directory, independent source, original document, real account link, or authorized human.

The synthetic payload must have the fixed fixture issuer/audience/key ID, six exact fields, canonical JSON, ordered unique known-account edges, valid numeric fixture timestamps and a fixed offline fixture clock. Unknown keys, duplicate JSON keys, malformed links, non-canonical serialization, wrong fixture context, time anomalies and invalid Ed25519 signatures are rejected. There is no untrusted key override or caller-supplied clock; there is no network, database, file I/O or runtime API route.

A positive crypto result is named `valid_signature_under_public_test_fixture_key`, explicitly not `trusted_identity_verified`. All outputs preserve `allow_write=false`, `allow_approval=false`, `allow_storage_binding_write=false`, zero database writes and absence of any operational trust, including current OIDC/RBAC, revocation, documentary custody or natural-person independence.

## Qualification

The CI gate requires exactly **100 PASS / 0 SKIP**: 64 correctly signed link graph configurations, 12 mutations, eight corrupted signature bytes, eight signed time-window cases and eight malformed signed links. Previous V111–V134 gates and all full-suite shards remain mandatory. No live keys, real attestations, OAuth tokens, Synology or rehearsal database are accessed.

PR #755 remains Draft; no merge, migration 0035 application to rehearsal, PostgreSQL grants, ledger writes, StorageBinding changes or deployment.
