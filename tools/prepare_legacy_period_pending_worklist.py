"""V51 per-window private pending-review worksheet, never a conclusion register.

An operator can assign actual source-document research using this output.
No reviewer, document reference, finding or conclusion is synthesized. Output
contains private Case identifiers and must never be printed to stdout.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import os

from tools.build_legacy_period_private_review_queue import canonical_bytes, write_private_exclusive
from tools.legacy_period_qualification_scope import qualification_scope
from tools.manage_legacy_period_review_campaign import _name, _sha
from tools.prepare_legacy_period_reviewer_handoff import verify_handoff, _load
from tools.private_historical_review_files import _private_dir, read_pinned_private
from tools.publish_legacy_period_campaign_head import _load_head
from tools.qualify_legacy_period_review_ledger import _require

SCHEMA = "gxp-private-historical-period-review-worklist/v1"
FIELDS = frozenset({"schema", "source_handoff_sha256",
    "current_head_file_sha256", "review_group", "offset", "batch_file_sha256",
    "register_file_sha256", "pending", "reviewed_count",
    "conclusions_generated", "migration_authorized", "historical_writes_authorized"})
ITEM_FIELDS = frozenset({"legacy_inspection_id", "case_id", "outcome_id",
    "case_updated_at", "outcome_updated_at", "frozen_queue_row_sha256",
    "source_visits_count", "required_evidence_checklist", "evidence_collected",
    "reviewer_conclusion"})


def build_pending_worklist(source: dict, queue: dict, chain: dict, head: dict,
                           handoff: dict, loader, *, review_group: str,
                           offset: int, expected_cases: int = 1424,
                           expected_segments: int = 1437) -> tuple[dict, dict]:
    proof = verify_handoff(source, queue, chain, head, handoff, loader,
                           expected_cases=expected_cases,
                           expected_segments=expected_segments)
    _require(type(review_group) is str and type(offset) is int and offset >= 0,
             "V51_WINDOW_SELECTION")
    windows = [w for w in handoff["windows"] if
               w["review_group"] == review_group and w["offset"] == offset]
    _require(len(windows) == 1, "V51_WINDOW_NOT_REGISTERED")
    w = windows[0]
    batch = loader(w["batch_filename"], w["batch_file_sha256"])
    register = loader(w["register_filename"], w["register_file_sha256"])
    reviewed = {entry["legacy_inspection_id"] for entry in register["entries"]}
    pending = [{
        "legacy_inspection_id": candidate["legacy_inspection_id"],
        "case_id": candidate["case_id"],
        "outcome_id": candidate["outcome_id"],
        "case_updated_at": candidate["case_updated_at"],
        "outcome_updated_at": candidate["outcome_updated_at"],
        "frozen_queue_row_sha256": candidate["frozen_queue_row_sha256"],
        "source_visits_count": len(candidate["source_visits"]),
        "required_evidence_checklist": list(candidate["required_evidence_checklist"]),
        "evidence_collected": False,
        "reviewer_conclusion": None,
    } for candidate in batch["candidates"]
        if candidate["legacy_inspection_id"] not in reviewed]
    _require(len(pending) == w["pending_case_count"] and
             len(register["entries"]) == w["reviewed_case_count"] and
             len(pending) + len(reviewed) == w["case_count"],
             "V51_PENDING_COUNT_DRIFT")
    worklist = {
        "schema": SCHEMA,
        "source_handoff_sha256": sha256(canonical_bytes(handoff)).hexdigest(),
        "current_head_file_sha256": proof["current_head_file_sha256"],
        "review_group": review_group, "offset": offset,
        "batch_file_sha256": w["batch_file_sha256"],
        "register_file_sha256": w["register_file_sha256"],
        "pending": pending,
        "reviewed_count": len(reviewed),
        "conclusions_generated": False,
        "migration_authorized": False,
        "historical_writes_authorized": 0,
    }
    return worklist, {
        "status": "V51_PENDING_REVIEW_WORKLIST_PREPARED_NO_ADJUDICATION",
        "worklist_sha256": sha256(canonical_bytes(worklist)).hexdigest(),
        "pending_case_count": len(pending),
        "reviewed_case_count": len(reviewed),
        "source_segment_count": sum(x["source_visits_count"] for x in pending),
        "current_head_file_sha256": proof["current_head_file_sha256"],
        "conclusions_generated": False,
        "migration_authorized": False,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    }


def verify_pending_worklist(source: dict, queue: dict, chain: dict, head: dict,
                            handoff: dict, worklist: dict, loader, *,
                            expected_cases: int = 1424,
                            expected_segments: int = 1437) -> dict:
    _require(type(worklist) is dict and set(worklist) == FIELDS and
             type(worklist.get("pending")) is list and
             all(type(row) is dict and set(row) == ITEM_FIELDS
                 for row in worklist["pending"]),
             "V51_WORKLIST_SCHEMA")
    expected, receipt = build_pending_worklist(
        source, queue, chain, head, handoff, loader,
        review_group=worklist["review_group"], offset=worklist["offset"],
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(canonical_bytes(worklist) == canonical_bytes(expected),
             "V51_WORKLIST_CONTENT_DRIFT")
    return receipt


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("plan", "write", "verify"), required=True)
    p.add_argument("--private-dir", type=Path, required=True)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    for field in ("chain-filename", "chain-file-sha256",
                  "handoff-filename", "handoff-file-sha256",
                  "review-group"):
        p.add_argument("--" + field, required=True)
    p.add_argument("--offset", type=int, required=True)
    p.add_argument("--worklist-filename")
    p.add_argument("--worklist-file-sha256")
    args = p.parse_args()
    try:
        root = args.private_dir
        _require(args.source_report.parent == root and
                 args.private_queue.parent == root,
                 "V51_PRIVATE_INPUT_DIRECTORY")
        _require(_name(args.chain_filename) and _sha(args.chain_file_sha256) and
                 _name(args.handoff_filename) and _sha(args.handoff_file_sha256),
                 "V51_REFERENCE_PIN")
        if args.operation == "plan":
            _require(args.worklist_filename is None and
                     args.worklist_file_sha256 is None,
                     "V51_PLAN_ARGUMENTS")
        elif args.operation == "write":
            _require(_name(args.worklist_filename) and
                     args.worklist_file_sha256 is None,
                     "V51_WRITE_ARGUMENTS")
        else:
            _require(_name(args.worklist_filename) and
                     _sha(args.worklist_file_sha256), "V51_VERIFY_ARGUMENTS")
        fd = _private_dir(root)
        try:
            head = _load_head(fd)
        finally:
            os.close(fd)
        _require(head is not None, "V51_HEAD_MISSING")
        source = _load(root, args.source_report.name, args.expected_report_sha256)
        queue = _load(root, args.private_queue.name, args.expected_queue_sha256)
        chain = _load(root, args.chain_filename, args.chain_file_sha256)
        handoff = _load(root, args.handoff_filename, args.handoff_file_sha256)
        loader = lambda name, digest: _load(root, name, digest)
        with qualification_scope(source, queue):
            worklist, receipt = build_pending_worklist(
                source, queue, chain, head, handoff, loader,
                review_group=args.review_group, offset=args.offset)
        fd = _private_dir(root)
        try:
            _require(_load_head(fd) == head, "V51_STALE_CURRENT_HEAD")
            if args.operation == "write":
                # This is a private worklist only; no campaign head change.
                write_private_exclusive(root / args.worklist_filename, worklist)
                receipt["worklist_file_sha256"] = sha256(
                    canonical_bytes(worklist) + b"\n").hexdigest()
            elif args.operation == "verify":
                existing = _load(root, args.worklist_filename,
                                 args.worklist_file_sha256)
                _require(canonical_bytes(worklist) == canonical_bytes(existing),
                         "V51_WORKLIST_CONTENT_DRIFT")
        finally:
            os.close(fd)
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:
        message = str(exc)
        if (isinstance(exc, ValueError) and message.startswith("BLOCKED=") and
                message[8:].replace("_", "").isalnum()):
            print(message)
        else:
            print("BLOCKED=V51_WORKLIST_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
