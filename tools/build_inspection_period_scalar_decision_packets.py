"""Offline, private review packets for historical inspection scalar conflicts.

This tool provides a structured decision *worksheet*, never an adjudication.
It reuses the pinned 1,533-row source/owner dossier and original source,
requires independent integrity verification and emits no private rows to stdout.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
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

MORPHOLOGIES = {
    "SCALAR_START_EQUALS_SOURCE_END": "END_AS_START",
    "SCALAR_START_DIFFERENT_END_NULL": "OTHER_START",
}


def _guard(value, code):
    if not value:
        raise DossierIntegrityError("BLOCKED=PERIOD_DECISION_" + code)


def build_decision_packets(source_rows, manifest, receipt, verification):
    _guard(verification.get("private_dossier_integrity") == "VERIFIED"
           and verification.get("baseline_check") == "MATCHED"
           and receipt.get("private_manifest_canonical_sha256") == _hash(manifest),
           "DOSSIER_INTEGRITY")
    source = {}
    for raw in source_rows:
        row = normalize_row(raw.get("__source_ktra", raw))
        legacy_id = parse_int(row.get("ID"))
        _guard(type(legacy_id) is int and legacy_id > 0
               and legacy_id not in source, "SOURCE_IDENTITY")
        source[legacy_id] = row
    _guard(len(source) == len(manifest["records"]) == receipt["source_rows"],
           "SOURCE_COUNT")

    cases = []
    grouped = Counter()
    expression = Counter()
    for record in manifest["records"]:
        legacy_id = record["legacy_inspection_id"]
        _guard(legacy_id in source, "SOURCE_JOIN")
        if record["planner_status"] != "CONFLICT_SCALAR_DATE":
            continue
        _guard(record["decision"] == "DO_NOT_MIGRATE", "STATUS_PROMOTED")
        morphology = record["scalar_conflict_morphology"]
        _guard(morphology in MORPHOLOGIES, "UNKNOWN_MORPHOLOGY")
        _guard(record["observed_scalar_end"] is None,
               "UNSUPPORTED_SCALAR_END")
        visits = record["source_visits"]
        _guard(type(visits) is list and len(visits) == 1,
               "SOURCE_VISIT_CARDINALITY")
        visit = visits[0]
        _guard(type(visit) is dict and visit.get("ordinal") == 1
               and type(visit.get("started_on")) is str
               and type(visit.get("ended_on")) is str,
               "SOURCE_VISIT")
        try:
            source_start = date.fromisoformat(visit["started_on"])
            source_end = date.fromisoformat(visit["ended_on"])
        except ValueError:
            raise DossierIntegrityError(
                "BLOCKED=PERIOD_DECISION_SOURCE_VISIT") from None
        _guard(source_start <= source_end, "SOURCE_VISIT")
        observed = record["observed_scalar_start"]
        _guard(type(observed) is str and bool(observed), "OBSERVED_SCALAR")
        end_as_start = morphology == "SCALAR_START_EQUALS_SOURCE_END"
        _guard((observed == visit["ended_on"]
                and observed != visit["started_on"]) if end_as_start
               else (observed != visit["started_on"]
                     and observed != visit["ended_on"]),
               "MORPHOLOGY_CONTRADICTION")
        row = source[legacy_id]
        bbkt = parse_date(row.get("bbkt_reference", ""))
        start = parse_date(row.get("inspected_at", ""))
        old = bbkt or start
        old_matches = old is not None and old.isoformat() == observed
        relation = ("BBKT_EQUALS_SOURCE_END"
                    if bbkt is not None and bbkt.isoformat() == visit["ended_on"]
                    else "BBKT_OTHER_PARSEABLE" if bbkt is not None
                    else "BBKT_NOT_PARSEABLE")
        expression["MATCH" if old_matches else
                   "DIFFERENT" if old is not None else "NULL"] += 1
        grouped[(MORPHOLOGIES[morphology], relation)] += 1
        cases.append({
            "legacy_inspection_id": legacy_id,
            "case_id": record["case_id"],
            "outcome_id": record["outcome_id"],
            "source_visit": {
                "ordinal": 1, "started_on": visit["started_on"],
                "ended_on": visit["ended_on"],
            },
            "observed_scalar_start": observed,
            "observed_scalar_end": None,
            "source_inspected_at_parsed": start.isoformat() if start else None,
            "bbkt_reference_parsed": bbkt.isoformat() if bbkt else None,
            "historical_expression_date": old.isoformat() if old else None,
            "historical_expression_matches_scalar": old_matches,
            "bbkt_relation": relation,
            "review_group": MORPHOLOGIES[morphology],
            "required_business_evidence": [
                "Original inspection schedule/decision identifying the actual visit",
                "Contemporaneous inspection minutes and confirmed visit date(s)",
                "Case/Site/Outcome identity and any later date amendment",
                "Reviewer decision and dated documentary reference",
            ],
            "review_state": "UNREVIEWED",
            "reviewer_decision": None,
            "reviewer_evidence_reference": None,
            "migration_decision": "DO_NOT_MIGRATE",
            "auto_resolved": False,
        })

    cases.sort(key=lambda r: r["legacy_inspection_id"])
    _guard(len(cases) == receipt["planner_status_counts"]["CONFLICT_SCALAR_DATE"]
           and len({c["legacy_inspection_id"] for c in cases}) == len(cases),
           "CONFLICT_POPULATION")
    _guard(sum(grouped.values()) == len(cases)
           and sum(expression.values()) == len(cases),
           "ACCOUNTING")
    packet = {
        "schema_version": "gxp-inspection-period-private-scalar-decision-packets/v1",
        "source_manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "source_snapshot_sha256": CANONICAL_SNAPSHOT_SHA256,
        "conflict_count": len(cases),
        "reviewed_count": 0,
        "migration_authorized": False,
        "cases": cases,
    }
    summary = {
        "schema_version": "gxp-inspection-period-scalar-review-summary/v1",
        "source_manifest_sha256": receipt["private_manifest_canonical_sha256"],
        "source_snapshot_sha256": CANONICAL_SNAPSHOT_SHA256,
        "conflict_count": len(cases),
        "reviewed_count": 0,
        "group_bbkt_counts": {
            group + ":" + relation: n
            for (group, relation), n in sorted(grouped.items())
        },
        "historic_expression_counts": dict(sorted(expression.items())),
        "private_packets_sha256": _hash(packet),
        "historical_import_execution_confirmed": False,
        "business_dates_adjudicated": False,
        "migration_authorized": False,
        "database_mutated": False,
    }
    return packet, summary


def create_packets(snapshot_path, manifest_path, receipt_path, baseline_path,
                   private_output, summary_output):
    _guard(private_output != summary_output
           and private_output.parent.resolve() == summary_output.parent.resolve(),
           "OUTPUT_COLLISION")
    for path in (private_output, summary_output):
        _guard(path.parent.is_dir()
               and path.parent.stat().st_mode & 0o077 == 0
               and not path.exists() and not path.is_symlink(),
               "PRIVATE_OUTPUT_REQUIRED")
    verification = verify_private_dossier(
        manifest_path, receipt_path, baseline_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    source = load_audited_snapshot_json(
        snapshot_path,
        expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256,
    )
    _guard(source["file_integrity_sha256"] == CANONICAL_SNAPSHOT_SHA256,
           "SNAPSHOT_CHANGED")
    packet, summary = build_decision_packets(
        source["legacy_rows"], manifest, receipt, verification)
    _exclusive_private_output(private_output, packet)
    try:
        _exclusive_private_output(summary_output, summary)
    except BaseException:
        private_output.unlink(missing_ok=True)
        raise
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "private-manifest", "receipt", "baseline",
                 "private-output", "summary-output"):
        p.add_argument("--" + name, required=True, type=Path)
    args = vars(p.parse_args())
    try:
        summary = create_packets(
            args["snapshot"], args["private_manifest"], args["receipt"],
            args["baseline"], args["private_output"], args["summary_output"])
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_DECISION_FAILED:" +
                  type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(summary, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
