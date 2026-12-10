# V102 — source-pinned bounded Synology metadata probe for 144 urgent legacy Cases

## Earlier qualified evidence

V101 VM PASS for source snapshot SHA256 `b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296`: among 892 conflicting inspection dates, **0** have directly linked `storage_binding`, `document` or `storage_resolution_log` metadata on the Case. This does **not** prove the source documents missing from Synology. V99 priorities are P1=38 (no recorded inspection decision), P2=106 (other scalar mismatch with decision) and P3=748 (end-as-start with decision).

## Critical safety distinction

**Never invoke `StorageBindingLookupService.get_inspection_folder` or `StorageBindingService.resolve_inspection_folder` in this read-only campaign.** Those production paths can persist `storage_binding` and `storage_resolution_log` and are not suitable for the no-write audit requirement.

The exact identity predicate from `backend/app/storage/types.py:matches_inspection_identity` (both literal `(ID-site)` and `(inspection_code)` tokens) is reused, but directory enumeration is performed separately through bounded, read-only SMB `scandir`, with **no SQL or NAS mutation**. The adapter must be `synology_smb` and runtime environment must supply an inspection UNC root; otherwise the tool FAILS CLOSED without silently switching to another storage backend.

## Source/owner qualification

`tools/audit_legacy_storage_candidates_v102_readonly.py` requires the exact V101 frozen 1,496 Case source. In a repeatable-read PostgreSQL **READ ONLY** transaction on exactly `gxp_legacy_rehearsal` and the known Alembic revision, it selects all 1,496 Cases, verifies unique legacy ID, preserved 0 period segments, reclassifies V93 discrepancies and V99 review priority, and requires exact partition **772+120 mismatches, 38 P1, 106 P2, 748 P3**. It exports none of the Case IDs, physical Site IDs or source values.

Exactly the **144 P1/P2** Cases are eligible. Never probe the other 748 P3. Physical identity is taken from `case.site_id -> site.legacy_site_id`, not inferred from a similarly named other company Site. Inspection folder code comes from `case.legacy_inspection_code`. Folder years come only from the frozen source `inspected_at` visit start/end and `submitted_at` registration date. If exact site/code/year evidence is incomplete, classify the Case as `INSUFFICIENT_SOURCE_IDENTITY`, do not guess or probe another Site. Never use date derived from BBKT as a storage-search year.

## Bounded SMB metadata inventory

The tool caches a single nonrecursive listing of each distinct, source-selected year; **maximum 40 year roots**, **maximum 3,000 direct entries per year**. Each uniquely matched directory gets at most **120 immediate-child entries**, never descending into nested folders. Any exceeded budget FAILS CLOSED rather than truncating an apparently complete result. At most 144 Case identities are inspected.

The output includes only grouped status counts and aggregate direct-child file kinds (PDF, WORD, SHEET, IMAGE, OTHER_FILE, subdirectories), plus enumeration counts. No path, filename, case/source ID, UNC root, SMB server, credential, audit payload, source date or document content is printed. No `read_stream`, `checksum`, write call or database persistence.

Status meanings:
- `ONE_FOLDER_DIRECT_METADATA_OBSERVED` — exactly one directory with both approved tokens was listed; immediate children counted (not verified as genuine documents).
- `ONE_FOLDER_ALREADY_INSPECTED_SAME_IDENTITY` — more than one Case had same exact folder identity, but enumeration was deduplicated.
- `MULTIPLE_EXACT_IDENTITY_FOLDERS_REVIEW` — ambiguous candidates; no individual folder selected.
- `NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF` — negative only within the scanned source-year roots; cannot prove the file absent elsewhere.
- `YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE`, `FOLDER_CHILD_METADATA_UNAVAILABLE`, `INSUFFICIENT_SOURCE_IDENTITY` — unknown/inaccessible; cannot be treated as missing documents.

A runtime failure, or unsupported storage adapter, is a **BLOCKED qualification**, not 0 matching folders. No auto retry with unbounded filesystem scan.

## Verification and ownership

CI tests use a completely fake SMB listing and synthetic 1,496-row cohort, including negative controls for count drift, duplicate directory identities, year/child listing budgets, inaccessible roots, no source identity, and no-write output. Runtime qualification must run at an exact candidate SHA and frozen snapshot hash; report only aggregated JSON. If the VM does not have an approved and reachable direct SMB adapter, report that capability gap instead of mounting storage, changing VM configuration or deploying. No historical data corrections, no `storage_binding` writes, no file copying, no merge and no production deploy.

The result can help prioritize manually authenticated PDF / signed-minute evidence, but cannot authorize migration. PR #755 remains Draft.


## V102 runtime quoting repair — 09 December 2026

The original V102 probe had a private, second dotenv parser that stripped the
outer pair of quotes without interpreting literal escaping. The database audit
owner already used the repository canonical `tools.env_utils.parse_env_file`
parser, so storage and database values could be interpreted differently.
This mismatch is fixed at the V102 storage adapter boundary; it does **not**
alter the production runtime environment or storage provider.

The read-only probe now accepts only the canonical dotenv contract (Python
literal strings for balanced quoted values; raw unquoted values preserved).
It does not source `runtime.env`, run a shell, call `eval`, interpolate a
credential, or print parser exceptions containing raw values. Dangling storage
quotes, invalid quoted literals, missing/unreadable configuration, unsupported
adapter, invalid UNC and out-of-range numeric SMB settings fail closed with
bounded reason codes. An omitted SMB connection timeout defaults to 8 seconds
in this audit only; configured timeouts must be 1–15 seconds. The external
qualification wrapper still requires a process-level timeout.

Do not classify the actual VM root cause from the previous
`BLOCKED=V102_RUNTIME_ENV_QUOTING` alone: this repair is verified using
synthetic inputs, but the private file must be rechecked on the VM without
printing it. An inaccessible root is UNKNOWN, never proof of missing documents.
All 144 P1/P2 cases remain the only permitted cohort, and a successful
metadata probe does not validate a document signature or historical date.

## Follow-up: observed VM quoting classification (2026-12-09)

The operator's **structure-only** audit identified line 26 `SMB_PASSWORD` as
starting with an unmatched single quote. Its value was never displayed, sent
or changed. This does **not** prove a malformed runtime password: the
repository-wide `tools.env_utils._decode_env_value` treats an unmatched
leading quote as **literal raw text**, and the V102-specific preflight
incorrectly rejected it before delegating to the canonical parser.

The V102 owner now exempts **only `SMB_PASSWORD`** from the redundant
preflight quote-pair check and delegates the original full value to
`parse_env_file` unchanged. No general shell sourcing, shell expansion,
password normalization, or runtime environment edit is introduced. Any
balanced but invalid Python quoted literal remains blocked and its diagnostic
redacted. All other storage configuration keys retain preflight quotation
checks. Synthetic regression covers unmatched initial apostrophe/double
quote, equal signs, whitespace, shell metacharacters and backslashes as raw
password data. VM and Synology qualification must be re-run; the earlier
quoting block does not itself prove authentication will succeed.

## Follow-up: actual VM UNC preflight mismatch (2026-12-09)

The next operator structure-only diagnostic confirmed three configured roots are
UNC-prefixed and `STORAGE_CLASS=synology_smb`, while the V102-only validator
reported `INSPECTION_ROOT_NOT_UNC`. This means its stricter combination of
component checks and a global forward-slash ban rejected the configuration;
it does **not** independently identify the exact interior character nor prove
that any remote share is reachable.

The production SMB adapter in `backend/app/storage/smb.py` requires a
double-backslash prefix and at least server/share components, but does not
ban `/` within further configured subfolder text. V102 now mirrors the
adapter's host/share preflight rather than replacing or rewriting the runtime
path. It does not silently switch to a local filesystem, bridge adapter or
different configured root. Synthetic positive and negative UNC tests cover
mixed separators and missing host/share. Actual SMB operations may still
fail safely and must be reported as an unresolved storage capability.

## Follow-up: audit-only SMB numeric configuration budget

A subsequent VM qualification advanced past quoting and UNC gates and stopped at
`BLOCKED=V102_SMB_NUMERIC_CONFIG`. The former combined error did not
identify whether `SMB_PORT` was invalid or the production connection timeout
exceeded V102's 15-second limit. In particular,
`backend/app/storage/factory.py` allows a 60-second default.

V102 now validates the configured port independently (1–65535) and requires
the configured timeout to be a well-formed positive integer no greater than
86400 seconds. The effective value **inside the read-only audit process only**
is `min(configured_timeout, 8)` seconds. The configuration file is never
modified, and there is no attempt to change the operational storage runtime.
Invalid numeric values fail closed with `SMB_PORT_INVALID` or
`SMB_TIMEOUT_INVALID`. The qualification wrapper retains an independent
whole-process timeout. No source or historical storage data is changed.

## V102 V93 classifier SQL-owner projection fix

The read-only VM qualification reached `BLOCKED=V102_V93_BASELINE`
after the configuration preflights passed. Code review found that V102's
rehearsal Case+Site+Outcome query selected the outcome's scalar dates
but **omitted `o.id AS outcome_id`**. The shared
`classify_v92_visit_recovery_barrier` deliberately returns
`OWNER_MISSING_PROTECT` when `owner["outcome_id"]` is absent, causing
`classify_v93_scalar_mismatch` to return `None` on all those records
and the frozen 772+120 baseline check to fail. This is a **read-only SQL
projection bug**, not evidence of deleted historical outcomes.

V102 now selects `o.id AS outcome_id` explicitly and requires that
column to be present in each row before V93/V99 classification. Synthetic
fixtures supply owner identity as V93 requires and test that omitting the
column fails closed with `OUTCOME_PROJECTION`. The frozen source SHA,
1,496-row population, exact V93 and V99 expected counts, bounded 144-case
P1/P2 storage scope, DB revision gate and read-only transaction remain
unchanged. No historical Case, Outcome, Decision, storage binding or NAS
document is updated. VM qualification still must validate the fix.
