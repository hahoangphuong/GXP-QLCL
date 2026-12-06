"""Offline historical inspection-period cohort rates; source dates are immutable.

Rate denominator is every VERIFIED one-visit source row with nonzero elapsed
start-to-end days in the same year cohort. Includes eligible AND blocked
owners. Does not infer a historical ETL root cause or migration eligibility.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import sys

from tools.analyze_inspection_period_end_as_start import (
    analyze_end_as_start,
)
from tools.build_inspection_period_blocked_review_queue import build_triage_queue
from tools.build_inspection_period_decision_dossier import (
    _exclusive_private_output, _hash,
)
from tools.verify_inspection_period_decision_dossier import (
    DossierIntegrityError, verify_private_dossier,
)

_END_AS_START = "SCALAR_START_EQUALS_SOURCE_END"


def _guard(ok, code):
    if not ok:
        raise DossierIntegrityError("BLOCKED=YEAR_COHORT_" + code)


def cohort_rates(manifest, receipt, queue, summary, verified):
    """Compute exact counts only from source-verified owner-bound records."""
    _guard(verified.get("private_dossier_integrity") == "VERIFIED"
           and verified.get("baseline_check") == "MATCHED"
           and verified.get("trusted_manifest_sha256")
           == receipt.get("private_manifest_canonical_sha256"),
           "UNVERIFIED_MANIFEST")
    rebuilt_queue, rebuilt_summary = build_triage_queue(
        manifest, receipt, verified)
    _guard(_hash(queue) == _hash(rebuilt_queue)
           and _hash(summary) == _hash(rebuilt_summary),
           "QUEUE_SOURCE_DRIFT")
    previous = analyze_end_as_start(queue, summary, receipt, verified)
    rates = defaultdict(Counter)
    duration_rates = defaultdict(Counter)
    partition = Counter()
    end_ids = set()
    for item in queue["entries"]:
        if item.get("scalar_conflict_morphology") == _END_AS_START:
            end_ids.add(item["legacy_inspection_id"])
    visited = set()
    for row in manifest["records"]:
        legacy = row["legacy_inspection_id"]
        _guard(legacy not in visited, "DUPLICATE_ID")
        visited.add(legacy)
        visits = row.get("source_visits") or []
        if not visits:
            partition["NO_KNOWN_VISIT"] += 1
            continue
        if len(visits) != 1:
            partition["MULTI_VISIT"] += 1
            continue
        v = visits[0]
        try:
            start = date.fromisoformat(v["started_on"])
            end = date.fromisoformat(v["ended_on"])
        except (ValueError, TypeError, KeyError) as exc:
            raise DossierIntegrityError(
                "BLOCKED=YEAR_COHORT_INVALID_SOURCE_DATE") from exc
        _guard(start <= end, "REVERSED_INTERVAL")
        if start == end:
            partition["ZERO_ELAPSED_DAY"] += 1
            _guard(legacy not in end_ids, "ZERO_DAY_END_AS_START")
            continue
        year = str(start.year)
        rates[year]["known_single_nonzero_source_visits"] += 1
        duration = (end - start).days
        duration_group = ("ONE" if duration == 1 else
                          "TWO_TO_THREE" if duration <= 3 else
                          "FOUR_TO_SEVEN" if duration <= 7 else "OVER_SEVEN")
        duration_rates[duration_group]["known_single_nonzero_source_visits"] += 1
        partition["KNOWN_SINGLE_NONZERO"] += 1
        if legacy in end_ids:
            _guard(row.get("planner_status") == "CONFLICT_SCALAR_DATE"
                   and row.get("scalar_conflict_morphology") == _END_AS_START
                   and row.get("decision") == "DO_NOT_MIGRATE",
                   "END_AS_START_STATUS_DRIFT")
            rates[year]["end_as_start"] += 1
            duration_rates[duration_group]["end_as_start"] += 1
        elif row.get("decision") == "PENDING_HUMAN_APPROVAL":
            rates[year]["candidate"] += 1
            duration_rates[duration_group]["candidate"] += 1
        else:
            rates[year]["other_blocked"] += 1
            duration_rates[duration_group]["other_blocked"] += 1
    _guard(len(visited) == receipt["source_rows"]
           and sum(partition.values()) == receipt["source_rows"],
           "POPULATION_INCOMPLETE")
    _guard(sum(v["end_as_start"] for v in rates.values())
           == previous["end_as_start_count"], "END_AS_START_COUNT_DRIFT")
    _guard({year: n for year, n in previous[
        "end_as_start_source_start_years"].items()} ==
        {year: values["end_as_start"] for year, values in rates.items()
         if values["end_as_start"]}, "YEAR_COUNT_DRIFT")

    by_year = []
    for year, counts in sorted(rates.items()):
        denominator = counts["known_single_nonzero_source_visits"]
        end_count = counts["end_as_start"]
        _guard(denominator == (
            end_count + counts["candidate"] + counts["other_blocked"]),
            "YEAR_PARTITION")
        by_year.append({
            "source_start_year": year,
            "known_single_nonzero_source_visits": denominator,
            "end_as_start": end_count,
            "candidate": counts["candidate"],
            "other_blocked": counts["other_blocked"],
            "end_as_start_rate_pct": round(100 * end_count / denominator, 2),
        })
    by_duration = []
    for group in ("ONE", "TWO_TO_THREE", "FOUR_TO_SEVEN", "OVER_SEVEN"):
        counts = duration_rates[group]
        denominator = counts["known_single_nonzero_source_visits"]
        if denominator == 0:
            continue
        _guard(denominator == counts["end_as_start"] + counts["candidate"]
               + counts["other_blocked"], "DURATION_PARTITION")
        by_duration.append({
            "elapsed_day_band": group,
            "known_single_nonzero_source_visits": denominator,
            "end_as_start": counts["end_as_start"],
            "candidate": counts["candidate"],
            "other_blocked": counts["other_blocked"],
            "end_as_start_rate_pct": round(
                100 * counts["end_as_start"] / denominator, 2),
        })
    _guard(sum(r["known_single_nonzero_source_visits"] for r in by_duration)
           == partition["KNOWN_SINGLE_NONZERO"], "DURATION_TOTAL_DRIFT")
    return {
        "schema_version": "gxp-inspection-period-year-cohort-rates/v1",
        "manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "queue_sha256": summary["private_triage_sha256"],
        "denominator_definition": "all source-verified single visit records with end > start, including blocked and candidate",
        "source_rows": len(visited),
        "source_partition": dict(sorted(partition.items())),
        "known_single_nonzero_source_visits": partition["KNOWN_SINGLE_NONZERO"],
        "end_as_start_count": previous["end_as_start_count"],
        "year_cohorts": by_year,
        "duration_cohorts": by_duration,
        "root_cause_confirmed": False,
        "migration_authorized": False,
        "database_mutated": False,
    }


def create_year_cohort_report(manifest_path, receipt_path, baseline_path,
                              queue_path, summary_path, output_path):
    if (not output_path.parent.is_dir()
            or output_path.parent.stat().st_mode & 0o077
            or output_path.exists() or output_path.is_symlink()):
        raise DossierIntegrityError("BLOCKED=YEAR_COHORT_OUTPUT_NOT_PRIVATE_NEW")
    verified = verify_private_dossier(manifest_path, receipt_path, baseline_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    verified["trusted_manifest_sha256"] = _hash(manifest)
    queue = json.loads(queue_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    result = cohort_rates(manifest, receipt, queue, summary, verified)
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
        result = create_year_cohort_report(
            args.private_manifest, args.receipt, args.baseline,
            args.queue, args.queue_summary, args.output)
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=YEAR_COHORT_FAILED:" + type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
