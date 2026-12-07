"""READ-ONLY, source/owner-pinned inspection-period human decision dossier.

The private manifest contains per-case source visits and canonical owner IDs.
It is created ONLY on the operator's WSL filesystem, never uploaded, emailed,
published or accepted as a migration instruction. No database write path exists.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from tools.audit_inspection_period_owner_bound_iap import (
    candidate_summary, fetch_owner_tables_via_iap, owner_projection,
    verify_rehearsal_baseline,
)
from tools.backfill_inspection_outcome_periods import (
    CANONICAL_SNAPSHOT_SHA256, CANONICAL_WORKBOOK_SHA256,
    load_audited_snapshot_json,
)
from tools.plan_inspection_period_segment_reconciliation import plan_segments

_ELIGIBLE = frozenset({
    "CANDIDATE_SINGLE_SOURCE_VERIFIED",
    "CANDIDATE_MULTI_SOURCE_VERIFIED",
})


def _canonical_bytes(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash(data: object) -> str:
    return sha256(_canonical_bytes(data)).hexdigest()


def build_review_dossier(source_rows, owners, baseline, snapshot_sha256):
    """Pure deterministic review projection; fail closed on any baseline drift."""
    summary = candidate_summary(source_rows, owners)
    summary["snapshot_sha256"] = snapshot_sha256
    verify_rehearsal_baseline(summary, baseline)
    plan = plan_segments(source_rows, owner_projection(owners))
    if plan["database_mutated"] is not False:
        raise RuntimeError("BLOCKED=PLANNER_NOT_READONLY")
    if len(plan["records"]) != baseline["counts"]["source_rows"]:
        raise RuntimeError("BLOCKED=REVIEW_SOURCE_POPULATION_DRIFT")

    records = []
    eligible_owner_ids = set()
    eligible_outcome_ids = set()
    category_counts = Counter()
    for rec in sorted(plan["records"], key=lambda r: r["legacy_inspection_id"]):
        status = rec["status"]
        eligible = status in _ELIGIBLE
        category_counts[status] += 1
        case_id = rec.get("case_id")
        outcome_id = rec.get("outcome_id")
        visits = rec.get("source_visits") or []
        if eligible:
            if (not isinstance(case_id, str) or not case_id
                    or not isinstance(outcome_id, str) or not outcome_id
                    or not visits):
                raise RuntimeError("BLOCKED=REVIEW_ELIGIBLE_OWNER_INCOMPLETE")
            if case_id in eligible_owner_ids or outcome_id in eligible_outcome_ids:
                raise RuntimeError("BLOCKED=REVIEW_ELIGIBLE_OWNER_REUSED")
            eligible_owner_ids.add(case_id)
            eligible_outcome_ids.add(outcome_id)
            if [v["ordinal"] for v in visits] != list(range(1, len(visits) + 1)):
                raise RuntimeError("BLOCKED=REVIEW_NONCONSECUTIVE_VISITS")
        record = {
            "legacy_inspection_id": rec["legacy_inspection_id"],
            "case_id": case_id,
            "outcome_id": outcome_id,
            "source_state": rec["source_state"],
            "planner_status": status,
            "decision": "PENDING_HUMAN_APPROVAL" if eligible else "DO_NOT_MIGRATE",
            "source_visits": visits,
            "observed_scalar_start": rec.get("observed_scalar_start"),
            "observed_scalar_end": rec.get("observed_scalar_end"),
            "observed_period_state": rec.get("observed_period_state"),
            "scalar_conflict_morphology": rec.get("scalar_conflict_morphology"),
            "current_visits": rec.get("current_visits") or [],
        }
        records.append(record)

    eligible_count = sum(r["decision"] == "PENDING_HUMAN_APPROVAL" for r in records)
    blocked_count = len(records) - eligible_count
    expected_eligible = (baseline["counts"]["candidate_single_count"]
                         + baseline["counts"]["candidate_multi_count"])
    expected_segments = baseline["counts"]["candidate_source_segment_count"]
    candidate_visits = sum(len(r["source_visits"]) for r in records
                           if r["decision"] == "PENDING_HUMAN_APPROVAL")
    if eligible_count != expected_eligible or candidate_visits != expected_segments:
        raise RuntimeError("BLOCKED=REVIEW_COHORT_COUNT_DRIFT")
    if dict(sorted(category_counts.items())) != baseline["statuses"]:
        raise RuntimeError("BLOCKED=REVIEW_STATUS_DRIFT")
    if blocked_count != len(records) - expected_eligible:
        raise RuntimeError("BLOCKED=REVIEW_BLOCKED_COUNT_DRIFT")
    if any(r["decision"] != "DO_NOT_MIGRATE" and r["planner_status"] not in _ELIGIBLE
           for r in records):
        raise RuntimeError("BLOCKED=REVIEW_BLOCKED_PROMOTED")

    cohort = [r for r in records if r["decision"] == "PENDING_HUMAN_APPROVAL"]
    manifest = {
        "schema_version": "gxp-inspection-period-private-decision-dossier/v1",
        "source_snapshot_sha256": snapshot_sha256,
        "source_workbook_sha256": CANONICAL_WORKBOOK_SHA256,
        "candidate_evidence_sha256": summary["candidate_evidence_sha256"],
        "owner_evidence_sha256": summary["owner_evidence_sha256"],
        "all_plan_evidence_sha256": summary["all_plan_evidence_sha256"],
        "source_rows": len(records),
        "candidate_count": eligible_count,
        "blocked_count": blocked_count,
        "expected_candidate_segments": candidate_visits,
        "candidate_cohort_sha256": _hash(cohort),
        "planner_status_counts": dict(sorted(category_counts.items())),
        "write_authorized": False,
        "database_mutated": False,
        "approval_state": "NOT_APPROVED",
        "records": records,
    }
    receipt = {
        "schema_version": "gxp-inspection-period-review-receipt/v1",
        "source_snapshot_sha256": snapshot_sha256,
        "candidate_evidence_sha256": summary["candidate_evidence_sha256"],
        "owner_evidence_sha256": summary["owner_evidence_sha256"],
        "all_plan_evidence_sha256": summary["all_plan_evidence_sha256"],
        "source_rows": len(records),
        "candidate_count": eligible_count,
        "blocked_count": blocked_count,
        "expected_candidate_segments": candidate_visits,
        "planner_status_counts": manifest["planner_status_counts"],
        "candidate_cohort_sha256": manifest["candidate_cohort_sha256"],
        "private_manifest_canonical_sha256": _hash(manifest),
        "rehearsal_baseline_check": "MATCHED",
        "write_authorized": False,
        "migration_performed": False,
        "approval_state": "NOT_APPROVED",
    }
    return manifest, receipt


def _exclusive_private_output(path: Path, data: object) -> None:
    """Never overwrite, symlink-follow or create a world-readable dossier."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(_canonical_bytes(data) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def generate_review_dossier(snapshot_path: Path, baseline_path: Path,
                            private_output: Path, receipt_output: Path,
                            *, owners=None):
    if private_output == receipt_output:
        raise RuntimeError("BLOCKED=REVIEW_OUTPUT_PATHS_COLLIDE")
    if (not private_output.parent.is_dir() or not receipt_output.parent.is_dir()
            or private_output.parent.resolve() != receipt_output.parent.resolve()):
        raise RuntimeError("BLOCKED=REVIEW_PRIVATE_OUTPUT_DIRECTORY_REQUIRED")
    # Require a new user-private review folder, never write private identifiers
    # beneath a shared build directory, public workspace or checked-in tree.
    if (private_output.parent.stat().st_mode & 0o077) != 0:
        raise RuntimeError("BLOCKED=REVIEW_DIRECTORY_NOT_PRIVATE")
    if (private_output.exists() or private_output.is_symlink()
            or receipt_output.exists() or receipt_output.is_symlink()):
        raise RuntimeError("BLOCKED=REVIEW_OUTPUT_EXISTS")
    source = load_audited_snapshot_json(
        snapshot_path,
        expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256,
    )
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    payload = owners if owners is not None else fetch_owner_tables_via_iap()
    manifest, receipt = build_review_dossier(
        source["legacy_rows"], payload, baseline, source["file_integrity_sha256"],
    )
    _exclusive_private_output(private_output, manifest)
    try:
        _exclusive_private_output(receipt_output, receipt)
    except BaseException:
        private_output.unlink(missing_ok=True)
        raise
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--private-output", type=Path, required=True)
    parser.add_argument("--receipt-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = generate_review_dossier(
            args.snapshot, args.baseline, args.private_output, args.receipt_output,
        )
    except Exception as exc:
        # Never leak private source dates/IDs or SQL errors into the console.
        name = str(exc)
        if isinstance(exc, RuntimeError) and name.startswith("BLOCKED="):
            print(name if len(name) < 120 else "BLOCKED=REVIEW_FAILED",
                  file=sys.stderr)
        else:
            print("BLOCKED=REVIEW_FAILED:" + type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    # Receipt contains only counts and hashes; never print the private manifest.
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
