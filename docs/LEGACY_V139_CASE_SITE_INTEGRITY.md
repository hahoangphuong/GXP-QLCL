# V139 — Case–Site ledger referential integrity

Baseline V138 ee6bf5a84f968b93a0cb8298910a0065b4913aae, run 48303807335 SUCCESS.

The independent Case and Site FKs permitted inconsistent pairs. Add a unique parent index on Case(id, site_id) and a composite restrictive FK from review(case_id, site_id). Preserve existing individual FKs. The unique index works on both PostgreSQL and SQLite without a parent table rebuild. Draft 0035 creates the index before child tables and removes it after the child tables during empty-only downgrade. The new FK intentionally prevents reparenting a Case while an immutable ledger review references its old Site; any future business correction requires explicitly approved design.

23 direct SQLite and metadata tests; existing five disposable PostgreSQL tests retained, with actual PostgreSQL mismatched pair/reparenting checks added to the integrity test. No live DB, permissions, approval, storage or migration execution authorized. No new revision. PR remains Draft. This does not establish source authenticity or grant ledger write authority.
