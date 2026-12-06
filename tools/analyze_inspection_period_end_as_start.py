"""Local-only forensic segmentation of historical scalar/source date conflicts.

Inputs must be the already verified private manifest, receipt and blocked queue.
Outputs are aggregate-only and private. It identifies distributions, not causes;
never changes canonical data, status, or migration eligibility.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash, _exclusive_private_output
from tools.build_inspection_period_blocked_review_queue import build_triage_queue
from tools.verify_inspection_period_decision_dossier import (
    DossierIntegrityError, verify_private_dossier,
)

_END_AS_START = "SCALAR_START_EQUALS_SOURCE_END"
_OTHER_START = "SCALAR_START_DIFFERENT_END_NULL"


def _band(days):
    if days == 0:
        return "ZERO"
    if days == 1:
        return "ONE"
    if days <= 3:
        return "TWO_TO_THREE"
    if days <= 7:
        return "FOUR_TO_SEVEN"
    if days <= 31:
        return "EIGHT_TO_31"
    return "OVER_31"


def _delta_band(delta):
    absolute = abs(delta)
    if absolute <= 7:
        return "ABS_0_TO_7"
    if absolute <= 31:
        return "ABS_8_TO_31"
    if absolute <= 90:
        return "ABS_32_TO_90"
    if absolute <= 365:
        return "ABS_91_TO_365"
    return "ABS_OVER_365"


def analyze_end_as_start(queue, summary, receipt, verified):
    if (verified.get("private_dossier_integrity") != "VERIFIED"
            or verified.get("baseline_check") != "MATCHED"
            or summary.get("source_dossier_integrity") != "VERIFIED"):
        raise DossierIntegrityError("BLOCKED=FORENSIC_SOURCE_NOT_VERIFIED")
    if summary.get("private_triage_sha256") != _hash(queue):
        raise DossierIntegrityError("BLOCKED=FORENSIC_QUEUE_HASH_DRIFT")
    if (queue.get("source_manifest_sha256")
            != summary.get("source_manifest_sha256")
            != receipt.get("private_manifest_canonical_sha256")
            or queue.get("source_manifest_sha256") != verified.get("trusted_manifest_sha256")):
        raise DossierIntegrityError("BLOCKED=FORENSIC_MANIFEST_HASH_DRIFT")
    if (queue.get("migration_authorized") is not False
            or summary.get("migration_authorized") is not False):
        raise DossierIntegrityError("BLOCKED=FORENSIC_UNSAFE_APPROVAL")
    entries = queue.get("entries")
    if not isinstance(entries, list) or len(entries) != receipt["blocked_count"]:
        raise DossierIntegrityError("BLOCKED=FORENSIC_POPULATION_DRIFT")
    years = Counter()
    duration_bands = Counter()
    duration_days = Counter()
    other_start_relation = Counter()
    other_start_delta_bands = Counter()
    morphology = Counter()
    seen_ids = set()
    all_review_groups = Counter()
    for row in entries:
        ident = row.get("legacy_inspection_id")
        if type(ident) is not int or ident in seen_ids:
            raise DossierIntegrityError("BLOCKED=FORENSIC_DUPLICATE_ID")
        seen_ids.add(ident)
        if (row.get("migration_decision") != "DO_NOT_MIGRATE"
                or row.get("auto_resolved") is not False
                or row.get("review_state") != "UNREVIEWED"):
            raise DossierIntegrityError("BLOCKED=FORENSIC_DECISION_DRIFT")
        all_review_groups[row["review_group"]] += 1
        morph = row.get("scalar_conflict_morphology")
        if morph not in {_END_AS_START, _OTHER_START}:
            continue
        if row.get("planner_status") != "CONFLICT_SCALAR_DATE":
            raise DossierIntegrityError("BLOCKED=FORENSIC_WRONG_OWNER_STATUS")
        visits = row.get("source_visits")
        if not isinstance(visits, list) or len(visits) != 1:
            raise DossierIntegrityError("BLOCKED=FORENSIC_EXPECTED_ONE_VISIT")
        visit = visits[0]
        try:
            start = date.fromisoformat(visit["started_on"])
            end = date.fromisoformat(visit["ended_on"])
            scalar = date.fromisoformat(row["observed_scalar_start"])
        except (ValueError, KeyError, TypeError) as exc:
            raise DossierIntegrityError("BLOCKED=FORENSIC_INVALID_DATE") from exc
        if start > end or row.get("observed_scalar_end") is not None:
            raise DossierIntegrityError("BLOCKED=FORENSIC_INVALID_INTERVAL")
        if morph == _END_AS_START:
            if not (scalar == end and scalar != start):
                raise DossierIntegrityError("BLOCKED=FORENSIC_END_AS_START_DRIFT")
            years[str(start.year)] += 1
            duration = (end - start).days
            duration_bands[_band(duration)] += 1
            duration_days[str(duration)] += 1
        else:
            if scalar == start or scalar == end:
                raise DossierIntegrityError("BLOCKED=FORENSIC_OTHER_START_DRIFT")
            other_start_delta_bands[_delta_band((scalar - end).days)] += 1
            relation = ("BEFORE_START" if scalar < start else
                        "AFTER_END" if scalar > end else "INSIDE_PERIOD")
            other_start_relation[relation] += 1
        morphology[morph] += 1
    if (dict(sorted(morphology.items())) != summary.get("morphology_counts")
            or dict(sorted(all_review_groups.items()))
            != summary.get("category_counts")):
        raise DossierIntegrityError("BLOCKED=FORENSIC_CATEGORY_COUNTS_DRIFT")
    if (sum(years.values()) != morphology[_END_AS_START]
            or sum(duration_bands.values()) != morphology[_END_AS_START]
            or sum(duration_days.values()) != morphology[_END_AS_START]
            or sum(other_start_relation.values()) != morphology[_OTHER_START]
            or sum(other_start_delta_bands.values()) != morphology[_OTHER_START]):
        raise DossierIntegrityError("BLOCKED=FORENSIC_PARTITION_INCOMPLETE")
    return {
        "schema_version": "gxp-inspection-period-end-as-start-forensics/v1",
        "triage_queue_sha256": summary["private_triage_sha256"],
        "source_manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "blocked_count": len(entries),
        "end_as_start_count": morphology[_END_AS_START],
        "other_start_count": morphology[_OTHER_START],
        "end_as_start_source_start_years": dict(sorted(years.items())),
        "end_as_start_duration_days": dict(sorted(duration_days.items(), key=lambda p: int(p[0]))),
        "end_as_start_duration_bands": dict(sorted(duration_bands.items())),
        "other_start_relation": dict(sorted(other_start_relation.items())),
        "other_start_delta_bands": dict(sorted(other_start_delta_bands.items())),
        "root_cause_confirmed": False,
        "auto_resolved_count": 0,
        "migration_authorized": False,
        "database_mutated": False,
    }


def create_forensic_report(manifest_path, receipt_path, baseline_path,
                           queue_path, summary_path, output_path):
    if (not output_path.parent.is_dir()
            or output_path.parent.stat().st_mode & 0o077
            or output_path.exists() or output_path.is_symlink()):
        raise DossierIntegrityError("BLOCKED=FORENSIC_OUTPUT_NOT_PRIVATE_NEW")
    verified = verify_private_dossier(manifest_path, receipt_path, baseline_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    # The independent dossier verifier anchors the manifest to the pinned
    # baseline. Recompute its identity from the actual file, NOT from the
    # queue or summary, which an attacker could modify together.
    verified["trusted_manifest_sha256"] = _hash(manifest)
    if verified["trusted_manifest_sha256"] != receipt.get("private_manifest_canonical_sha256"):
        raise DossierIntegrityError("BLOCKED=FORENSIC_MANIFEST_HASH_DRIFT")
    queue = json.loads(queue_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    # A self-consistent edited queue and summary are NOT independent evidence.
    # Reconstruct them from the verified manifest and require exact equality.
    rebuilt_queue, rebuilt_summary = build_triage_queue(manifest, receipt, verified)
    if _hash(queue) != _hash(rebuilt_queue) or _hash(summary) != _hash(rebuilt_summary):
        raise DossierIntegrityError("BLOCKED=FORENSIC_QUEUE_NOT_SOURCE_DERIVED")
    result = analyze_end_as_start(queue, summary, receipt, verified)
    _exclusive_private_output(output_path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-manifest", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--queue-summary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = create_forensic_report(args.private_manifest, args.receipt,
                                       args.baseline, args.queue,
                                       args.queue_summary, args.output)
    except Exception as exc:
        if (isinstance(exc, DossierIntegrityError)
                and str(exc).startswith("BLOCKED=")):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=FORENSIC_FAILED:" + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
