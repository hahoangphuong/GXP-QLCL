"""V53 convert a human-completed V52 intake into V41 additions, offline only.

All findings, reviewer identity, dates, rationale and document references must
be entered by an actual reviewer in a new private, pinned completed-intake file.
This tool never fills blanks, invents evidence or publishes campaign metadata.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import os
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.manage_legacy_period_human_review_register import (
    append_successor,
)
from tools.manage_legacy_period_review_campaign import _name, _sha
from tools.prepare_legacy_period_evidence_intake import verify_intake
from tools.prepare_legacy_period_pending_worklist import _load, verify_pending_worklist
from tools.legacy_period_qualification_scope import qualification_scope
from tools.private_historical_review_files import _private_dir
from tools.publish_legacy_period_campaign_head import (
    LOCK_NAME, _load_head, _regular_owned_private,
)
from tools.qualify_legacy_period_review_ledger import _require

REVIEW_FIELDS = frozenset({
    "reviewer_reference", "reviewed_on", "conclusion", "rationale", "evidence",
    "evidence_ownership_confirmed", "minutes_date_checked_separately",
})
OWNER_FIELDS = (
    "legacy_inspection_id", "case_id", "outcome_id", "case_updated_at",
    "outcome_updated_at", "frozen_queue_row_sha256",
    "source_visits_count", "required_evidence_checklist",
    "migration_decision", "historical_write_authorized",
)


def prepare_additions(source: dict, queue: dict, batch: dict, register: dict,
                      worklist: dict, raw_worklist_sha: str,
                      blank_intake: dict, completed: dict, *,
                      expected_cases: int = 1424,
                      expected_segments: int = 1437) -> tuple[dict, dict]:
    """Refuse changed owners, incomplete evidence and unreviewed impersonation."""
    verify_intake(worklist, raw_worklist_sha, blank_intake)
    _require(type(completed) is dict and
             set(completed) == set(blank_intake) and
             type(completed.get("cases")) is list and
             len(completed["cases"]) == len(blank_intake["cases"]),
             "V53_COMPLETED_INTAKE_SCHEMA")
    _require(all(completed[k] == v for k, v in blank_intake.items()
                 if k != "cases"), "V53_COMPLETED_INTAKE_HEADER_DRIFT")
    _require(batch["review_group"] == worklist["review_group"] and
             batch["offset"] == worklist["offset"],
             "V53_BATCH_WINDOW_DRIFT")
    # Batch and register's raw-file hashes are checked by CLI; canonical
    # source identities must also match every private worklist row.
    by_id = {x["legacy_inspection_id"]: x for x in batch["candidates"]}
    _require(len(by_id) == len(batch["candidates"]) and
             len(worklist["pending"]) == len(blank_intake["cases"]),
             "V53_BATCH_WORKLIST_COVERAGE")
    rows = []
    for blank, supplied in zip(blank_intake["cases"], completed["cases"]):
        _require(type(supplied) is dict and set(supplied) == set(blank) and
                 all(supplied[key] == blank[key] for key in OWNER_FIELDS),
                 "V53_CASE_OWNER_OR_SOURCE_DRIFT")
        ident = blank["legacy_inspection_id"]
        _require(ident in by_id and
                 all(blank[k] == by_id[ident][k] for k in (
                     "legacy_inspection_id", "case_id", "outcome_id",
                     "case_updated_at", "outcome_updated_at",
                     "frozen_queue_row_sha256")),
                 "V53_CASE_NOT_IN_PINNED_BATCH")
        _require(blank["source_visits_count"] ==
                 len(by_id[ident]["source_visits"]), "V53_VISIT_COUNT_DRIFT")
        if supplied == blank:
            continue
        _require(supplied["evidence_ownership_confirmed"] is True and
                 supplied["minutes_date_checked_separately"] is True,
                 "V53_REVIEWER_ATTESTATIONS_REQUIRED")
        _require(supplied["reviewer_reference"] is not None and
                 supplied["reviewed_on"] is not None and
                 supplied["conclusion"] is not None and
                 supplied["rationale"] is not None and
                 type(supplied["evidence"]) is list and
                 bool(supplied["evidence"]), "V53_PARTIAL_REVIEW_NOT_ACCEPTED")
        if supplied["conclusion"] in {
                "SOURCE_VISITS_SUPPORTED", "CURRENT_SCALAR_SUPPORTED"}:
            # Different evidence type labels on the same physical record
            # are not independent documentary corroboration.
            references = {
                str(x["reference"]).strip().casefold()
                for x in supplied["evidence"] if type(x) is dict
                and type(x.get("reference")) is str
            }
            _require(len(references) >= 2,
                     "V53_POSITIVE_NEEDS_DISTINCT_DOCUMENT_REFERENCES")
        rows.append({
            **{k: supplied[k] for k in (
                "legacy_inspection_id", "case_id", "outcome_id",
                "case_updated_at", "outcome_updated_at",
                "frozen_queue_row_sha256")},
            **{k: supplied[k] for k in (
                "reviewer_reference", "reviewed_on", "conclusion",
                "rationale", "evidence")},
            "migration_decision": "DO_NOT_MIGRATE",
            "historical_write_authorized": False,
        })
    _require(1 <= len(rows) <= len(blank_intake["cases"]),
             "V53_NO_COMPLETED_HUMAN_REVIEWS")
    additions = {
        "schema": "gxp-private-historical-period-review-additions/v1",
        "source_batch_sha256": sha256(canonical_bytes(batch)).hexdigest(),
        "entries": sorted(rows, key=lambda row: row["legacy_inspection_id"]),
    }
    _, proof = append_successor(
        source, queue, batch, register, additions,
        expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(proof["newly_recorded_count"] == len(rows) and
             proof["migration_authorized"] is False and
             proof["historical_writes_authorized"] == 0,
             "V53_ADDITIONS_VALIDATION_DRIFT")
    return additions, {
        "status": "V53_HUMAN_INTAKE_VALIDATED_NOT_PUBLISHED",
        "additions_sha256": sha256(canonical_bytes(additions)).hexdigest(),
        "new_human_review_count": len(rows),
        "pending_review_count": len(blank_intake["cases"]) - len(rows),
        "preceding_review_count": len(register["entries"]),
        "resulting_review_count": proof["reviewed_case_count"],
        "human_conclusions_generated": False,
        "head_published": False,
        "migration_authorized": False,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    }


@contextmanager
def pinned_campaign_head(root: Path, expected_sha: str):
    """Share V45/V50 exclusive head lock across V53 validation AND output.

    Without this lock a V50 publisher could advance the head after V53's
    stale check but before V53 writes a genuine-looking V41 additions file.
    Only cooperating campaign publishers are covered by the lock.
    """
    _require(_sha(expected_sha), "V53_INVALID_HEAD_PIN")
    fd = _private_dir(root)
    lock_fd = None
    try:
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        lock_fd = os.open(LOCK_NAME, flags, 0o600, dir_fd=fd)
        _regular_owned_private(lock_fd)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            head = _load_head(fd)
            _require(head is not None and
                     head["campaign_file_sha256"] == expected_sha,
                     "V53_STALE_CURRENT_HEAD")
            yield head
            _require(_load_head(fd) == head, "V53_STALE_CURRENT_HEAD")
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        os.close(fd)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("verify-only", "write"), required=True)
    p.add_argument("--private-dir", required=True, type=Path)
    p.add_argument("--expected-head-sha256", required=True)
    for key in ("source-report", "private-queue", "chain", "handoff",
                "batch", "register", "worklist", "blank-intake",
                "completed-intake"):
        p.add_argument("--" + key + "-filename", required=True)
        p.add_argument("--" + key + "-file-sha256", required=True)
    p.add_argument("--expected-worklist-canonical-sha256", required=True)
    p.add_argument("--output-filename")
    args = p.parse_args()
    try:
        root = args.private_dir
        _require(_sha(args.expected_head_sha256) and
                 _sha(args.expected_worklist_canonical_sha256) and
                 ((args.operation == "verify-only" and
                   args.output_filename is None) or
                  (args.operation == "write" and _name(args.output_filename))),
                 "V53_ARGUMENTS_INVALID")
        with pinned_campaign_head(root, args.expected_head_sha256) as head:
            refs = {}
            for key in ("source_report", "private_queue", "chain", "handoff",
                        "batch", "register", "worklist", "blank_intake",
                        "completed_intake"):
                name = getattr(args, key + "_filename")
                digest = getattr(args, key + "_file_sha256")
                _require(_name(name) and _sha(digest), "V53_FILE_REFERENCE")
                refs[key] = _load(root, name, digest)
            worklist = refs["worklist"]
            _require(sha256(canonical_bytes(worklist)).hexdigest() ==
                     args.expected_worklist_canonical_sha256,
                     "V53_WORKLIST_CANONICAL_PIN_DRIFT")
            with qualification_scope(refs["source_report"], refs["private_queue"]):
                verify_pending_worklist(
                    refs["source_report"], refs["private_queue"], refs["chain"],
                    head, refs["handoff"], worklist,
                    lambda name, digest: _load(root, name, digest))
            _require(worklist.get("current_head_file_sha256") ==
                     args.expected_head_sha256 and
                     worklist.get("batch_file_sha256") ==
                     args.batch_file_sha256 and
                     worklist.get("register_file_sha256") ==
                     args.register_file_sha256,
                     "V53_WORKLIST_REFERENCE_DRIFT")
            additions, receipt = prepare_additions(
                refs["source_report"], refs["private_queue"], refs["batch"],
                refs["register"], worklist, args.worklist_file_sha256,
                refs["blank_intake"], refs["completed_intake"])
            # The V45/V50 publisher cannot advance this head between
            # validation, immutable additions creation and final check.
            if args.operation == "write":
                write_private_exclusive(root / args.output_filename, additions)
                receipt["additions_file_sha256"] = sha256(
                    canonical_bytes(additions) + b"\\n").hexdigest()
        print(json.dumps(receipt, sort_keys=True, ensure_ascii=False))
        return 0
    except Exception as exc:
        reason = str(exc)
        if (isinstance(exc, ValueError) and reason.startswith("BLOCKED=") and
                reason[8:].replace("_", "").isalnum()):
            print(reason)
        else:
            print("BLOCKED=V53_HUMAN_INTAKE_VALIDATION_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
