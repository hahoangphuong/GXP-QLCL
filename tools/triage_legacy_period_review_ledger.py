"""Aggregate-only triage of a PRIVATE, previously qualified period ledger.

This is a review prioritizer, not a correction plan. Never emits UUIDs,
dates or per-case records to stdout; never connects to DB or writes owners.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from tools.qualify_legacy_period_review_ledger import qualify, _require

GROUPS = {
    "MULTIVISIT_REQUIRES_SEQUENCE_REVIEW": "REVIEW_MULTIVISIT_SEQUENCE",
    "SCALAR_PERIOD_EXACT_SEGMENT_MISSING": "REVIEW_SEGMENTS_ONLY",
    "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING": "REVIEW_SCALAR_AND_SEGMENTS",
}
PRIORITY_ORDER = (
    "REVIEW_MULTIVISIT_SEQUENCE",
    "REVIEW_SCALAR_AND_SEGMENTS",
    "REVIEW_SEGMENTS_ONLY",
)


def build_triage(report: dict, *, expected_cases: int = 1424,
                 expected_segments: int = 1437) -> dict:
    qualified = qualify(report, expected_cases=expected_cases,
                        expected_segments=expected_segments)
    records = report["comparison"]["source_visit_case_review_ledger"]["records"]
    groups = Counter()
    segment_counts = Counter()
    minutes_alias = defaultdict(Counter)
    chronology = defaultdict(Counter)
    lifecycle_signals = defaultdict(Counter)
    for record in records:
        _require(record["admission_review_status"] ==
                 "SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED",
                 "TRIAGE_ADMISSION_DRIFT")
        _require(not record["persisted_visits"], "TRIAGE_PERSISTED_CHILD")
        _require(record["lifecycle_freshness"] ==
                 "LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED", "TRIAGE_FRESHNESS_DRIFT")
        _require(record["historical_write_authorized"] is False,
                 "TRIAGE_WRITE_AUTHORIZATION")
        stratum = record["source_visit_stratum"]
        _require(stratum in GROUPS, "TRIAGE_UNCLASSIFIED_STRATUM")
        group = GROUPS[stratum]
        visits = record["source_visits"]
        if group == "REVIEW_MULTIVISIT_SEQUENCE":
            _require(len(visits) > 1, "TRIAGE_MULTIVISIT_SHAPE")
        else:
            _require(len(visits) == 1, "TRIAGE_SINGLE_VISIT_SHAPE")
        groups[group] += 1
        segment_counts[group] += len(visits)
        minutes_alias[group][record["source_minutes_inspected_alias"]] += 1
        chronology[group][record["minutes_chronology_review"]] += 1
        for signal in record["lifecycle_signals"]:
            lifecycle_signals[group][signal] += 1
    _require(sum(groups.values()) == expected_cases, "TRIAGE_CASE_COUNT")
    _require(sum(segment_counts.values()) == expected_segments,
             "TRIAGE_SEGMENT_COUNT")
    return {
        "status": "HISTORICAL_PERIOD_REVIEW_TRIAGE_ONLY",
        "ledger_sha256": qualified["ledger_sha256"],
        "source_sha256": qualified["source_sha256"],
        "database": qualified["database"],
        "review_case_count": expected_cases,
        "source_segment_count": expected_segments,
        "groups": {
            key: {
                "case_count": groups[key],
                "source_segment_count": segment_counts[key],
                "minutes_inspected_alias_counts": dict(sorted(minutes_alias[key].items())),
                "minutes_chronology_counts": dict(sorted(chronology[key].items())),
                "lifecycle_signal_counts": dict(sorted(lifecycle_signals[key].items())),
            } for key in PRIORITY_ORDER
        },
        "interpretation": (
            "Review priority is not a repair or source approval. "
            "Case-specific historic writer attribution remains unproven."
        ),
        "historical_writes_authorized": 0,
        "database_mutated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--expected-input-sha256", required=True)
    args = parser.parse_args()
    try:
        raw = args.input.read_bytes()
        _require(len(args.expected_input_sha256) == 64 and
                 sha256(raw).hexdigest() == args.expected_input_sha256.lower(),
                 "PRIVATE_REPORT_SHA_DRIFT")
        result = build_triage(json.loads(raw))
    except Exception as exc:
        message = str(exc)
        if isinstance(exc, ValueError) and message.startswith("BLOCKED=") and \
           message[8:].replace("_", "").isalnum():
            print(message)
        else:
            print("BLOCKED=TRIAGE_QUALIFICATION_FAILED")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
