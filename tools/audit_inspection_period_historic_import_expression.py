"""Read-only comparison of historical importer expression to pinned owner records.

The 2026-08-21/24 importer set InspectionOutcome.inspected_on using:
    parse_date(bbkt_reference) or parse_date(inspected_at)
This tool evaluates that expression offline on the original verified snapshot,
but does not assert that the historical importer executed or caused the scalar.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from backend.app.domain.phase2_import import normalize_row, parse_date, parse_int
from tools.backfill_inspection_outcome_periods import (
    CANONICAL_SNAPSHOT_SHA256, CANONICAL_WORKBOOK_SHA256,
    load_audited_snapshot_json,
)
from tools.build_inspection_period_decision_dossier import (
    _hash, _exclusive_private_output,
)
from tools.verify_inspection_period_decision_dossier import (
    DossierIntegrityError, verify_private_dossier,
)

def _guard(ok, code):
    if not ok:
        raise DossierIntegrityError("BLOCKED=HISTORIC_IMPORT_" + code)


def compare_historical_import_expression(source_rows, manifest, receipt,
                                         verification):
    _guard(verification.get("private_dossier_integrity") == "VERIFIED"
           and verification.get("baseline_check") == "MATCHED"
           and verification.get("trusted_manifest_sha256")
           == receipt.get("private_manifest_canonical_sha256"),
           "UNVERIFIED_MANIFEST")
    source_by_id = {}
    for raw in source_rows:
        row = normalize_row(raw.get("__source_ktra", raw))
        legacy_id = parse_int(row.get("ID"))
        _guard(type(legacy_id) is int and legacy_id > 0
               and legacy_id not in source_by_id, "SOURCE_IDENTITY")
        source_by_id[legacy_id] = row
    _guard(len(source_by_id) == len(manifest["records"])
           == receipt["source_rows"], "SOURCE_POPULATION_DRIFT")
    group_counts = Counter()
    comparisons = Counter()
    sample = Counter()
    for item in manifest["records"]:
        legacy_id = item["legacy_inspection_id"]
        _guard(legacy_id in source_by_id, "SOURCE_MISSING")
        source = source_by_id[legacy_id]
        morph = item.get("scalar_conflict_morphology")
        if morph == "SCALAR_START_EQUALS_SOURCE_END":
            category = "END_AS_START"
        elif morph == "SCALAR_START_DIFFERENT_END_NULL":
            category = "OTHER_START"
        elif item["decision"] == "PENDING_HUMAN_APPROVAL":
            category = "CANDIDATE"
        else:
            category = "OTHER_BLOCKED"
        group_counts[category] += 1
        bbkt = parse_date(source.get("bbkt_reference", ""))
        inspected = parse_date(source.get("inspected_at", ""))
        observed = item.get("observed_scalar_start")
        old_value = bbkt or inspected
        relation = (
            "OLD_EXPRESSION_MATCH" if old_value is not None
            and observed == old_value.isoformat()
            else "OLD_EXPRESSION_DIFFERENT" if old_value is not None
            and observed is not None
            else "OLD_EXPRESSION_NULL" if old_value is None
            else "OBSERVED_SCALAR_NULL"
        )
        comparisons[(category, relation)] += 1
        if category == "END_AS_START":
            source_end = (item.get("source_visits") or [{}])[0].get("ended_on")
            _guard(observed == source_end and bool(observed),
                   "END_AS_START_SOURCE_DRIFT")
            bbkt_relation = (
                "BBKT_PARSE_MATCHES_SOURCE_END" if bbkt is not None
                and bbkt.isoformat() == source_end
                else "BBKT_PARSED_OTHER_DATE" if bbkt is not None
                else "BBKT_NOT_PARSEABLE"
            )
            sample[bbkt_relation] += 1
            if bbkt is not None and bbkt.isoformat() == source_end:
                _guard(relation == "OLD_EXPRESSION_MATCH",
                       "BBKT_EXPRESSION_DRIFT")
    _guard(sum(group_counts.values()) == receipt["source_rows"],
           "ACCOUNTING_DRIFT")
    # Do not hard-code historical counts: the independently verified
    # manifest digest is the provenance owner for every classification.
    _guard(group_counts["END_AS_START"] + group_counts["OTHER_START"]
           <= receipt["blocked_count"], "MORPHOLOGY_ACCOUNTING")
    return {
        "schema_version": "gxp-inspection-period-historic-import-expression/v1",
        "source_snapshot_sha256": CANONICAL_SNAPSHOT_SHA256,
        "manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "inspected_on_expression": "parse_date(bbkt_reference) or parse_date(inspected_at)",
        "source_rows": receipt["source_rows"],
        "category_counts": dict(sorted(group_counts.items())),
        "expression_comparison_counts": {
            group + ":" + relation: n
            for (group, relation), n in sorted(comparisons.items())
        },
        "end_as_start_bbkt_relation": dict(sorted(sample.items())),
        "historical_import_execution_confirmed": False,
        "historical_root_cause_confirmed": False,
        "migration_authorized": False,
        "database_mutated": False,
    }


def create_report(snapshot_path, manifest_path, receipt_path, baseline_path,
                  output_path):
    _guard(output_path.parent.is_dir()
           and output_path.parent.stat().st_mode & 0o077 == 0
           and not output_path.exists() and not output_path.is_symlink(),
           "OUTPUT_NOT_PRIVATE_NEW")
    verification = verify_private_dossier(
        manifest_path, receipt_path, baseline_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    verification["trusted_manifest_sha256"] = _hash(manifest)
    source = load_audited_snapshot_json(
        snapshot_path,
        expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256,
    )
    _guard(source["file_integrity_sha256"] == CANONICAL_SNAPSHOT_SHA256,
           "SNAPSHOT_HASH_DRIFT")
    result = compare_historical_import_expression(
        source["legacy_rows"], manifest, receipt, verification)
    _exclusive_private_output(output_path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--private-manifest", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = create_report(args.snapshot, args.private_manifest,
                               args.receipt, args.baseline, args.output)
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=HISTORIC_IMPORT_FAILED:" + type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
