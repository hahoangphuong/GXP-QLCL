"""Source- and owner-pinned offline review for 526 inspection-period candidates.

Candidate readiness is NOT evidence of approval. No SQL, IAP, migration
runner, authorisation, or canonical owner mutation is present here.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash, _exclusive_private_output
from tools.verify_inspection_period_decision_dossier import (
    DossierIntegrityError, verify_private_dossier,
)

PINNED_MANIFEST_SHA = "0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363"
PINNED_COHORT_SHA = "0dd0eef17b2359fc843778c96a85b8673b17f73dca7625b040eaf70ef81541f6"
PINNED_CANDIDATES = 526
PINNED_SEGMENTS = 532
PINNED_STATUS_COUNTS = {
    "CANDIDATE_SINGLE_SOURCE_VERIFIED": 520,
    "CANDIDATE_MULTI_SOURCE_VERIFIED": 6,
}

STATUSES = {
    "CANDIDATE_SINGLE_SOURCE_VERIFIED": 1,
    "CANDIDATE_MULTI_SOURCE_VERIFIED": 2,
}

def _guard(ok, code):
    if not ok:
        raise DossierIntegrityError("BLOCKED=PERIOD_CANDIDATE_" + code)


def project_candidates(manifest, receipt, verification):
    _guard(verification.get("private_dossier_integrity") == "VERIFIED"
           and verification.get("baseline_check") == "MATCHED"
           and _hash(manifest) == receipt.get("private_manifest_canonical_sha256"),
           "DOSSIER")
    _guard(receipt["private_manifest_canonical_sha256"] == PINNED_MANIFEST_SHA
           and receipt.get("candidate_cohort_sha256") == PINNED_COHORT_SHA,
           "PINNED")
    _guard(manifest.get("candidate_count") == PINNED_CANDIDATES
           and manifest.get("expected_candidate_segments") == PINNED_SEGMENTS
           and manifest.get("approval_state") == "NOT_APPROVED"
           and manifest.get("write_authorized") is False,
           "UNAUTHORIZED")
    records = manifest.get("records")
    _guard(type(records) is list and len(records) == receipt.get("source_rows"),
           "POPULATION")
    selected = [r for r in records if r.get("planner_status") in STATUSES]
    _guard(len(selected) == PINNED_CANDIDATES
           and _hash(selected) == PINNED_COHORT_SHA,
           "CANDIDATE_COHORT")
    packets = []
    count = Counter()
    owner_ids, outcome_ids, legacy_ids = set(), set(), set()
    segments = 0
    for row in selected:
        status = row["planner_status"]
        visits = row["source_visits"]
        ident, case, outcome = (
            row["legacy_inspection_id"], row["case_id"], row["outcome_id"])
        _guard(type(ident) is int and ident > 0 and ident not in legacy_ids
               and type(case) is str and bool(case) and case not in owner_ids
               and type(outcome) is str and bool(outcome)
               and outcome not in outcome_ids, "OWNER_IDENTITY")
        legacy_ids.add(ident); owner_ids.add(case); outcome_ids.add(outcome)
        _guard(row["decision"] == "PENDING_HUMAN_APPROVAL"
               and row["current_visits"] == []
               and type(visits) is list
               and len(visits) == (1 if STATUSES[status] == 1 else 2),
               "CANDIDATE_STATE")
        _guard([v.get("ordinal") for v in visits] ==
               list(range(1, len(visits) + 1)), "ORDINAL")
        source_visits = []
        for v in visits:
            try:
                start = date.fromisoformat(v["started_on"])
                end = date.fromisoformat(v["ended_on"])
            except (ValueError, TypeError, KeyError):
                raise DossierIntegrityError("BLOCKED=PERIOD_CANDIDATE_DATE") from None
            _guard(start <= end, "VISIT_INTERVAL")
            source_visits.append({
                "ordinal": v["ordinal"],
                "started_on": start.isoformat(),
                "ended_on": end.isoformat(),
            })
        for prev, later in zip(source_visits, source_visits[1:]):
            _guard(prev["ended_on"] < later["started_on"], "VISIT_OVERLAP")
        segments += len(visits)
        count[status] += 1
        packets.append({
            "legacy_inspection_id": ident,
            "case_id": case,
            "outcome_id": outcome,
            "planner_status": status,
            "source_visits": source_visits,
            "observed_scalar_start": row.get("observed_scalar_start"),
            "observed_scalar_end": row.get("observed_scalar_end"),
            "observed_period_state": row.get("observed_period_state"),
            "source_state": row.get("source_state"),
            "review_state": "UNREVIEWED",
            "reviewer_conclusion": None,
            "reviewer_evidence_reference": None,
            "migration_decision": "PENDING_HUMAN_APPROVAL",
            "approval_granted": False,
            "auto_resolved": False,
            "review_requirements": [
                "Confirm Case/Site/Outcome maps to one actual inspection",
                "Check contemporaneous source start/end and each distinct visit",
                "Verify current owner state and later amendments independently",
                "Record approving authority, source location and rationale separately",
            ],
        })
    _guard(segments == PINNED_SEGMENTS
           and dict(count) == PINNED_STATUS_COUNTS, "ACCOUNTING")
    _guard([p["legacy_inspection_id"] for p in packets] ==
           sorted(legacy_ids), "CANDIDATE_ORDER")
    private = {
        "schema_version": "gxp-inspection-period-private-candidate-review/v1",
        "source_manifest_sha256": PINNED_MANIFEST_SHA,
        "candidate_cohort_sha256": PINNED_COHORT_SHA,
        "candidate_count": PINNED_CANDIDATES,
        "expected_segments": PINNED_SEGMENTS,
        "approval_state": "NOT_APPROVED",
        "write_authorized": False,
        "entries": packets,
    }
    aggregate = {
        "schema_version": "gxp-inspection-period-candidate-review-summary/v1",
        "candidate_count": len(packets),
        "segment_count": segments,
        "status_counts": dict(sorted(count.items())),
        "source_manifest_sha256": PINNED_MANIFEST_SHA,
        "candidate_cohort_sha256": PINNED_COHORT_SHA,
        "private_review_sha256": _hash(private),
        "reviewed_count": 0,
        "approved_count": 0,
        "business_approval_verified": False,
        "write_authorized": False,
        "migration_authorized": False,
        "database_mutated": False,
    }
    return private, aggregate


def create_candidate_review(manifest_path, receipt_path, baseline_path,
                            output_path, summary_path):
    _guard(output_path != summary_path
           and output_path.parent.resolve() == summary_path.parent.resolve(),
           "OUTPUT_COLLISION")
    for p in (output_path, summary_path):
        _guard(p.parent.is_dir()
               and (p.parent.stat().st_mode & 0o777) == 0o700
               and not p.exists() and not p.is_symlink(), "PRIVATE_OUTPUT")
    verification = verify_private_dossier(
        manifest_path, receipt_path, baseline_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    private, aggregate = project_candidates(manifest, receipt, verification)
    _exclusive_private_output(output_path, private)
    try:
        _exclusive_private_output(summary_path, aggregate)
    except BaseException:
        output_path.unlink(missing_ok=True)
        raise
    return aggregate


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("private-manifest", "receipt", "baseline",
              "private-output", "summary-output"):
        p.add_argument("--" + n, required=True, type=Path)
    a = vars(p.parse_args())
    try:
        result = create_candidate_review(
            a["private_manifest"], a["receipt"], a["baseline"],
            a["private_output"], a["summary_output"])
    except Exception as ex:
        if isinstance(ex, DossierIntegrityError) and str(ex).startswith("BLOCKED="):
            print(str(ex), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_CANDIDATE_FAILED:" + type(ex).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
