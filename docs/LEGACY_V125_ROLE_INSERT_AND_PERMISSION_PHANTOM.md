# V125 — Missing-grant insertion and catalogue phantom boundaries

## Qualification baseline

V124 candidate `c4def3f28e15e1e1f928d142dd4dfe0f9197854b` passed the specialist PostgreSQL CI job, with a recorded `7 passed` and `V122_DISPOSABLE_GRANT_LOCK=PASS` receipt (this gate was updated incrementally through V124). Frontend, hygiene, B6 PostgreSQL and cross-head also succeeded, but the overall run had not completed its backend shards at the time checked. **Do not treat unfinished or cancelled runs as release qualification.**

## V125 test additions

Two isolated PostgreSQL regression tests were added to `tests/test_legacy_reconciliation_v122_disposable_grant_lock_postgres.py`. Their DB writes are only synthetic fixture data in a random GitHub Actions schema:

1. **New membership after zero memberships.** The assessment locks the existing actor row with `FOR UPDATE`, returns no membership and `allow_write=false`. Another PostgreSQL session attempting `INSERT INTO app_user_role` referencing that actor through a foreign key receives bounded lock timeout SQLSTATE `55P03`. After the assessment ends, an insert succeeds and a new assessment observes a membership, **but still never authorizes a ledger write**. Synthetic membership is removed and restored locally.
2. **Absent permission-catalog phantom.** A previously absent `legacy_reconciliation.supervisory_approval` catalogue entry cannot be locked. A concurrent transaction may insert this new permission while the first assessment holds row locks on *existing* permissions, showing that locking existing rows is **not equivalent to serializable permission-catalog protection**. Subsequent assessment sees two known permission entries but no explicit supervisory grant and `allow_write=false`. The synthetic added catalog entry is removed.

The read-only assessment already publishes `catalog_insertion_gap_still_possible=true` to prevent overstating transaction safety. It never uses `AuthenticatedUser.permissions` or `role_codes` from the request as authoritative. V125 makes that limit executable: **no new or missing role, permission or grant becomes permission to write**.

## Gate and constraints

The CI PostgreSQL lock gate now requires exactly **nine tests PASS and zero SKIP** on the final candidate. All other V111–V124 and backend CI contracts remain in force.

This is not a migration, OIDC authorization adapter, trustworthy supervisor adjudication or event writer. No `GRANT` or `REVOKE` is issued on rehearsal, no historical Case/Site ownership changes, no StorageBinding or Synology activity, no merge and no deploy. PR #755 remains Draft and has no real PostgreSQL permission changes.
