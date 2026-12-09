# V130 — Complete synthetic identity-collision matrix

## Baseline V129 qualified

The exact V129 commit `6f777a58db5329c2c07116055eaf7350ba34077c` completed GitHub Actions run [48278987806](https://github.com/hahoangphuong/GXP-QLCL/actions/runs/48278987806) with all **10/10 jobs SUCCESS**, including the 86-scenario V129 four-role gate, three backend shards, aggregate backend, frontend, cross-head, isolated PostgreSQL and final rehearsal-candidate CI.

## Risk closed in testing (not in operational authorization)

V129 covered 64 triple assignments of submitter, reviewer, supervisor with the source verifier held fixed, six cross-role email alias collisions and a few malformed inputs. V130 adds the *complete Cartesian product* of all four claimed duty assignments, including the verifier: **4^4 = 256** scenarios. This tests direct self-review, reviewer as source verifier, supervisor as source verifier and all other alias configurations.

It also checks **18 single-axis collisions**: every pair of the four roles across canonical user ID, exact opaque external subject, and case-insensitive email. It deliberately keeps the other axes distinct to prevent a false sense of safety when two apparently unrelated accounts share just one identity attribute. Twelve malformed actor claims, including non-v4 UUID, invalid or overly long email/subject and non-boolean verified flags, must fail closed.

All 286 tests must return `allow_ledger_write=false`, `allow_approval=false`, and zero writes or raise a fail-closed validation exception. Four syntactically unique actors are only untrusted claims and never establish legal or technical independence, live RBAC, token provenance or documentary custody. **This module cannot prove that distinct user IDs belong to different natural persons or that the source verifier is truly independent.**

The new CI gate requires **286 PASS, 0 SKIP**, and prior 86-case V129 and 79-case V128 gates remain mandatory. No real identity provider, DB, source-system or HTTP requests are made in V130 tests.

Operational restrictions unchanged: PR #755 stays Draft, no merge/deploy, no Alembic 0035 migration on rehearsal, no `gxp_app` grants, no writer APIs, no historical ownership reconciliation, no StorageBinding or Synology access.
