"""Offline, non-adjudicating inspection-period review queue from a verified dossier.

Produces a PRIVATE row-level queue and a count-only summary. Existing planner
statuses and migration decisions are immutable; grouping is for operator
attention ONLY. Does not connect to IAP/SQL, reconstruct source truth or
promote any blocked case to a candidate.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import (
    _canonical_bytes, _exclusive_private_output, _hash,
)
from tools.verify_inspection_period_decision_dossier import (
    DossierIntegrityError, verify_private_dossier,
)

_GROUPS = {
    "BLOCKED_MULTI_WITH_SCALAR": ("MULTI_SCALAR_CONFLICT", 1,
        "Đối chiếu từng đợt kiểm tra và ngày scalar, không suy diễn khoảng bao trùm"),
    "CONFLICT_SCALAR_DATE": ("SCALAR_SOURCE_CONFLICT", 2,
        "Đối chiếu ngày nguồn với bản ghi scalar và chứng cứ gốc"),
    "BLOCKED_SOURCE_UNRESOLVED": ("SOURCE_DATE_UNRESOLVED", 3,
        "Tìm chứng cứ ngày kiểm tra gốc, không lấy ngày quyết định làm ngày kiểm tra"),
}
_MORPHOLOGY = {
    "SCALAR_START_EQUALS_SOURCE_END",
    "SCALAR_START_DIFFERENT_END_NULL",
    "SCALAR_START_DIFFERENT_END_PRESENT",
    "SCALAR_END_DIFFERENT",
}


def build_triage_queue(manifest: dict, receipt: dict, verification: dict):
    """Pure deterministic transformation, without altering source decisions."""
    if (verification.get("private_dossier_integrity") != "VERIFIED"
            or verification.get("baseline_check") != "MATCHED"):
        raise DossierIntegrityError("BLOCKED=TRIAGE_DOSSIER_NOT_VERIFIED")
    entries = []
    categories = Counter()
    morphologies = Counter()
    for source in manifest["records"]:
        status = source["planner_status"]
        if source["decision"] != "DO_NOT_MIGRATE":
            continue
        if status not in _GROUPS:
            raise DossierIntegrityError("BLOCKED=TRIAGE_UNKNOWN_BLOCKING_STATUS")
        group, priority, guidance = _GROUPS[status]
        morphology = source["scalar_conflict_morphology"]
        if morphology is not None and (
            status != "CONFLICT_SCALAR_DATE" or morphology not in _MORPHOLOGY
        ):
            raise DossierIntegrityError("BLOCKED=TRIAGE_UNTRUSTED_MORPHOLOGY")
        if morphology is not None:
            morphologies[morphology] += 1
        categories[group] += 1
        entries.append({
            "legacy_inspection_id": source["legacy_inspection_id"],
            "case_id": source["case_id"],
            "outcome_id": source["outcome_id"],
            "planner_status": status,
            "review_group": group,
            "priority": priority,
            "source_state": source["source_state"],
            "scalar_conflict_morphology": morphology,
            "source_visits": source["source_visits"],
            "observed_scalar_start": source["observed_scalar_start"],
            "observed_scalar_end": source["observed_scalar_end"],
            "observed_period_state": source["observed_period_state"],
            "review_guidance": guidance,
            "review_state": "UNREVIEWED",
            "reviewer_conclusion": None,
            "migration_decision": "DO_NOT_MIGRATE",
            "auto_resolved": False,
        })
    entries.sort(key=lambda r: (r["priority"], r["legacy_inspection_id"]))
    if (len(entries) != receipt["blocked_count"]
            or sum(categories.values()) != receipt["blocked_count"]):
        raise DossierIntegrityError("BLOCKED=TRIAGE_BLOCKED_COUNT_DRIFT")
    if {r["legacy_inspection_id"] for r in entries} != {
        r["legacy_inspection_id"] for r in manifest["records"]
        if r["decision"] == "DO_NOT_MIGRATE"
    }:
        raise DossierIntegrityError("BLOCKED=TRIAGE_BLOCKED_ID_DRIFT")
    private = {
        "schema_version": "gxp-inspection-period-private-triage-queue/v1",
        "source_manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "candidate_cohort_sha256": receipt["candidate_cohort_sha256"],
        "blocked_count": len(entries),
        "reviewed_count": 0,
        "migration_authorized": False,
        "entries": entries,
    }
    summary = {
        "schema_version": "gxp-inspection-period-triage-summary/v1",
        "source_manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "blocked_count": len(entries),
        "reviewed_count": 0,
        "category_counts": dict(sorted(categories.items())),
        "morphology_counts": dict(sorted(morphologies.items())),
        "private_triage_sha256": _hash(private),
        "migration_authorized": False,
        "source_dossier_integrity": "VERIFIED",
    }
    return private, summary


def create_triage_queue(manifest_path: Path, receipt_path: Path,
                        baseline_path: Path, output_path: Path,
                        summary_path: Path):
    if output_path == summary_path:
        raise DossierIntegrityError("BLOCKED=TRIAGE_OUTPUT_COLLISION")
    for path in (output_path, summary_path):
        if (not path.parent.is_dir()
                or (path.parent.stat().st_mode & 0o077) != 0
                or path.exists() or path.is_symlink()):
            raise DossierIntegrityError("BLOCKED=TRIAGE_OUTPUT_NOT_PRIVATE_NEW")
    verification = verify_private_dossier(
        manifest_path, receipt_path, baseline_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    private, summary = build_triage_queue(manifest, receipt, verification)
    _exclusive_private_output(output_path, private)
    try:
        _exclusive_private_output(summary_path, summary)
    except BaseException:
        output_path.unlink(missing_ok=True)
        raise
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-manifest", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--private-output", type=Path, required=True)
    parser.add_argument("--summary-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = create_triage_queue(
            args.private_manifest, args.receipt, args.baseline,
            args.private_output, args.summary_output)
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=TRIAGE_FAILED:" + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
