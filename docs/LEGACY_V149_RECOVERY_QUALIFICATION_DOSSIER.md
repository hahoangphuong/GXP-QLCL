# V149 — Recovery Qualification Dossier (private, review-only)

## Evidence basis

V145 has 1,533 source IDs, 1,496 source Case–Site joins, 37 absent Cases, no stored inspection-period child segments. The privately qualified V147 Decision Pack SHA256 is \`50332eb084ce80195ba0471edb85a14fb452727dd453135d053176e02db019ab\`; V148 has the source-owner barrier matrix with 752 Cases containing canonical values that must not be overwritten and all 1,496 Cases requiring review. This is an evaluation of **current source vs current rehearsal**; the precise source version deployed during the original legacy import has not been proved. AuditEvent coverage does not prove absence of historical modifications.

## Scope and requirements

The offline V149 builder requires **both** the exact V147 Decision Pack and a V148 report whose contents recompute identically from V147. The V149 output is a new mode-0600 **private** dossier, one Case entry per legacy inspection identity. No row-level source, Site identity, Case UUID, or inferred replacement value goes to Git. Output stdout includes aggregate field-review totals only.

For each non-parity field there are individually closed evidence placeholders: immutable source at original import, VBA owner binding and exact source row, complete post-import field-level edits, actual Case/Site/child identity, present owner version and preimage, signed field-specific human adjudication, durable rollback and independent after-state verification. Visit-related fields require exact segment order and non-enclosing-multivisit evidence. All 37 source-only IDs have a separate Case–Site admission dossier, not permission to manufacture a Case. Source-target parity fields remain no-action observations, **not** proof of Case certification or full visit parity.

No user-supplied approval is inferred; this candidate intentionally has no path to turn evidence placeholders into write authorization. A future approved recovery requires a different separately reviewed implementation and operator explicit per-field decision. The V149 private output is a review task artifact, not a migration specification, not a backup, and not proof that the missing requirements can be satisfied.

## Exact VM invocation

Run \`python -m tools.build_v149_recovery_qualification_dossier --private-v147-pack /PRIVATE/V147/decision-pack.json --private-v148-admission /PRIVATE/V148/admission-barriers.json --private-output /PRIVATE/NEW/v149-dossier.json\` with the source version in a detached/temp checkout, owner \`gxp\`, and private mode-0700 output directory. The tool never opens a database connection. Never check in, paste, or upload the row-level output.
