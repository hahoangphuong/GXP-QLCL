"""Verify an immutable private V36 Case review queue against its pinned V34 report.

No database connection, no writer, no approval. Only digests and counts on stdout.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import stat

from tools.build_legacy_period_private_review_queue import canonical_bytes, review_queue
from tools.qualify_legacy_period_review_ledger import _require


def verify_queue(source_report: dict, private_queue: dict,
                 *, expected_cases: int = 1424,
                 expected_segments: int = 1437) -> dict:
    expected, summary = review_queue(
        source_report, expected_cases=expected_cases,
        expected_segments=expected_segments,
    )
    _require(canonical_bytes(expected) == canonical_bytes(private_queue),
             "PRIVATE_QUEUE_CONTENT_DRIFT")
    _require(private_queue.get("historical_writes_authorized") == 0,
             "PRIVATE_QUEUE_WRITE_AUTHORIZATION")
    _require(private_queue.get("source_authorized") is False,
             "PRIVATE_QUEUE_SOURCE_AUTHORIZATION")
    _require(private_queue.get("no_auto_adjudication") is True,
             "PRIVATE_QUEUE_AUTO_ADJUDICATION")
    return {
        "status": "V37_PRIVATE_REVIEW_QUEUE_VERIFIED_NO_WRITE",
        "queue_sha256": summary["queue_sha256"],
        "source_ledger_sha256": summary["ledger_sha256"],
        "case_count": summary["case_count"],
        "source_segment_count": summary["source_segment_count"],
        "group_counts": summary["group_counts"],
        "historical_writes_authorized": 0,
        "database_mutated": False,
        "review_approval_inferred": False,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    args = p.parse_args()
    try:
        _require(not args.private_queue.is_symlink(), "PRIVATE_QUEUE_SYMLINK")
        _require(stat.S_IMODE(args.private_queue.stat().st_mode) == 0o600,
                 "PRIVATE_QUEUE_PERMISSIONS")
        source_raw = args.source_report.read_bytes()
        queue_raw = args.private_queue.read_bytes()
        _require(sha256(source_raw).hexdigest() == args.expected_report_sha256.lower()
                 and len(args.expected_report_sha256) == 64,
                 "SOURCE_REPORT_SHA_DRIFT")
        _require(sha256(queue_raw).hexdigest() == args.expected_queue_sha256.lower()
                 and len(args.expected_queue_sha256) == 64,
                 "PRIVATE_QUEUE_FILE_SHA_DRIFT")
        output = verify_queue(json.loads(source_raw), json.loads(queue_raw))
    except Exception as exc:
        message = str(exc)
        if isinstance(exc, ValueError) and message.startswith("BLOCKED=") and \
           message[8:].replace("_", "").isalnum():
            print(message)
        else:
            print("BLOCKED=PRIVATE_QUEUE_VERIFICATION_FAILED")
        return 2
    print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
