# Batch XXXVIII — HTTP/ASGI actual-visit contract for frontend integration

**Source change committed; operator WSL QA pending.** Last independently
verified source is Batch XXXVII: **464 focused + 9 disposable PostgreSQL
tests PASS** at `f01937c60c25ee3cd01dc215e42c92a3f7ee0ad6`.
Subsequent commit `3b0c86b31497f384a3cad48e0d8d4820a877102a`
updated documentation only.

## What this batch adds

`tests/test_inspection_period_http_asgi_contract.py` invokes the
**actual FastAPI ASGI route** with the development-only
`AUTH_MODE=header_stub` authentication adapter. This is deliberately
**not** a substitute for Google OIDC, deployed Cloud Run, or browser UAT.
It uses a fresh synthetic local SQLite database and real ORM service,
request schema, RBAC, response schema, and HTTP commit boundary.

Actual endpoint: `PUT /cases/{case_id}/outcome/period-segments`,
with `expected_version`, `reason`, and an ordered `segments`
array of `{ordinal, started_on, ended_on}`.

The tests cover:

- Overlap on a common day, interval nesting and reverse visit order:
  **422** and no persisted Case/Outcome/Segment/audit mutation.
- Invalid date syntax: request schema returns **422** and does not
  enter the service writer.
- Invalid/gapped ordinals: **422** with no mutation.
- Valid two separate visits: **200**, exactly two ordered visits persisted,
  `inspection_period_state=KNOWN`, new Outcome version, scalar start and
  end are both **null**, exactly one audit.
- Repeat of the old `expected_version` after a successful write: **409**,
  no extra audit.
- Role `reader` lacks `inspection.edit`: **403**, no write.
- Unknown synthetic Case ID: **404**, no phantom Outcome/segment/audit.

The frontend PR #752 must use this same route/response contract for
actual edits, never populate missing canonical visits using historical
scalar values. The existing backend read/write authorization remains
authoritative. We did **not** modify frontend code (owned by Codex).

## Verification and release boundaries

Run the entire focused offline suite once with the exact committed SHA
and then the existing opt-in disposable PostgreSQL test suite once.
This is synthetic ASGI integration, **not** a live visual or Google
OIDC UAT. Do not claim UI UAT PASS without running the actual UI against
a controlled test backend with a valid authenticated test user.

The PostgreSQL tests already qualify real transaction/audit behavior,
but they do not by themselves confirm that UI PR #752 and API agree.
After QA passes, browser integration UAT should cover selected Case,
read-only unknown historical period state, valid/invalid new actual
visits, reload and visible audit evidence. Use fresh synthetic Cases
only, with explicit test authorization.

**No historical backfill:** 526 candidate Cases / 532 historical visits
remain unapproved; 1,007 historical source rows remain blocked.
No mutation of rehearsal or production, no migration or deployment,
no merge. PR #754 remains Draft.
