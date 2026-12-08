"""Private, read-only V39 Case review batch for human source verification.

Produces a bounded worksheet, not a decision register, candidate migration,
or source approval. Queue itself is regenerated/verified against pinned V34.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.private_historical_review_files import read_pinned_private
from tools.qualify_legacy_period_review_ledger import _require
from tools.triage_legacy_period_review_ledger import PRIORITY_ORDER
from tools.verify_legacy_period_private_review_queue import verify_queue

MAX_BATCH = 60
CHECKLIST = (
    "Xác minh tài liệu nguồn gốc và phiên bản có thẩm quyền",
    "Đối chiếu ngày kiểm tra từng đợt với ngày biên bản",
    "Kiểm tra thay đổi sau import, chủ sở hữu Case/Outcome và lifecycle",
    "Xác nhận danh tính cơ sở và thứ tự ordinal trong nguồn",
    "Ghi nhận kết luận riêng; không sửa hồ sơ nguồn hoặc tự động cho phép ghi",
)


def build_batch(source_report: dict, private_queue: dict, *, group: str,
                limit: int, offset: int = 0,
                expected_cases: int = 1424, expected_segments: int = 1437
                ) -> tuple[dict, dict]:
    verified = verify_queue(source_report, private_queue,
                            expected_cases=expected_cases,
                            expected_segments=expected_segments)
    _require(group in PRIORITY_ORDER, "BATCH_UNKNOWN_GROUP")
    _require(type(limit) is int and 1 <= limit <= MAX_BATCH, "BATCH_LIMIT_INVALID")
    _require(type(offset) is int and offset >= 0, "BATCH_OFFSET_INVALID")
    rows = [r for r in private_queue["records"] if r["review_group"] == group]
    _require(offset < len(rows), "BATCH_OFFSET_OUT_OF_RANGE")
    selection = rows[offset:offset + limit]
    _require(bool(selection), "BATCH_EMPTY")
    candidates = []
    for row in selection:
        _require(row["migration_decision"] == "DO_NOT_MIGRATE"
                 and row["review_state"] == "PENDING_HUMAN_SOURCE_VERIFICATION"
                 and row["historical_write_authorized"] is False,
                 "BATCH_ALREADY_ADJUDICATED")
        candidates.append({
            "legacy_inspection_id": row["legacy_inspection_id"],
            "case_id": row["case_id"],
            "outcome_id": row["outcome_id"],
            "case_updated_at": row["case_updated_at"],
            "outcome_updated_at": row["outcome_updated_at"],
            "frozen_queue_row_sha256": sha256(canonical_bytes(row)).hexdigest(),
            "source_visits": row["source_visits"],
            "observed_scalar_before": row["observed_scalar_before"],
            "observed_minutes_before": row["observed_minutes_before"],
            "minutes_chronology_review": row["minutes_chronology_review"],
            "lifecycle_signals": row["lifecycle_signals"],
            "required_evidence_checklist": list(CHECKLIST),
            "source_document_reference": None,
            "reviewer": None,
            "reviewed_at": None,
            "review_notes": None,
            "review_state": "NOT_REVIEWED",
            "reviewer_conclusion": None,
            "migration_decision": "DO_NOT_MIGRATE",
            "historical_write_authorized": False,
        })
    packet = {
        "schema": "gxp-private-historical-period-review-batch/v1",
        "source_queue_sha256": verified["queue_sha256"],
        "source_ledger_sha256": verified["source_ledger_sha256"],
        "review_group": group,
        "offset": offset,
        "limit": limit,
        "total_in_group": len(rows),
        "remaining_after_selection": len(rows) - offset - len(selection),
        "reviewed_or_approved_automatically": False,
        "historical_writes_authorized": 0,
        "candidates": candidates,
    }
    summary = {
        "status": "V39_PRIVATE_REVIEW_BATCH_PREPARED_NOT_APPROVED",
        "source_queue_sha256": verified["queue_sha256"],
        "batch_sha256": sha256(canonical_bytes(packet)).hexdigest(),
        "review_group": group,
        "offset": offset,
        "selected_count": len(candidates),
        "selected_source_segment_count": sum(len(r["source_visits"]) for r in candidates),
        "total_in_group": len(rows),
        "remaining_after_selection": packet["remaining_after_selection"],
        "human_reviews_completed": 0,
        "database_mutated": False,
        "historical_writes_authorized": 0,
    }
    return packet, summary


def verify_batch(source_report: dict, queue: dict, packet: dict, *,
                 expected_cases: int = 1424, expected_segments: int = 1437) -> dict:
    _require(type(packet) is dict, "BATCH_INVALID")
    group = packet.get("review_group")
    limit = packet.get("limit")
    offset = packet.get("offset")
    # Recompute every byte of the expected immutable template, rather than
    # trusting embedded counts, Case IDs or self-reported queue digest.
    expected, summary = build_batch(
        source_report, queue, group=group, limit=limit, offset=offset,
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(canonical_bytes(expected) == canonical_bytes(packet),
             "BATCH_CONTENT_DRIFT")
    return {
        **summary,
        "status": "V39_PRIVATE_REVIEW_BATCH_VERIFIED_NO_WRITE",
        "batch_review_verification": "IMMUTABLE_TEMPLATE_ONLY",
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("prepare", "verify"), required=True)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    p.add_argument("--batch-file", type=Path, required=True)
    p.add_argument("--expected-batch-sha256")
    p.add_argument("--group", choices=PRIORITY_ORDER)
    p.add_argument("--limit", type=int, default=60)
    p.add_argument("--offset", type=int, default=0)
    args = p.parse_args()
    try:
        raw_source = read_pinned_private(
            args.source_report, args.expected_report_sha256)
        raw_queue = read_pinned_private(
            args.private_queue, args.expected_queue_sha256)
        source, queue = json.loads(raw_source), json.loads(raw_queue)
        if args.operation == "prepare":
            _require(args.group is not None, "BATCH_GROUP_REQUIRED")
            _require(args.expected_batch_sha256 is None, "BATCH_PREPARE_EXTRA_PIN")
            packet, summary = build_batch(
                source, queue, group=args.group, limit=args.limit, offset=args.offset)
            write_private_exclusive(args.batch_file, packet)
        else:
            _require(args.group is None and args.offset == 0 and args.limit == 60,
                     "BATCH_VERIFY_NO_SELECTION_FLAGS")
            _require(args.expected_batch_sha256 is not None,
                     "BATCH_EXPECTED_PIN_REQUIRED")
            raw_batch = read_pinned_private(
                args.batch_file, args.expected_batch_sha256)
            summary = verify_batch(source, queue, json.loads(raw_batch))
    except Exception as exc:
        code = str(exc)
        if isinstance(exc, ValueError) and code.startswith("BLOCKED=") and \
           code[8:].replace("_", "").isalnum():
            print(code)
        else:
            print("BLOCKED=PRIVATE_BATCH_REVIEW_FAILED")
        return 2
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
