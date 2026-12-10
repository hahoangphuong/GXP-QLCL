# V148 — Admission barrier matrix (private, no writes)

Uses the **exact** privately generated V147 pack whose SHA256 is `50332eb084ce80195ba0471edb85a14fb452727dd453135d053176e02db019ab`. The generator does not query DB and does not make a recovery proposal. It outputs aggregate owner counts only, strictly marks all historical write gates CLOSED, and does not reproduce case IDs or source values on stdout. The field-level private V147 pack remains immutable.

Independent evidence required for a future separately authorized recovery: original immutable workbook version **at the time of import** and VBA field-owner binding; comprehensive per-field post-import write history (including non-ORM migrations); locked current Case/Site/child owner/version; signed field-specific human adjudication; transactional rollback, recovery and independent after-state verification. Neither an absent AuditEvent nor matching timestamp nor row_version proves a field unedited. Scalar-compatible cases (269+6) have zero ordered visit children. Source-only 37 require their own Case–Site admission.

Run only inside a private mode-0700 directory, with the exact SHA-pinned V147 Decision Pack. The output is a new 0600 aggregate JSON, not a migration or any source of write authorization. No SQL, migration, merge, deploy or active checkout modification.
