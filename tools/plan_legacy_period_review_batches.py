"""Offline V40 manifest for complete, non-overlapping private human-review batching.

Prints only group counts, batch windows and hashes. Does not disclose IDs,
does not create decisions, connect to DB, or authorize historical data writes.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.private_historical_review_files import read_pinned_private
from tools.qualify_legacy_period_review_ledger import _require
from tools.legacy_period_qualification_scope import cached, remember
from tools.prepare_legacy_period_review_batch import MAX_BATCH, build_batch
from tools.triage_legacy_period_review_ledger import PRIORITY_ORDER
from tools.verify_legacy_period_private_review_queue import verify_queue


def plan_all_batches(source_report: dict, queue: dict, *, limit: int = MAX_BATCH,
                     expected_cases: int = 1424,
                     expected_segments: int = 1437) -> dict:
    _require(type(limit) is int and 1 <= limit <= MAX_BATCH,
             "BATCH_PLAN_INVALID_LIMIT")
    key = (limit, expected_cases, expected_segments)
    hit = cached("plan", source_report, queue, key)
    if hit is not None:
        return hit
    verification = verify_queue(source_report, queue,
                                expected_cases=expected_cases,
                                expected_segments=expected_segments)
    coverage: set[int] = set()
    manifest = []
    group_counts = Counter()
    segments = 0
    for group in PRIORITY_ORDER:
        size = verification["group_counts"][group]
        _require(type(size) is int and size >= 0, "BATCH_PLAN_GROUP_SIZE")
        for offset in range(0, size, limit):
            batch, receipt = build_batch(
                source_report, queue, group=group, limit=limit, offset=offset,
                expected_cases=expected_cases, expected_segments=expected_segments)
            ids = [r["legacy_inspection_id"] for r in batch["candidates"]]
            _require(len(ids) == len(set(ids)) and not coverage.intersection(ids),
                     "BATCH_PLAN_OVERLAP")
            coverage.update(ids)
            group_counts[group] += len(ids)
            segments += receipt["selected_source_segment_count"]
            manifest.append({
                "review_group": group,
                "offset": offset,
                "limit": limit,
                "selected_count": len(ids),
                "source_segment_count": receipt["selected_source_segment_count"],
                "batch_template_sha256": receipt["batch_sha256"],
                "human_reviews_completed": 0,
                "historical_writes_authorized": 0,
            })
    _require(len(coverage) == expected_cases, "BATCH_PLAN_COVERAGE")
    _require(segments == expected_segments, "BATCH_PLAN_SEGMENT_COUNT")
    _require(dict(group_counts) == {
        key: value for key, value in verification["group_counts"].items() if value},
        "BATCH_PLAN_GROUP_COVERAGE")
    return remember("plan", source_report, queue, key, {
        "status": "V40_COMPLETE_REVIEW_BATCH_PLAN_NOT_APPROVED",
        "source_queue_sha256": verification["queue_sha256"],
        "source_ledger_sha256": verification["source_ledger_sha256"],
        "planned_case_count": len(coverage),
        "planned_segment_count": segments,
        "planned_batch_count": len(manifest),
        "maximum_batch_size": limit,
        "group_counts": verification["group_counts"],
        "batch_windows": manifest,
        "human_reviews_completed": 0,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    })


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    p.add_argument("--limit", type=int, default=60)
    args = p.parse_args()
    try:
        source = json.loads(read_pinned_private(
            args.source_report, args.expected_report_sha256))
        queue = json.loads(read_pinned_private(
            args.private_queue, args.expected_queue_sha256))
        result = plan_all_batches(source, queue, limit=args.limit)
    except Exception as exc:
        code = str(exc)
        if isinstance(exc, ValueError) and code.startswith("BLOCKED=") and \
           code[8:].replace("_", "").isalnum():
            print(code)
        else:
            print("BLOCKED=COMPLETE_REVIEW_PLAN_FAILED")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
