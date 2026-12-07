"""Offline evidence triage of 526 candidate periods; never a migration gate.

Breaks down current scalar shape to target manual confirmation effort.
Canonical owner snapshots are historical: all changes require fresh READ ONLY
owner requalification before business decision or any separate migration.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash
from tools.build_inspection_period_candidate_review import (
    PINNED_CANDIDATES, PINNED_SEGMENTS, PINNED_MANIFEST_SHA,
    PINNED_COHORT_SHA, _guard
)
from tools.verify_inspection_period_human_adjudications import _private
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError

PINNED_PRIVATE_REVIEW_SHA = (
    "6ea45fd588a884c3082c64e7c3053193602b4b97aaae4d6cf0ffc58f47cba4a7"
)

SHAPES = ("SCALAR_EXACT_SOURCE_INTERVAL", "SCALAR_SOURCE_START_ONLY",
          "SCALAR_BOTH_NULL", "MULTI_SCALAR_BOTH_NULL")


def analyze_candidate_shapes(packets, summary):
    _guard(type(packets) is dict and type(summary) is dict and
           packets.get("schema_version") ==
           "gxp-inspection-period-private-candidate-review/v1" and
           summary.get("schema_version") ==
           "gxp-inspection-period-candidate-review-summary/v1" and
           _hash(packets) == summary.get("private_review_sha256"),
           "SOURCE_INTEGRITY")
    _guard(packets.get("candidate_count") == PINNED_CANDIDATES and
           packets.get("expected_segments") == PINNED_SEGMENTS and
           packets.get("candidate_cohort_sha256") == PINNED_COHORT_SHA and
           packets.get("source_manifest_sha256") == PINNED_MANIFEST_SHA and
           packets.get("approval_state") == "NOT_APPROVED" and
           packets.get("write_authorized") is False and
           summary.get("approved_count") == 0 and
           summary.get("reviewed_count") == 0 and
           summary.get("business_approval_verified") is False and
           summary.get("write_authorized") is False and
           summary.get("migration_authorized") is False and
           summary.get("database_mutated") is False,
           "UNAUTHORIZED_OR_DRIFT")
    rows = packets.get("entries")
    _guard(type(rows) is list and len(rows) == PINNED_CANDIDATES,
           "POPULATION")
    identity = set()
    case_ids, outcome_ids = set(), set()
    by_shape = Counter()
    segments = 0
    for row in rows:
        _guard(type(row) is dict
               and row.get("migration_decision") == "PENDING_HUMAN_APPROVAL"
               and row.get("approval_granted") is False
               and row.get("auto_resolved") is False
               and row.get("review_state") == "UNREVIEWED"
               and row.get("reviewer_conclusion") is None
               and row.get("reviewer_evidence_reference") is None,
               "ROW_APPROVAL")
        ident, case, outcome = (
            row.get("legacy_inspection_id"), row.get("case_id"),
            row.get("outcome_id"))
        _guard(type(ident) is int and ident > 0 and ident not in identity and
               type(case) is str and bool(case) and case not in case_ids and
               type(outcome) is str and bool(outcome) and
               outcome not in outcome_ids, "OWNER")
        identity.add(ident); case_ids.add(case); outcome_ids.add(outcome)
        visits = row.get("source_visits")
        status = row.get("planner_status")
        expected_count = (1 if status == "CANDIDATE_SINGLE_SOURCE_VERIFIED"
                          else 2 if status == "CANDIDATE_MULTI_SOURCE_VERIFIED"
                          else None)
        _guard(type(visits) is list and expected_count is not None
               and len(visits) == expected_count,
               "VISIT_COUNT")
        previous_end = None
        for idx, visit in enumerate(visits, 1):
            _guard(type(visit) is dict and visit.get("ordinal") == idx,
                   "VISIT_ORDINAL")
            try:
                start = date.fromisoformat(visit["started_on"])
                end = date.fromisoformat(visit["ended_on"])
            except (TypeError, ValueError, KeyError):
                raise DossierIntegrityError(
                    "BLOCKED=PERIOD_CANDIDATE_TRIAGE_DATE") from None
            _guard(start <= end and
                   (previous_end is None or previous_end < start),
                   "VISIT_INTERVAL")
            previous_end = end
        segments += len(visits)
        first = visits[0]
        observed_start, observed_end = (
            row.get("observed_scalar_start"),
            row.get("observed_scalar_end"))
        if expected_count == 2:
            _guard(observed_start is None and observed_end is None,
                   "MULTI_SCALAR")
            shape = "MULTI_SCALAR_BOTH_NULL"
        elif (observed_start == first["started_on"] and
              observed_end == first["ended_on"]):
            shape = "SCALAR_EXACT_SOURCE_INTERVAL"
        elif (observed_start == first["started_on"] and
              observed_end is None):
            shape = "SCALAR_SOURCE_START_ONLY"
        elif observed_start is None and observed_end is None:
            shape = "SCALAR_BOTH_NULL"
        else:
            raise DossierIntegrityError(
                "BLOCKED=PERIOD_CANDIDATE_TRIAGE_SCALAR_MISMATCH")
        by_shape[shape] += 1
    _guard(segments == PINNED_SEGMENTS and sum(by_shape.values()) ==
           PINNED_CANDIDATES, "SEGMENT_ACCOUNTING")
    _guard(sum(by_shape[k] for k in SHAPES[:3]) ==
           summary.get("status_counts", {}).get(
               "CANDIDATE_SINGLE_SOURCE_VERIFIED") and
           by_shape["MULTI_SCALAR_BOTH_NULL"] ==
           summary.get("status_counts", {}).get(
               "CANDIDATE_MULTI_SOURCE_VERIFIED"),
           "STATUS_ACCOUNTING")
    return {
        "schema_version": "gxp-inspection-period-candidate-owner-shape-triage/v1",
        "private_review_sha256": _hash(packets),
        "candidate_cohort_sha256": PINNED_COHORT_SHA,
        "candidate_count": len(rows),
        "source_segment_count": segments,
        "candidate_scalar_shapes": {name: by_shape.get(name, 0)
                                    for name in SHAPES},
        "owner_freshness_verified": False,
        "business_documents_reviewed": False,
        "business_approval_verified": False,
        "migration_authorized": False,
        "database_mutated": False,
    }


def run(packets_path, summary_path):
    for path in (packets_path, summary_path):
        _private(path)
    packets = json.loads(packets_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    _guard(_hash(packets) == PINNED_PRIVATE_REVIEW_SHA,
           "PINNED_PRIVATE_REVIEW_DRIFT")
    return analyze_candidate_shapes(packets, summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-candidates", type=Path, required=True)
    p.add_argument("--candidate-summary", type=Path, required=True)
    args = p.parse_args()
    try:
        result = run(args.private_candidates, args.candidate_summary)
    except Exception as ex:
        if isinstance(ex, DossierIntegrityError) and str(ex).startswith("BLOCKED="):
            print(str(ex), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_CANDIDATE_TRIAGE_FAILED:" +
                  type(ex).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
