"""Build a private, immutable Case-level human review queue from a V35 ledger.

This tool is OFFLINE and does not adjudicate or permit import/reconciliation.
Private data must remain on the operator's VM. Stdout contains counts/hashes.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

from tools.qualify_legacy_period_review_ledger import _require
from tools.triage_legacy_period_review_ledger import GROUPS, PRIORITY_ORDER, build_triage


def canonical_bytes(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def review_queue(report: dict, *, expected_cases: int = 1424,
                 expected_segments: int = 1437) -> tuple[dict, dict]:
    triage = build_triage(report, expected_cases=expected_cases,
                          expected_segments=expected_segments)
    source = report["comparison"]["source_visit_case_review_ledger"]["records"]
    rank = {name: i + 1 for i, name in enumerate(PRIORITY_ORDER)}
    records = []
    for row in source:
        group = GROUPS[row["source_visit_stratum"]]
        _require(row["historical_write_authorized"] is False,
                 "CASE_REVIEW_WRITE_AUTHORIZATION")
        _require(not row["persisted_visits"], "CASE_REVIEW_PERSISTED_VISITS")
        _require(bool(row["case_id"]) and bool(row["outcome_id"]) and
                 bool(row["outcome_updated_at"]), "CASE_REVIEW_OWNER_INCOMPLETE")
        records.append({
            "legacy_inspection_id": row["legacy_inspection_id"],
            "legacy_site_id": row["legacy_site_id"],
            "case_id": row["case_id"],
            "case_updated_at": row["case_updated_at"],
            "outcome_id": row["outcome_id"],
            "outcome_updated_at": row["outcome_updated_at"],
            "source_visits": row["source_visits"],
            "observed_scalar_before": row["scalar_before"],
            "observed_minutes_before": row["source_minutes_before"],
            "source_minutes_target_relation": row["source_minutes_target_relation"],
            "source_minutes_inspected_alias": row["source_minutes_inspected_alias"],
            "minutes_chronology_review": row["minutes_chronology_review"],
            "lifecycle_freshness": row["lifecycle_freshness"],
            "lifecycle_signals": row["lifecycle_signals"],
            "review_group": group,
            "priority": rank[group],
            "review_state": "PENDING_HUMAN_SOURCE_VERIFICATION",
            "reviewer_conclusion": None,
            "source_document_verified": False,
            "historical_writer_attributed": False,
            "migration_decision": "DO_NOT_MIGRATE",
            "historical_write_authorized": False,
        })
    records.sort(key=lambda x: (x["priority"], x["legacy_inspection_id"]))
    _require(len(records) == expected_cases, "CASE_REVIEW_COUNT_DRIFT")
    _require(sum(len(r["source_visits"]) for r in records) == expected_segments,
             "CASE_REVIEW_SEGMENT_DRIFT")
    expected_group_counts = {
        name: triage["groups"][name]["case_count"] for name in PRIORITY_ORDER
    }
    _require(dict(Counter(r["review_group"] for r in records)) ==
             {k: v for k, v in expected_group_counts.items() if v},
             "CASE_REVIEW_GROUP_COUNT_DRIFT")
    queue = {
        "schema": "gxp-private-historical-period-human-review/v1",
        "source_ledger_sha256": triage["ledger_sha256"],
        "source_snapshot_sha256": triage["source_sha256"],
        "database": "gxp_legacy_rehearsal",
        "source_authorized": False,
        "historical_writes_authorized": 0,
        "no_auto_adjudication": True,
        "records": records,
    }
    queue_hash = sha256(canonical_bytes(queue)).hexdigest()
    summary = {
        "status": "V36_PRIVATE_REVIEW_QUEUE_PREPARED_NOT_APPROVED",
        "queue_sha256": queue_hash,
        "ledger_sha256": triage["ledger_sha256"],
        "case_count": len(records),
        "source_segment_count": expected_segments,
        "group_counts": expected_group_counts,
        "human_reviews_completed": 0,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    }
    return queue, summary


def write_private_exclusive(output: Path, payload: dict) -> None:
    """No overwrite, no symlink following, no inherited read access."""
    _require(output.parent.is_dir(), "PRIVATE_OUTPUT_PARENT_MISSING")
    _require(not output.is_symlink(), "PRIVATE_OUTPUT_SYMLINK")
    _require(output.parent.stat().st_mode & 0o077 == 0,
             "PRIVATE_OUTPUT_DIRECTORY_PERMISSIONS")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(output, flags, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(canonical_bytes(payload) + b"\n")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--expected-input-sha256", required=True)
    p.add_argument("--private-output", type=Path, required=True)
    args = p.parse_args()
    try:
        raw = args.input.read_bytes()
        _require(len(args.expected_input_sha256) == 64 and
                 sha256(raw).hexdigest() == args.expected_input_sha256.lower(),
                 "PRIVATE_REPORT_SHA_DRIFT")
        queue, summary = review_queue(json.loads(raw))
        write_private_exclusive(args.private_output, queue)
    except Exception as exc:
        code = str(exc)
        if isinstance(exc, ValueError) and code.startswith("BLOCKED=") and \
           code[8:].replace("_", "").isalnum():
            print(code)
        else:
            print("BLOCKED=CASE_REVIEW_PREPARATION_FAILED")
        return 2
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
