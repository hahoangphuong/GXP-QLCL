"""Offline integrity verification for a private inspection-period decision dossier.

No database, IAP or network. Read-only manifest+receipt verification; the
receipt is a fingerprint, not an authorization to migrate.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import stat
import sys

from tools.build_inspection_period_decision_dossier import _hash, _ELIGIBLE
from tools.backfill_inspection_outcome_periods import CANONICAL_SNAPSHOT_SHA256


class DossierIntegrityError(RuntimeError):
    pass


def _guard(condition, code):
    if not condition:
        raise DossierIntegrityError("BLOCKED=" + code)


def verify_private_dossier(manifest_path: Path, receipt_path: Path,
                           baseline_path: Path) -> dict:
    _guard(manifest_path != receipt_path, "DOSSIER_PATH_COLLISION")
    for path in (manifest_path, receipt_path):
        _guard(path.is_file() and not path.is_symlink(), "DOSSIER_FILE_NOT_REGULAR")
        _guard(stat.S_IMODE(path.stat().st_mode) == 0o600,
               "DOSSIER_FILE_PERMISSIONS")
        _guard(stat.S_IMODE(path.parent.stat().st_mode) == 0o700,
               "DOSSIER_DIRECTORY_PERMISSIONS")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    _guard(type(manifest) is dict and type(receipt) is dict
           and type(baseline) is dict, "DOSSIER_SHAPE")
    _guard(manifest.get("schema_version") ==
           "gxp-inspection-period-private-decision-dossier/v1",
           "DOSSIER_SCHEMA")
    _guard(receipt.get("schema_version") ==
           "gxp-inspection-period-review-receipt/v1",
           "DOSSIER_RECEIPT_SCHEMA")
    _guard(baseline.get("schema_version") ==
           "gxp-period-rehearsal-readonly-baseline/v1"
           and baseline.get("write_authorized") is False,
           "DOSSIER_BASELINE_SCHEMA")
    _guard(receipt.get("private_manifest_canonical_sha256") == _hash(manifest),
           "DOSSIER_HASH_DRIFT")
    _guard(manifest.get("source_snapshot_sha256") == CANONICAL_SNAPSHOT_SHA256
           == baseline.get("source_snapshot_sha256"),
           "DOSSIER_SOURCE_DRIFT")
    for field in ("candidate_evidence_sha256", "owner_evidence_sha256",
                  "all_plan_evidence_sha256"):
        _guard(manifest.get(field) == receipt.get(field)
               == baseline.get(field), "DOSSIER_EVIDENCE_DRIFT")
    _guard(all(manifest.get(field) is False for field in (
        "write_authorized", "database_mutated")), "DOSSIER_WRITE_FLAG")
    _guard(receipt.get("write_authorized") is False
           and receipt.get("migration_performed") is False
           and manifest.get("approval_state") ==
           receipt.get("approval_state") == "NOT_APPROVED",
           "DOSSIER_APPROVAL_DRIFT")
    _guard(receipt.get("rehearsal_baseline_check") == "MATCHED",
           "DOSSIER_BASELINE_DRIFT")

    rows = manifest.get("records")
    _guard(type(rows) is list, "DOSSIER_RECORDS_MISSING")
    _guard(len(rows) == baseline["counts"]["source_rows"],
           "DOSSIER_POPULATION_DRIFT")
    _guard(all(type(row) is dict for row in rows), "DOSSIER_ROW_INVALID")
    ids = [row.get("legacy_inspection_id") for row in rows]
    _guard(all(type(x) is int and x > 0 for x in ids)
           and ids == sorted(set(ids)), "DOSSIER_IDENTITIES_DRIFT")
    counts = Counter()
    candidates = []
    owner_ids = set()
    outcome_ids = set()
    segment_count = 0
    for row in rows:
        status = row.get("planner_status")
        _guard(type(status) is str and status in baseline["statuses"],
               "DOSSIER_STATUS_UNKNOWN")
        counts[status] += 1
        eligible = status in _ELIGIBLE
        _guard(row.get("decision") == (
            "PENDING_HUMAN_APPROVAL" if eligible else "DO_NOT_MIGRATE"),
            "DOSSIER_DECISION_DRIFT")
        if not eligible:
            continue
        case_id = row.get("case_id")
        outcome_id = row.get("outcome_id")
        _guard(type(case_id) is str and bool(case_id)
               and type(outcome_id) is str and bool(outcome_id),
               "DOSSIER_OWNER_MISSING")
        _guard(case_id not in owner_ids and outcome_id not in outcome_ids,
               "DOSSIER_OWNER_DUPLICATE")
        owner_ids.add(case_id)
        outcome_ids.add(outcome_id)
        visits = row.get("source_visits")
        _guard(type(visits) is list and bool(visits),
               "DOSSIER_VISITS_MISSING")
        _guard([visit.get("ordinal") for visit in visits
                if type(visit) is dict] == list(range(1, len(visits) + 1)),
               "DOSSIER_VISIT_ORDINAL_DRIFT")
        for visit in visits:
            try:
                started = date.fromisoformat(visit["started_on"])
                ended = date.fromisoformat(visit["ended_on"])
                _guard(started <= ended, "DOSSIER_VISIT_INTERVAL")
            except (ValueError, TypeError, KeyError) as exc:
                raise DossierIntegrityError("BLOCKED=DOSSIER_VISIT_DATE") from exc
        _guard((len(visits) == 1) ==
               (status == "CANDIDATE_SINGLE_SOURCE_VERIFIED"),
               "DOSSIER_VISIT_CARDINALITY")
        segment_count += len(visits)
        candidates.append(row)

    category_counts = dict(sorted(counts.items()))
    expected_candidate = (baseline["counts"]["candidate_single_count"]
                          + baseline["counts"]["candidate_multi_count"])
    expected_blocked = len(rows) - expected_candidate
    _guard(category_counts == baseline["statuses"]
           == manifest.get("planner_status_counts")
           == receipt.get("planner_status_counts"),
           "DOSSIER_STATUS_COUNT_DRIFT")
    _guard(len(candidates) == expected_candidate
           and segment_count == baseline["counts"]["candidate_source_segment_count"]
           and len(rows) - len(candidates) == expected_blocked,
           "DOSSIER_COHORT_COUNT_DRIFT")
    _guard(manifest.get("candidate_cohort_sha256") ==
           receipt.get("candidate_cohort_sha256") == _hash(candidates),
           "DOSSIER_COHORT_HASH_DRIFT")
    for field, value in (
        ("source_rows", len(rows)),
        ("candidate_count", len(candidates)),
        ("blocked_count", expected_blocked),
        ("expected_candidate_segments", segment_count),
    ):
        _guard(type(manifest.get(field)) is int
               and type(receipt.get(field)) is int
               and manifest[field] == receipt[field] == value,
               "DOSSIER_SUMMARY_DRIFT")
    return {
        "schema_version": "gxp-inspection-period-dossier-local-verification/v1",
        "baseline_check": "MATCHED",
        "private_dossier_integrity": "VERIFIED",
        "source_rows": len(rows),
        "candidate_count": len(candidates),
        "blocked_count": expected_blocked,
        "expected_candidate_segments": segment_count,
        "write_authorized": False,
        "migration_performed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-manifest", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify_private_dossier(
            args.private_manifest, args.receipt, args.baseline)
    except Exception as exc:
        if (type(exc) is DossierIntegrityError
                and str(exc).startswith("BLOCKED=")):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=DOSSIER_VERIFICATION_FAILED:" + type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
