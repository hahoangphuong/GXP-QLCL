"""V42 independent private predecessor/successor human review integrity gate.

Every existing human conclusion must remain byte-identical in a successor.
No SQL, no migration approval and no changes to any Case or source snapshot.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_human_review_register import validate_register
from tools.private_historical_review_files import read_pinned_private
from tools.qualify_legacy_period_review_ledger import _require


def verify_successor(source: dict, queue: dict, batch: dict,
                     predecessor: dict, successor: dict, *,
                     expected_cases: int = 1424,
                     expected_segments: int = 1437) -> dict:
    prev = validate_register(source, queue, batch, predecessor,
                             expected_cases=expected_cases,
                             expected_segments=expected_segments)
    next_ = validate_register(source, queue, batch, successor,
                              expected_cases=expected_cases,
                              expected_segments=expected_segments)
    _require(predecessor["schema"] == successor["schema"] and
             predecessor["source_batch_sha256"] == successor["source_batch_sha256"]
             and predecessor["source_queue_sha256"] == successor["source_queue_sha256"],
             "SUCCESSOR_SOURCE_DRIFT")
    originals = {x["legacy_inspection_id"]: x for x in predecessor["entries"]}
    successor_by_id = {x["legacy_inspection_id"]: x for x in successor["entries"]}
    _require(all(ident in successor_by_id and
                 canonical_bytes(value) == canonical_bytes(successor_by_id[ident])
                 for ident, value in originals.items()),
             "SUCCESSOR_PRIOR_REVIEW_CHANGED")
    additions = len(successor_by_id) - len(originals)
    _require(additions > 0, "SUCCESSOR_NO_NEW_REVIEW")
    _require(next_["reviewed_case_count"] ==
             prev["reviewed_case_count"] + additions, "SUCCESSOR_COUNT_DRIFT")
    return {
        "status": "V42_PRIVATE_REVIEW_SUCCESSOR_VERIFIED_NO_WRITE",
        "source_batch_sha256": prev["source_batch_sha256"],
        "predecessor_register_sha256": prev["register_sha256"],
        "successor_register_sha256": next_["register_sha256"],
        "previous_reviewed_case_count": prev["reviewed_case_count"],
        "newly_recorded_count": additions,
        "successor_reviewed_case_count": next_["reviewed_case_count"],
        "remaining_unreviewed_count": next_["remaining_unreviewed_count"],
        "historical_writes_authorized": 0,
        "migration_authorized": False,
        "database_mutated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-report", required=True, type=Path)
    parser.add_argument("--expected-report-sha256", required=True)
    parser.add_argument("--private-queue", required=True, type=Path)
    parser.add_argument("--expected-queue-sha256", required=True)
    parser.add_argument("--private-batch", required=True, type=Path)
    parser.add_argument("--expected-batch-sha256", required=True)
    parser.add_argument("--predecessor", required=True, type=Path)
    parser.add_argument("--expected-predecessor-sha256", required=True)
    parser.add_argument("--successor", required=True, type=Path)
    parser.add_argument("--expected-successor-sha256", required=True)
    args = parser.parse_args()
    try:
        def read_pinned(path, digest):
            return json.loads(read_pinned_private(path, digest))
        source = read_pinned(args.source_report, args.expected_report_sha256)
        queue = read_pinned(args.private_queue, args.expected_queue_sha256)
        batch = read_pinned(args.private_batch, args.expected_batch_sha256)
        predecessor = read_pinned(args.predecessor, args.expected_predecessor_sha256)
        successor = read_pinned(args.successor, args.expected_successor_sha256)
        result = verify_successor(source, queue, batch, predecessor, successor)
    except Exception as exc:
        error = str(exc)
        if isinstance(exc, ValueError) and error.startswith("BLOCKED=") and \
           error[8:].replace("_", "").isalnum():
            print(error)
        else:
            print("BLOCKED=REVIEW_SUCCESSOR_INTEGRITY_FAILED")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
