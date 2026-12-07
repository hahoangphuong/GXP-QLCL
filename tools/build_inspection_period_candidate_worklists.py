"""Offline, private evidence-review queues for all 526 candidate inspections.

Review queues organize existing source facts; they NEVER decide dates,
authorize migrations, contact the database, or create human conclusions.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash, _exclusive_private_output
from tools.build_inspection_period_candidate_review import (
    PINNED_CANDIDATES, PINNED_SEGMENTS, PINNED_COHORT_SHA,
    PINNED_MANIFEST_SHA, _guard,
)
from tools.analyze_inspection_period_candidate_shapes import (
    PINNED_PRIVATE_REVIEW_SHA, SHAPES, analyze_candidate_shapes,
)
from tools.verify_inspection_period_human_adjudications import _private
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError

PINNED_SHAPE_COUNTS = {
    "SCALAR_EXACT_SOURCE_INTERVAL": 269,
    "SCALAR_SOURCE_START_ONLY": 250,
    "SCALAR_BOTH_NULL": 1,
    "MULTI_SCALAR_BOTH_NULL": 6,
}
NEEDS_EVIDENCE = {
    "SCALAR_EXACT_SOURCE_INTERVAL": (
        "Confirm both matching scalar dates against original signed minutes",
        "Confirm Case/Site/Outcome and any later amendment",
    ),
    "SCALAR_SOURCE_START_ONLY": (
        "Confirm the actual last inspection day from original signed minutes",
        "Distinguish visit end from minutes signature/issuance date",
        "Confirm Case/Site/Outcome and any later amendment",
    ),
    "SCALAR_BOTH_NULL": (
        "Confirm the complete source visit interval against primary documents",
        "Confirm why both canonical scalar dates are absent",
        "Confirm Case/Site/Outcome and any later amendment",
    ),
    "MULTI_SCALAR_BOTH_NULL": (
        "Confirm each distinct site visit and its start/end independently",
        "Check no overlapping visits and no single envelope is substituted",
        "Confirm both scalar-null state and Case/Site/Outcome lineage",
    ),
}


def _shape(row):
    visits = row["source_visits"]
    first = visits[0]
    start, end = row["observed_scalar_start"], row["observed_scalar_end"]
    if len(visits) == 2:
        return "MULTI_SCALAR_BOTH_NULL"
    if (start, end) == (first["started_on"], first["ended_on"]):
        return "SCALAR_EXACT_SOURCE_INTERVAL"
    if start == first["started_on"] and end is None:
        return "SCALAR_SOURCE_START_ONLY"
    if start is None and end is None:
        return "SCALAR_BOTH_NULL"
    raise DossierIntegrityError("BLOCKED=PERIOD_CANDIDATE_QUEUE_INVALID_SCALAR")


def build_queues(packet, packet_summary):
    triage = analyze_candidate_shapes(packet, packet_summary)
    _guard(_hash(packet) == PINNED_PRIVATE_REVIEW_SHA and
           triage["candidate_count"] == PINNED_CANDIDATES and
           triage["source_segment_count"] == PINNED_SEGMENTS and
           triage["candidate_scalar_shapes"] == PINNED_SHAPE_COUNTS and
           triage["business_approval_verified"] is False and
           triage["migration_authorized"] is False,
           "PINNED_COHORT")
    queues = {shape: [] for shape in SHAPES}
    seen_ids, seen_case, seen_outcome = set(), set(), set()
    for row in packet["entries"]:
        ident, case, outcome = (row["legacy_inspection_id"],
                                row["case_id"], row["outcome_id"])
        _guard(ident not in seen_ids and case not in seen_case and
               outcome not in seen_outcome, "IDENTITY_COLLISION")
        seen_ids.add(ident); seen_case.add(case); seen_outcome.add(outcome)
        shape = _shape(row)
        queues[shape].append({
            "legacy_inspection_id": ident,
            "case_id": case,
            "outcome_id": outcome,
            "planner_status": row["planner_status"],
            "source_visits": row["source_visits"],
            "observed_scalar_start": row["observed_scalar_start"],
            "observed_scalar_end": row["observed_scalar_end"],
            "observed_period_state": row["observed_period_state"],
            "review_requirements": list(NEEDS_EVIDENCE[shape]),
            "reviewer_evidence": None,
            "reviewer_conclusion": None,
            "review_state": "UNREVIEWED",
            "business_approval_verified": False,
            "migration_authorized": False,
        })
    result = {}
    total = 0
    all_segments = 0
    for shape in SHAPES:
        entries = sorted(queues[shape], key=lambda x: x["legacy_inspection_id"])
        _guard(len(entries) == PINNED_SHAPE_COUNTS[shape], "GROUP_ACCOUNTING")
        total += len(entries)
        all_segments += sum(len(e["source_visits"]) for e in entries)
        result[shape] = {
            "schema_version": "gxp-inspection-period-private-candidate-worklist/v1",
            "source_private_candidate_sha256": PINNED_PRIVATE_REVIEW_SHA,
            "candidate_cohort_sha256": PINNED_COHORT_SHA,
            "group": shape,
            "case_count": len(entries),
            "review_state": "UNREVIEWED",
            "business_approval_verified": False,
            "migration_authorized": False,
            "database_mutated": False,
            "entries": entries,
        }
    _guard(total == PINNED_CANDIDATES and all_segments == PINNED_SEGMENTS
           and seen_ids == {x["legacy_inspection_id"] for x in packet["entries"]},
           "TOTAL_ACCOUNTING")
    receipt = {
        "schema_version": "gxp-inspection-period-candidate-worklists-receipt/v1",
        "source_manifest_sha256": PINNED_MANIFEST_SHA,
        "candidate_cohort_sha256": PINNED_COHORT_SHA,
        "private_candidate_sha256": PINNED_PRIVATE_REVIEW_SHA,
        "group_case_counts": dict(PINNED_SHAPE_COUNTS),
        "group_private_sha256": {key: _hash(result[key]) for key in SHAPES},
        "candidate_count": total,
        "segment_count": all_segments,
        "reviewed_count": 0,
        "approved_count": 0,
        "business_approval_verified": False,
        "migration_authorized": False,
        "database_mutated": False,
    }
    return result, receipt


def create_queues(packet_path, packet_summary_path, output_dir):
    _private(packet_path)
    _private(packet_summary_path)
    _guard(output_dir.is_dir() and not output_dir.is_symlink() and
           (output_dir.stat().st_mode & 0o777) == 0o700 and
           output_dir.resolve() == packet_path.parent.resolve() ==
           packet_summary_path.parent.resolve(), "PRIVATE_DIRECTORY")
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    packet_summary = json.loads(packet_summary_path.read_text(encoding="utf-8"))
    _guard(_hash(packet) == PINNED_PRIVATE_REVIEW_SHA,
           "PINNED_PRIVATE_SOURCE")
    queues, receipt = build_queues(packet, packet_summary)
    targets = [
        output_dir / ("candidate-worklist-" + shape.lower().replace("_", "-") + ".json")
        for shape in SHAPES
    ] + [output_dir / "candidate-worklists-receipt.json"]
    _guard(len(set(targets)) == len(targets) and all(
        not p.exists() and not p.is_symlink() for p in targets),
        "OUTPUT_ALREADY_EXISTS")
    created = []
    try:
        for shape, path in zip(SHAPES, targets):
            _exclusive_private_output(path, queues[shape])
            created.append(path)
        _exclusive_private_output(targets[-1], receipt)
        created.append(targets[-1])
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-candidates", type=Path, required=True)
    p.add_argument("--candidate-summary", type=Path, required=True)
    p.add_argument("--private-output-dir", type=Path, required=True)
    a = p.parse_args()
    try:
        result = create_queues(a.private_candidates, a.candidate_summary,
                               a.private_output_dir)
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_CANDIDATE_QUEUES_FAILED:" +
                  type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
