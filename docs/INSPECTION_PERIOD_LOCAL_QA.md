# Local WSL QA while GitHub Actions compute quota is unavailable

**Scope:** inspection-period backend PR #754; the head of this no-PR QA branch
inherits the changes from that Draft PR. This path does not alter, bypass
or satisfy branch protection / GitHub required checks.

## Why this branch avoids GitHub Actions

At the time of authoring, `.github/workflows/ci.yml` triggers on pull requests
targeting main and pushes to main or an explicitly enumerated integration,
recovery or audit branch. `localqa-inspection-period-20261205` is none of these.
**Do not open a PR or push main** while intentionally avoiding GitHub-hosted
compute. GitHub configuration can change: inspect the workflow again if it does.

## WSL: run focused backend unit regression, untouched checkout

These commands copy source into a disposable local clone; **they do not change**
the developer's existing branch, commit, worktree or untracked files.
The clone is not a Git worktree.

```bash
set -Eeuo pipefail
umask 077
REPO="$HOME/GXP-QLCL"
cd "$REPO"
git fetch --no-tags origin refs/heads/localqa-inspection-period-20261205
TARGET="$(git rev-parse FETCH_HEAD)"
test "$(git rev-parse --verify "$TARGET^{commit}")" = "$TARGET"
TMP="$(mktemp -d "$HOME/gxp-inspection-qa.XXXXXXXX")"
trap 'rm -rf -- "$TMP"' EXIT
git clone --shared --quiet --no-checkout "$REPO" "$TMP"
git -C "$TMP" checkout --quiet --detach "$TARGET"
cd "$TMP"
GXP_QA_PYTHON="$REPO/.venv/bin/python" \
  bash tools/local_inspection_period_qa.sh focused "$TARGET"
```

If the local repository lives elsewhere, change `REPO`. If Python 3.12
is installed in another environment, point `GXP_QA_PYTHON` to that interpreter.
The runner **does not run pip install**, fetch dependencies, download snapshots,
or access any database. Prepare the pinned dependencies beforehand if needed.

A private receipt and full pytest log are stored outside the temporary clone at
`~/gxp-qa-receipts/inspection-period/<SHA>-focused-*/`.
The receipt binds the result to the exact commit SHA and the log's SHA-256,
but a user-supplied local receipt is **not** a signed CI attestation.
`postgres_integration_verified=false` and `source_snapshot_verified=false`
remain explicit in this focused result.

## Full suite requires a separately provisioned, disposable PostgreSQL

Do **not** run full suite against `gxp_legacy_rehearsal` or `gxp_qlcl`.
The runner refuses full suite unless:
- `GXP_QA_DISPOSABLE_POSTGRES=YES_DISPOSABLE_ONLY`;
- `DATABASE_URL` explicitly points to `localhost/gxp_qlcl_test`.

A database name string alone is not proof that the database is disposable.
An operator must independently create and own the isolated local PostgreSQL
instance, install its schema and manage its lifecycle. Some tests may
need extra isolated services and fixture environment variables. A passing
full local pytest run is **not** equivalent to GitHub CI's independent,
multi-job PostgreSQL, frontend, Chromium and artifact receipt gates.

## Source-verification hold

Do not run `materialize_approved_periods` from this branch on the rehearsal VM.
First locate the **previously audited** immutable Excel/VBA snapshot, validate
its SHA-256 and provenance, and run the read-only source plan. Source-verified
candidates are not an authorization to alter PostgreSQL.

Provenance gates:
- workbook SHA256: `c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d`
- snapshot SHA256: `234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666`

The original rehearsal census was 1,496 outcomes; 1,418 had scalar start dates;
zero canonical period segments. Source correspondence for those 1,418 records
has **not** been established by that census alone.

## Hold points

- PR #754: **Draft** until independently reviewed source evidence, full owner
  and PostgreSQL integration, exact-head required CI and UAT.
- PR #752: **Draft** until historical dates are safely materialized and verified
  through authenticated workspace readback.
- Local evidence may inform a developer decision but **must not** be used to
  impersonate a GitHub Action or disable required checks.
- No production cutover, unapproved migration or application restart.
