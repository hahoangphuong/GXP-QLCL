# V140 — Real PostgreSQL concurrency qualification

Baseline V139 83e244b6c5aa1a8780dcbae5bc0a4d6c7f59f1c9, run 48308588965, all ten jobs successful.

Fourteen actual PostgreSQL scenarios reuse the guarded disposable V112 random schema fixture. Twelve cross both operation orders (review insert versus Case site move), commit versus rollback of the first transaction, and three isolation levels. Two test duplicate Case/snapshot intake races. An independent observer checks pg_blocking_pids before releasing the first transaction; mere thread scheduling or timeout is not accepted as evidence. Final state must contain exactly the expected winner and no mismatched Case/Site ledger rows. FK violations or, at stronger isolation, serialization failure are valid rejection outcomes; lock timeout is not.

This adds qualification only, not a production writer, role grant, migration change, idempotency service or authorization. Tests write synthetic rows exclusively in the disposable CI schema. No operational DB/storage/ledger changes, merge or deploy. PR remains Draft.
