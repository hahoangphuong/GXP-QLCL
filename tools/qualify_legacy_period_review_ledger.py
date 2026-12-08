"""Offline qualification of a PRIVATE V32 source visit review ledger.

Only aggregate counts and hashes are written to stdout. The complete V32
rehearsal audit JSON contains case IDs and dates: retain it on the VM and do
not upload it into repository artifacts. This tool never connects to a DB.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

EXPECTED_SCHEMA = "GXP_LEGACY_V1_COHORT_DB_ONLY_AUDIT_V28"
EXPECTED_SOURCE_SHA256 = "b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"


def _require(value: bool, code: str) -> None:
    if not value:
        raise ValueError("BLOCKED=" + code)


def _sequence(visits: list[dict], *, expected_consecutive: bool) -> None:
    _require(isinstance(visits, list), "INVALID_VISITS")
    ordinals = []
    for visit in visits:
        _require(isinstance(visit, dict), "INVALID_VISIT_ROW")
        ordinal = visit.get("ordinal")
        _require(type(ordinal) is int and ordinal >= 1, "INVALID_ORDINAL")
        start = date.fromisoformat(visit["started_on"])
        end = date.fromisoformat(visit["ended_on"])
        _require(start <= end, "INVALID_VISIT_RANGE")
        ordinals.append(ordinal)
    if expected_consecutive:
        _require(ordinals == list(range(1, len(visits) + 1)), "SOURCE_ORDINAL_DRIFT")
    else:
        _require(len(set(ordinals)) == len(ordinals), "DUPLICATE_PERSISTED_ORDINAL")


def qualify(report: dict, *, expected_cases: int = 1424, expected_segments: int = 1437) -> dict:
    _require(report.get("schema") == EXPECTED_SCHEMA, "SCHEMA_DRIFT")
    _require(report.get("source_sha256") == EXPECTED_SOURCE_SHA256, "SOURCE_DRIFT")
    _require(report.get("database") == "gxp_legacy_rehearsal", "DATABASE_DRIFT")
    _require(report.get("revision") == "20261125_0034", "REVISION_DRIFT")
    _require(report.get("database_writes") == 0, "DATABASE_WRITES")
    _require(report.get("source_workbook_compared") is False, "WORKBOOK_PROVENANCE_DRIFT")
    comp = report["comparison"]
    _require(comp.get("historical_corrections_authorized") == 0, "HISTORICAL_AUTHORIZATION")
    _require(comp["read_only_preflight"].get("historical_writes_authorized") == 0, "PREFLIGHT_AUTHORIZATION")
    _require(comp["reconciliation_policy"].get("any_update_authorized") is False, "UPDATE_AUTHORIZATION")
    _require(comp["source_visit_restore_preview"].get("writes_authorized") == 0, "RESTORE_AUTHORIZATION")
    _require(comp["source_visit_restore_preview"].get("source_approval") == "NOT_APPROVED_FROZEN_V1", "SOURCE_APPROVAL")
    _require(comp["source_visit_restore_preview"].get("transactional_writer_implemented") is False, "UNEXPECTED_WRITER")
    _require(comp["source_visit_restore_preview"].get("rollback_writer_implemented") is False, "UNEXPECTED_ROLLBACK_WRITER")
    _require(comp["source_visit_sequence_inventory"].get("historical_writes_authorized") == 0, "INVENTORY_AUTHORIZATION")
    _require(comp["persisted_period_segment_evidence"].get("verification_mode") ==
             "READ_ONLY_PERSISTED_SEGMENT_QUERY", "SEGMENT_QUERY_MISSING")
    _require(report.get("legacy_case_segment_rows_read") == 0, "PERSISTED_LEGACY_SEGMENTS_DRIFT")

    packet = comp["source_visit_case_review_ledger"]
    records = packet["records"]
    _require(isinstance(records, list), "LEDGER_NOT_LIST")
    _require(len(records) == expected_cases == packet["record_count"], "LEDGER_CASE_COUNT")
    _require(packet.get("source") == "FROZEN_V1_NOT_CURRENT_WORKBOOK", "LEDGER_SOURCE_DRIFT")
    _require(packet.get("historical_writes_authorized") == 0, "LEDGER_AUTHORIZATION")
    _require(packet.get("case_level_review_only") is True, "LEDGER_REVIEW_ONLY")
    _require(packet.get("requires_current_source_or_specific_historical_authorization") is True,
             "LEDGER_HISTORICAL_SOURCE_GUARD")
    actual_digest = sha256(json.dumps(records, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    _require(packet.get("canonical_digest_sha256") == actual_digest, "LEDGER_DIGEST_DRIFT")
    seen_legacy: set[int] = set()
    seen_cases: set[str] = set()
    seen_outcomes: set[str] = set()
    statuses: Counter[str] = Counter()
    visits_per_status: Counter[str] = Counter()
    source_statuses: Counter[str] = Counter()
    lifecycle: Counter[str] = Counter()
    strata: Counter[str] = Counter()
    minutes_source_relation: Counter[str] = Counter()
    minutes_inspected_alias: Counter[str] = Counter()
    minutes_chronology: Counter[str] = Counter()
    visit_count = 0
    prior_id: int | None = None
    for record in records:
        identity = record["legacy_inspection_id"]
        _require(type(identity) is int and identity > 0 and identity not in seen_legacy,
                 "DUPLICATE_LEGACY_ID")
        _require(prior_id is None or identity > prior_id, "UNSORTED_LEGACY_ID")
        prior_id = identity
        seen_legacy.add(identity)
        _require(record.get("historical_write_authorized") is False, "ROW_AUTHORIZATION")
        for field, seen in (("case_id", seen_cases), ("outcome_id", seen_outcomes)):
            owner = record.get(field)
            if owner is not None:
                _require(isinstance(owner, str) and owner not in seen, "DUPLICATE_OWNER")
                seen.add(owner)
        source_visits = record["source_visits"]
        persisted = record["persisted_visits"]
        _sequence(source_visits, expected_consecutive=True)
        _sequence(persisted, expected_consecutive=False)
        visit_count += len(source_visits)
        status = record["admission_review_status"]
        statuses[status] += 1
        visits_per_status[status] += len(source_visits)
        source_statuses[f"{len(source_visits)}_VISITS:{record['source_status']}"] += 1
        lifecycle[record["lifecycle_freshness"]] += 1
        strata[record["source_visit_stratum"]] += 1
        minutes_source_relation[record["source_minutes_target_relation"]] += 1
        if record["source_minutes_inspected_alias"] != "SOURCE_MINUTES_NOT_SINGLE_DATE":
            minutes_inspected_alias[record["source_minutes_inspected_alias"]] += 1
        minutes_chronology[record["minutes_chronology_review"]] += 1
    _require(visit_count == expected_segments == packet["expected_segment_count"],
             "SOURCE_SEGMENT_COUNT")
    _require(dict(statuses) == comp["source_visit_restore_preview"]["status_counts"],
             "ADMISSION_COUNT_DRIFT")
    _require(dict(visits_per_status) ==
             comp["source_visit_restore_preview"]["expected_segment_counts_by_status"],
             "ADMISSION_SEGMENT_DRIFT")
    _require(dict(source_statuses) == comp["source_visit_sequence_inventory"]["status_counts"],
             "SOURCE_STATUS_DRIFT")
    _require(dict(lifecycle) ==
             comp["lifecycle_provenance_risk"]["independent_context_freshness"]["counts"],
             "LIFECYCLE_COUNT_DRIFT")
    _require(dict(strata) == comp["lifecycle_provenance_risk"]["visit_context_strata"],
             "STRATUM_COUNT_DRIFT")
    _require(dict(minutes_source_relation) ==
             comp["independent_source_minutes_lineage"]["minutes_source_target_counts"],
             "MINUTES_SOURCE_RELATION_DRIFT")
    _require(dict(minutes_inspected_alias) ==
             comp["independent_source_minutes_lineage"]["target_inspected_vs_source_minutes"],
             "MINUTES_INSPECTED_ALIAS_DRIFT")
    _require(dict(minutes_chronology) ==
             comp["independent_minutes_chronology"]["status_counts"],
             "MINUTES_CHRONOLOGY_DRIFT")
    return {
        "status": "V32_PRIVATE_CASE_REVIEW_QUALIFIED_READ_ONLY",
        "database": "gxp_legacy_rehearsal",
        "source_sha256": EXPECTED_SOURCE_SHA256,
        "case_review_count": len(records),
        "expected_source_segments": visit_count,
        "persisted_legacy_segments": 0,
        "ledger_sha256": actual_digest,
        "admission_review_status_counts": dict(sorted(statuses.items())),
        "lifecycle_freshness_counts": dict(sorted(lifecycle.items())),
        "source_visit_strata_counts": dict(sorted(strata.items())),
        "minutes_source_relation_counts": dict(sorted(minutes_source_relation.items())),
        "minutes_inspected_alias_counts": dict(sorted(minutes_inspected_alias.items())),
        "minutes_chronology_counts": dict(sorted(minutes_chronology.items())),
        "historical_writes_authorized": 0,
        "no_historical_repair_performed": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True,
                        help="Private full V32 JSON; never commit it")
    parser.add_argument("--expected-input-sha256", required=True,
                        help="Pin complete private report bytes")
    args = parser.parse_args()
    try:
        raw = args.input.read_bytes()
        _require(len(args.expected_input_sha256) == 64 and
                 sha256(raw).hexdigest() == args.expected_input_sha256.lower(),
                 "PRIVATE_REPORT_SHA_DRIFT")
        result = qualify(json.loads(raw))
    except Exception as exc:
        message = str(exc)
        if isinstance(exc, ValueError) and message.startswith("BLOCKED="):
            print(message if message[8:].replace("_", "").isalnum()
                  else "BLOCKED=PRIVATE_LEDGER_VALIDATION")
        else:
            print("BLOCKED=PRIVATE_LEDGER_VALIDATION")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
