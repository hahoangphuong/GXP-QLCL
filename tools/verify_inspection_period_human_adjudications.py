"""Offline, source-pinned verification of human inspection-date adjudications.

Review conclusions are independent evidence, not updates to the canonical
InspectionOutcome owner. This tool does not approve or write a migration.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import re
import stat
import sys

from tools.build_inspection_period_decision_dossier import _hash, _exclusive_private_output
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError

PINNED_CONFLICT_COUNT = 892
PINNED_PRIVATE_PACKETS_SHA256 = (
    "16fb59ebf77951032e532ca44adc45559c4b90872192e1d7817427005ab860c0"
)
PINNED_SOURCE_MANIFEST_SHA256 = (
    "0a9254b4716d3c6162f922a6ab59be21d087cddb383e053c278ebb856fdd3363"
)
PINNED_SOURCE_SNAPSHOT_SHA256 = (
    "234498b1f74d811ef0fb6f39a71af42919cdd440cad9e53d82c287d526588666"
)

DECISIONS = frozenset({"SOURCE_PERIOD_SUPPORTED", "CANONICAL_SCALAR_SUPPORTED",
                       "CONTRADICTORY_EVIDENCE", "INSUFFICIENT_EVIDENCE"})
TYPES = frozenset({"INSPECTION_DECISION", "INSPECTION_MINUTES",
                   "VISIT_RECORD", "FORMAL_AMENDMENT", "OTHER_PRIMARY_RECORD"})
KEYS = {"legacy_inspection_id", "case_id", "outcome_id", "decision",
        "confirmed_started_on", "confirmed_ended_on", "reviewer_reference",
        "reviewed_on", "rationale", "evidence"}


def _guard(ok, code):
    if not ok:
        raise DossierIntegrityError("BLOCKED=PERIOD_ADJUDICATION_" + code)


def _iso(value):
    _guard(type(value) is str and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)),
           "DATE_FORMAT")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise DossierIntegrityError("BLOCKED=PERIOD_ADJUDICATION_DATE_FORMAT") from None


def _private(path):
    _guard(path.is_file() and not path.is_symlink() and
           stat.S_IMODE(path.stat().st_mode) == 0o600 and
           stat.S_IMODE(path.parent.stat().st_mode) == 0o700,
           "PRIVATE_INPUT")


def validate_decisions(packets, packet_summary, decisions):
    _guard(type(packets) is dict and
           packets.get("schema_version") ==
           "gxp-inspection-period-private-scalar-decision-packets/v1"
           and type(packet_summary) is dict and
           packet_summary.get("schema_version") ==
           "gxp-inspection-period-scalar-review-summary/v1"
           and packet_summary.get("private_packets_sha256") == _hash(packets),
           "PACKET_INTEGRITY")
    _guard(packets.get("migration_authorized") is False and
           packet_summary.get("migration_authorized") is False and
           packet_summary.get("database_mutated") is False and
           packet_summary.get("business_dates_adjudicated") is False and
           packet_summary.get("historical_import_execution_confirmed") is False,
           "PACKET_FLAGS")
    cases = packets.get("cases")
    _guard(type(cases) is list and
           len(cases) == packets.get("conflict_count") ==
           packet_summary.get("conflict_count"), "POPULATION")
    by_id = {}
    for case in cases:
        _guard(type(case) is dict and
               type(case.get("legacy_inspection_id")) is int and
               case["legacy_inspection_id"] > 0 and
               case["legacy_inspection_id"] not in by_id and
               type(case.get("case_id")) is str and bool(case["case_id"]) and
               type(case.get("outcome_id")) is str and bool(case["outcome_id"]) and
               case.get("migration_decision") == "DO_NOT_MIGRATE" and
               case.get("auto_resolved") is False and
               case.get("review_state") == "UNREVIEWED" and
               case.get("reviewer_decision") is None and
               case.get("reviewer_evidence_reference") is None,
               "PACKET_ROW")
        by_id[case["legacy_inspection_id"]] = case
    _guard(type(decisions) is dict and set(decisions) ==
           {"schema_version", "source_private_packets_sha256", "entries"} and
           decisions["schema_version"] ==
           "gxp-inspection-period-private-human-adjudications/v1" and
           decisions["source_private_packets_sha256"] == _hash(packets) and
           type(decisions["entries"]) is list, "DECISION_SCHEMA")
    counts = Counter()
    seen = set()
    for entry in decisions["entries"]:
        _guard(type(entry) is dict and set(entry) == KEYS, "ENTRY_FIELDS")
        ident = entry["legacy_inspection_id"]
        _guard(type(ident) is int and ident in by_id and ident not in seen,
               "ENTRY_IDENTITY")
        seen.add(ident)
        original = by_id[ident]
        _guard(entry["case_id"] == original["case_id"] and
               entry["outcome_id"] == original["outcome_id"],
               "OWNER_DRIFT")
        decision = entry["decision"]
        _guard(decision in DECISIONS, "DECISION_CODE")
        for field in ("reviewer_reference", "rationale"):
            _guard(type(entry[field]) is str and
                   5 <= len(entry[field].strip()) <= 1500,
                   "REVIEW_METADATA")
        _iso(entry["reviewed_on"])
        _guard(type(entry["evidence"]) is list
               and 1 <= len(entry["evidence"]) <= 20, "EVIDENCE")
        refs = set()
        kinds = set()
        for item in entry["evidence"]:
            _guard(type(item) is dict and set(item) ==
                   {"type", "reference", "location", "observed_on"} and
                   item["type"] in TYPES, "EVIDENCE_TYPE")
            for field in ("reference", "location"):
                _guard(type(item[field]) is str and
                       3 <= len(item[field].strip()) <= 500,
                       "EVIDENCE_REFERENCE")
            _guard(item["observed_on"] is None or
                   (type(item["observed_on"]) is str and
                    bool(_iso(item["observed_on"]))), "EVIDENCE_DATE")
            key = (item["type"], item["reference"], item["location"])
            _guard(key not in refs, "EVIDENCE_DUPLICATE")
            refs.add(key)
            kinds.add(item["type"])
        start = entry["confirmed_started_on"]
        end = entry["confirmed_ended_on"]
        if decision in {"SOURCE_PERIOD_SUPPORTED", "CANONICAL_SCALAR_SUPPORTED"}:
            _guard(start is not None and end is not None, "CONFIRMED_PERIOD")
            a, b = _iso(start), _iso(end)
            _guard(a <= b, "CONFIRMED_PERIOD")
            if decision == "SOURCE_PERIOD_SUPPORTED":
                _guard((start, end) == (
                    original["source_visit"]["started_on"],
                    original["source_visit"]["ended_on"]), "SOURCE_PERIOD_MISMATCH")
            else:
                _guard(start == original["observed_scalar_start"], "SCALAR_MISMATCH")
            _guard("INSPECTION_MINUTES" in kinds or
                   "VISIT_RECORD" in kinds, "PRIMARY_VISIT_EVIDENCE")
            _guard(len(kinds) >= 2, "INDEPENDENT_EVIDENCE")
        else:
            _guard(start is None and end is None, "UNRESOLVED_PERIOD")
        counts[decision] += 1
    _guard(len(seen) <= len(by_id), "DECISION_POPULATION")
    return {
        "schema_version": "gxp-inspection-period-adjudication-audit/v1",
        "source_private_packets_sha256": _hash(packets),
        "adjudication_entries_sha256": _hash(decisions),
        "conflict_count": len(by_id),
        "submitted_review_count": len(seen),
        "unreviewed_count": len(by_id) - len(seen),
        "conclusion_counts": dict(sorted(counts.items())),
        "owner_reconciliation_required": True,
        "external_business_approval_confirmed": False,
        "source_owner_requalification_required": True,
        "migration_authorized": False,
        "database_mutated": False,
    }


def run(packet_path, summary_path, decisions_path):
    for path in (packet_path, summary_path, decisions_path):
        _private(path)
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))
    _guard(_hash(packet) == PINNED_PRIVATE_PACKETS_SHA256
           and packet.get("source_manifest_sha256") ==
           summary.get("source_manifest_sha256") ==
           PINNED_SOURCE_MANIFEST_SHA256
           and packet.get("source_snapshot_sha256") ==
           summary.get("source_snapshot_sha256") ==
           PINNED_SOURCE_SNAPSHOT_SHA256
           and packet.get("conflict_count") == PINNED_CONFLICT_COUNT,
           "PINNED_SOURCE_DRIFT")
    return validate_decisions(packet, summary, decisions)



def initialize_empty(packet_path, summary_path, output_path):
    _private(packet_path)
    _private(summary_path)
    _guard(output_path.parent.resolve() == packet_path.parent.resolve()
           and output_path.parent.resolve() == summary_path.parent.resolve()
           and not output_path.exists() and not output_path.is_symlink(),
           "INIT_PRIVATE_OUTPUT")
    packets = json.loads(packet_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    _guard(_hash(packets) == PINNED_PRIVATE_PACKETS_SHA256 and
           summary.get("private_packets_sha256") == PINNED_PRIVATE_PACKETS_SHA256 and
           packets.get("source_manifest_sha256") ==
           summary.get("source_manifest_sha256") ==
           PINNED_SOURCE_MANIFEST_SHA256 and
           packets.get("source_snapshot_sha256") ==
           summary.get("source_snapshot_sha256") ==
           PINNED_SOURCE_SNAPSHOT_SHA256 and
           packets.get("conflict_count") == PINNED_CONFLICT_COUNT,
           "PINNED_SOURCE_DRIFT")
    blank = {
        "schema_version": "gxp-inspection-period-private-human-adjudications/v1",
        "source_private_packets_sha256": PINNED_PRIVATE_PACKETS_SHA256,
        "entries": [],
    }
    verified = validate_decisions(packets, summary, blank)
    _exclusive_private_output(output_path, blank)
    return verified


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-packets", required=True, type=Path)
    p.add_argument("--packet-summary", required=True, type=Path)
    p.add_argument("--human-decisions", required=True, type=Path)
    p.add_argument("--initialize-empty", action="store_true",
                   help="Create an empty private review register, never overwrite.")
    args = p.parse_args()
    try:
        result = (initialize_empty(args.private_packets, args.packet_summary,
                                   args.human_decisions)
                  if args.initialize_empty else
                  run(args.private_packets, args.packet_summary,
                      args.human_decisions))
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_ADJUDICATION_FAILED:" + type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
