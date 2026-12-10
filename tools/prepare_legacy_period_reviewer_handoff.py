"""V49 private, source-pinned reviewer handoff for the V48 fully registered campaign.

Creates a non-adjudicating workload index. The reviewer must open the pinned
V39 packet and V41 register independently, inspect actual primary evidence,
and use V41/V42 to record conclusions. No SQL, owner assignment, source
approval, or campaign-head publication.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.manage_legacy_period_review_campaign import _name, _sha, verify_campaign
from tools.manage_legacy_period_human_review_register import validate_register
from tools.plan_legacy_period_review_batches import plan_all_batches
from tools.private_historical_review_files import read_pinned_private
from tools.publish_legacy_period_campaign_head import (
    HEAD_SCHEMA, HEAD_NAME, _load_head,
)
from tools.qualify_legacy_period_review_ledger import _require
from tools.triage_legacy_period_review_ledger import PRIORITY_ORDER
from tools.verify_legacy_period_campaign_chain import verify_campaign_chain
from tools.private_historical_review_files import _private_dir
import os

SCHEMA = "gxp-private-historical-period-review-handoff/v1"
FIELDS = frozenset({
    "schema", "source_queue_sha256", "source_ledger_sha256",
    "current_head_filename", "current_head_file_sha256",
    "source_chain_sha256", "windows", "human_reviews_completed",
    "reviewer_conclusions_generated", "historical_writes_authorized",
    "migration_authorized",
})
WINDOW_FIELDS = frozenset({
    "priority", "review_group", "offset", "limit", "case_count",
    "source_segment_count", "reviewed_case_count", "pending_case_count",
    "batch_filename", "batch_file_sha256",
    "register_filename", "register_file_sha256",
})


def build_handoff(source: dict, queue: dict, chain: dict, head: dict,
                  loader, *, expected_cases: int = 1424,
                  expected_segments: int = 1437) -> tuple[dict, dict]:
    """Prove provenance and return canonical reviewer workload references."""
    proof = verify_campaign_chain(
        source, queue, chain, loader,
        expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(type(head) is dict and
             head.get("schema") == HEAD_SCHEMA and
             head.get("campaign_filename") == proof["final_campaign_filename"] and
             head.get("campaign_file_sha256") ==
             proof["final_campaign_file_sha256"],
             "V49_CHAIN_HEAD_MISMATCH")
    plan = plan_all_batches(
        source, queue, expected_cases=expected_cases,
        expected_segments=expected_segments)
    campaign = loader(head["campaign_filename"],
                      head["campaign_file_sha256"])
    aggregate = verify_campaign(
        source, queue, campaign, loader,
        expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(aggregate["registered_batch_count"] ==
             plan["planned_batch_count"] and
             aggregate["registered_case_count"] ==
             plan["planned_case_count"],
             "V49_CAMPAIGN_NOT_FULLY_REGISTERED")
    mapped = {
        (item["review_group"], item["offset"]): item
        for item in campaign["batch_entries"]
    }
    order = {name: i for i, name in enumerate(PRIORITY_ORDER)}
    windows = []
    completed = 0
    for window in plan["batch_windows"]:
        key = (window["review_group"], window["offset"])
        _require(key in mapped, "V49_MISSING_WINDOW")
        item = mapped[key]
        for field in ("batch_filename", "register_filename"):
            _require(_name(item[field]) and _sha(item[field.replace(
                "_filename", "_file_sha256")]), "V49_INVALID_REFERENCE")
        batch = loader(item["batch_filename"], item["batch_file_sha256"])
        register = loader(item["register_filename"],
                          item["register_file_sha256"])
        result = validate_register(
            source, queue, batch, register,
            expected_cases=expected_cases, expected_segments=expected_segments)
        count = len(batch["candidates"])
        _require(count == window["selected_count"] and
                 sum(len(row["source_visits"]) for row in batch["candidates"]) ==
                 window["source_segment_count"] and
                 result["reviewed_case_count"] <= count,
                 "V49_WINDOW_COVERAGE_DRIFT")
        completed += result["reviewed_case_count"]
        windows.append({
            "priority": order[key[0]] + 1,
            "review_group": key[0],
            "offset": key[1],
            "limit": item["limit"],
            "case_count": count,
            "source_segment_count": window["source_segment_count"],
            "reviewed_case_count": result["reviewed_case_count"],
            "pending_case_count": count - result["reviewed_case_count"],
            "batch_filename": item["batch_filename"],
            "batch_file_sha256": item["batch_file_sha256"],
            "register_filename": item["register_filename"],
            "register_file_sha256": item["register_file_sha256"],
        })
    windows.sort(key=lambda x: (x["priority"], x["offset"]))
    _require(completed == aggregate["reviewed_case_count"],
             "V49_REVIEW_COUNTS_DRIFT")
    handoff = {
        "schema": SCHEMA,
        "source_queue_sha256": plan["source_queue_sha256"],
        "source_ledger_sha256": plan["source_ledger_sha256"],
        "current_head_filename": head["campaign_filename"],
        "current_head_file_sha256": head["campaign_file_sha256"],
        "source_chain_sha256": proof["chain_sha256"],
        "windows": windows,
        "human_reviews_completed": completed,
        "reviewer_conclusions_generated": False,
        "historical_writes_authorized": 0,
        "migration_authorized": False,
    }
    receipt = {
        "status": "V49_REVIEW_HANDOFF_VERIFIED_NOT_ADJUDICATED",
        "handoff_sha256": sha256(canonical_bytes(handoff)).hexdigest(),
        "registered_batch_count": len(windows),
        "registered_case_count": sum(x["case_count"] for x in windows),
        "source_segment_count": sum(x["source_segment_count"] for x in windows),
        "reviewed_case_count": completed,
        "pending_review_case_count": sum(x["pending_case_count"] for x in windows),
        "priority_group_counts": {
            group: sum(1 for w in windows if w["review_group"] == group)
            for group in PRIORITY_ORDER
        },
        "current_head_file_sha256": head["campaign_file_sha256"],
        "reviewer_conclusions_generated": False,
        "historical_writes_authorized": 0,
        "migration_authorized": False,
        "database_mutated": False,
    }
    return handoff, receipt


def verify_handoff(source: dict, queue: dict, chain: dict, head: dict,
                   handoff: dict, loader, *, expected_cases: int = 1424,
                   expected_segments: int = 1437) -> dict:
    _require(type(handoff) is dict and set(handoff) == FIELDS and
             type(handoff.get("windows")) is list and
             all(type(w) is dict and set(w) == WINDOW_FIELDS
                 for w in handoff["windows"]),
             "V49_HANDOFF_SCHEMA")
    expected, receipt = build_handoff(
        source, queue, chain, head, loader,
        expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(canonical_bytes(expected) == canonical_bytes(handoff),
             "V49_HANDOFF_CONTENT_DRIFT")
    return receipt


def _load(root: Path, filename: str, file_sha: str) -> dict:
    _require(_name(filename) and _sha(file_sha), "V49_PRIVATE_FILE_REFERENCE")
    return json.loads(read_pinned_private(root / filename, file_sha))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", choices=("plan", "write", "verify"),
                        required=True)
    parser.add_argument("--private-dir", type=Path, required=True)
    parser.add_argument("--source-report", type=Path, required=True)
    parser.add_argument("--expected-report-sha256", required=True)
    parser.add_argument("--private-queue", type=Path, required=True)
    parser.add_argument("--expected-queue-sha256", required=True)
    parser.add_argument("--chain-filename", required=True)
    parser.add_argument("--chain-file-sha256", required=True)
    parser.add_argument("--handoff-filename")
    parser.add_argument("--handoff-file-sha256")
    args = parser.parse_args()
    try:
        root = args.private_dir
        _require(args.source_report.parent == root and
                 args.private_queue.parent == root and
                 _name(args.chain_filename) and
                 _sha(args.chain_file_sha256), "V49_INPUT_REFERENCES")
        if args.operation == "plan":
            _require(args.handoff_filename is None and
                     args.handoff_file_sha256 is None, "V49_PLAN_ARGUMENTS")
        elif args.operation == "write":
            _require(_name(args.handoff_filename) and
                     args.handoff_file_sha256 is None, "V49_WRITE_ARGUMENTS")
        else:
            _require(_name(args.handoff_filename) and
                     _sha(args.handoff_file_sha256), "V49_VERIFY_ARGUMENTS")
        fd = _private_dir(root)
        try:
            head = _load_head(fd)
        finally:
            os.close(fd)
        _require(head is not None, "V49_CURRENT_HEAD_MISSING")
        source = json.loads(read_pinned_private(
            args.source_report, args.expected_report_sha256))
        queue = json.loads(read_pinned_private(
            args.private_queue, args.expected_queue_sha256))
        chain = _load(root, args.chain_filename, args.chain_file_sha256)

        from tools.legacy_period_qualification_scope import qualification_scope
        with qualification_scope(source, queue):
            handoff, receipt = build_handoff(
                source, queue, chain, head,
                lambda name, digest: _load(root, name, digest))
        # The current head may have advanced while the read-only proof ran.
        fd = _private_dir(root)
        try:
            _require(_load_head(fd) == head, "V49_STALE_CURRENT_HEAD")
        finally:
            os.close(fd)
        if args.operation == "write":
            # Exclusive new file; never overwrite an existing handoff.
            write_private_exclusive(root / args.handoff_filename, handoff)
            receipt["handoff_file_sha256"] = sha256(
                canonical_bytes(handoff) + b"\n").hexdigest()
        elif args.operation == "verify":
            existing = _load(root, args.handoff_filename,
                             args.handoff_file_sha256)
            _require(canonical_bytes(existing) == canonical_bytes(handoff),
                     "V49_HANDOFF_CONTENT_DRIFT")
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:
        code = str(exc)
        if isinstance(exc, ValueError) and code.startswith("BLOCKED=") and (
                code[8:].replace("_", "").isalnum()):
            print(code)
        else:
            print("BLOCKED=V49_REVIEW_HANDOFF_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
