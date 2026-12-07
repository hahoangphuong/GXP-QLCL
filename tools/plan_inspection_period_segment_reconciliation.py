"""Read-only, source-bound audit of missing canonical inspection-period segments.

Never creates periods from compatibility scalar dates, decisions or minutes.
Requires the audited immutable legacy snapshot and a read-only rehearsal DB.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime
import json
import os
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.domain.inspection_periods import InspectionPeriodSourceState, parse_legacy_inspection_periods
from backend.app.db.models.phase1 import Case, LegacyIdMap, InspectionOutcome, InspectionPeriodSegment
from backend.app.domain.phase2_import import normalize_row, parse_int
from tools.backfill_inspection_outcome_periods import (
    CANONICAL_WORKBOOK_SHA256, CANONICAL_SNAPSHOT_SHA256,
    _case_record, load_audited_snapshot_json,
)
from tools.plan_inspection_case_lifecycle_reconciliation import (
    _resolve_case_identity, build_engine, require_rehearsal_database,
)


def _date(value):
    if isinstance(value, datetime):
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def plan_segments(legacy_rows, canonical_cases):
    """Return diagnostics only, preserving the source order of every visit."""
    seen = set()
    records = []
    for raw in legacy_rows:
        raw_source = raw.get("__source_ktra", raw)
        if not isinstance(raw_source, dict):
            raise ValueError("invalid db.ktra source structure")
        row = normalize_row(raw_source)
        legacy_id = parse_int(row.get("ID"))
        if legacy_id is None or legacy_id in seen:
            raise ValueError("invalid or duplicate db.ktra legacy ID")
        seen.add(legacy_id)
        parsed = parse_legacy_inspection_periods(row.get("inspected_at"))
        rec = {"legacy_inspection_id": legacy_id, "source_state": parsed.state.value,
               "status": None, "case_id": None, "outcome_id": None,
               "source_visits": [], "current_visits": []}
        records.append(rec)
        if parsed.state != InspectionPeriodSourceState.KNOWN or not parsed.segments:
            rec["status"] = "BLOCKED_SOURCE_UNRESOLVED"
            continue
        expected = [(s.ordinal, s.started_on, s.ended_on) for s in parsed.segments]
        rec["source_visits"] = [
            {"ordinal": n, "started_on": a.isoformat(), "ended_on": b.isoformat()}
            for n, a, b in expected
        ]
        identity, matches = _resolve_case_identity(legacy_id, canonical_cases)
        if identity != "MATCHED" or len(matches) != 1:
            rec["status"] = "BLOCKED_CASE_IDENTITY"
            continue
        case = matches[0]
        rec["case_id"] = str(case["id"])
        outcomes = case.get("outcomes") or []
        if len(outcomes) != 1:
            rec["status"] = "BLOCKED_OUTCOME_CARDINALITY"
            continue
        outcome = outcomes[0]
        rec["outcome_id"] = str(outcome["id"])
        # These are evidence from the exact owner-bound preview, not inferred
        # from the source. They must remain unchanged at the future write gate.
        raw_start, raw_end = outcome.get("inspected_on"), outcome.get("inspected_to_on")
        observed_start, observed_end = _date(raw_start), _date(raw_end)
        rec["observed_scalar_start"] = (
            observed_start.isoformat() if observed_start is not None else None)
        rec["observed_scalar_end"] = (
            observed_end.isoformat() if observed_end is not None else None)
        rec["observed_period_state"] = outcome.get("inspection_period_state")
        current = outcome.get("inspection_period_segments") or []
        actual = []
        for item in current:
            a, b, ordinal = _date(item.get("started_on")), _date(item.get("ended_on")), item.get("ordinal")
            if type(ordinal) is not int or ordinal < 1 or a is None or b is None or a > b:
                rec["status"] = "BLOCKED_INVALID_CANONICAL_SEGMENT"
                break
            actual.append((ordinal, a, b))
        if rec["status"] is not None:
            continue
        rec["current_visits"] = [
            {"ordinal": n, "started_on": a.isoformat(), "ended_on": b.isoformat()}
            for n, a, b in actual
        ]
        if actual:
            if actual != expected:
                rec["status"] = "CONFLICT_CANONICAL_SEGMENTS"
                continue
            # Existing ordered segments only count as an idempotent match when
            # their compatibility mirror and source-owned state also agree.
            raw_start, raw_end = outcome.get("inspected_on"), outcome.get("inspected_to_on")
            start, end = _date(raw_start), _date(raw_end)
            if outcome.get("inspection_period_state") != "KNOWN":
                rec["status"] = "BLOCKED_SEGMENT_STATE_DRIFT"
            elif (raw_start is not None and start is None) or (raw_end is not None and end is None):
                rec["status"] = "BLOCKED_INVALID_SCALAR_DATE"
            elif len(expected) == 1:
                rec["status"] = ("ALREADY_MATCHES"
                    if start == expected[0][1] and end == expected[0][2]
                    else "BLOCKED_SCALAR_SEGMENT_DRIFT")
            else:
                rec["status"] = ("ALREADY_MATCHES" if start is None and end is None
                                  else "BLOCKED_SCALAR_SEGMENT_DRIFT")
            continue
        if outcome.get("inspection_period_state") not in (None, "KNOWN"):
            rec["status"] = "BLOCKED_SOURCE_OWNED_STATE"
            continue
        raw_start, raw_end = outcome.get("inspected_on"), outcome.get("inspected_to_on")
        start, end = _date(raw_start), _date(raw_end)
        if (raw_start is not None and start is None) or (raw_end is not None and end is None):
            rec["status"] = "BLOCKED_INVALID_SCALAR_DATE"
        elif (start is None and end is not None) or (start is not None and end is not None and start > end):
            rec["status"] = "CONFLICT_SCALAR_DATE"
        elif len(expected) == 1:
            _, source_start, source_end = expected[0]
            if start is not None and start != source_start:
                # Preserve the source/state conflict; diagnosing a legacy
                # scalar as equal to the *end* is not permission to rewrite it.
                rec["status"] = "CONFLICT_SCALAR_DATE"
                rec["scalar_conflict_morphology"] = (
                    "SCALAR_START_EQUALS_SOURCE_END"
                    if start == source_end and source_start != source_end and end is None
                    else "SCALAR_START_DIFFERENT_END_NULL"
                    if end is None else "SCALAR_START_DIFFERENT_END_PRESENT"
                )
            elif end is not None and end != source_end:
                rec["status"] = "CONFLICT_SCALAR_DATE"
                rec["scalar_conflict_morphology"] = "SCALAR_END_DIFFERENT"
            else:
                rec["status"] = "CANDIDATE_SINGLE_SOURCE_VERIFIED"
        else:
            rec["status"] = ("CANDIDATE_MULTI_SOURCE_VERIFIED" if start is None and end is None
                             else "BLOCKED_MULTI_WITH_SCALAR")
    counts = dict(sorted(Counter(item["status"] for item in records).items()))
    morphology = dict(sorted(Counter(item["scalar_conflict_morphology"]
        for item in records if "scalar_conflict_morphology" in item).items()))
    eligible = {"CANDIDATE_SINGLE_SOURCE_VERIFIED", "CANDIDATE_MULTI_SOURCE_VERIFIED"}
    return {"schema_version": "inspection-period-segment-source-plan/v1",
            "database_mutated": False,
            "summary": {"rows": len(records), "statuses": counts,
                        "scalar_conflict_morphology": morphology,
                        "segment_insert_candidates": sum(r["status"] in eligible for r in records),
                        "unresolved": sum(r["status"] not in eligible | {"ALREADY_MATCHES"} for r in records)},
            "records": records}



def _bulk_case_projection(session: Session):
    """Four SELECTs instead of a per-Case N+1 loop on the small rehearsal VM."""
    cases = list(session.scalars(select(Case).order_by(Case.id)))
    mappings = list(session.scalars(select(LegacyIdMap).where(LegacyIdMap.target_table == "case")))
    outcomes = list(session.scalars(select(InspectionOutcome)))
    segments = list(session.scalars(
        select(InspectionPeriodSegment).order_by(
            InspectionPeriodSegment.inspection_outcome_id, InspectionPeriodSegment.ordinal)))
    mappings_by_case = {}
    for mapping in mappings:
        mappings_by_case.setdefault(mapping.target_entity_id, []).append(mapping)
    outcomes_by_case = {}
    for outcome in outcomes:
        outcomes_by_case.setdefault(outcome.case_id, []).append(outcome)
    segments_by_outcome = {}
    for segment in segments:
        segments_by_outcome.setdefault(segment.inspection_outcome_id, []).append(segment)
    result = []
    for case in cases:
        owned_outcomes = outcomes_by_case.get(case.id, [])
        owned_segments = [
            segment for outcome in owned_outcomes
            for segment in segments_by_outcome.get(outcome.id, [])
        ]
        result.append(_case_record(
            case, mappings_by_case.get(case.id, []), owned_outcomes, owned_segments))
    return result


def run_readonly(database_url, snapshot):
    require_rehearsal_database(database_url)
    engine = build_engine(database_url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(text("SET TRANSACTION READ ONLY"))
                if connection.execute(text("SELECT current_database()")).scalar_one() != "gxp_legacy_rehearsal":
                    raise RuntimeError("wrong database")
                if str(connection.execute(text("SHOW transaction_read_only")).scalar_one()).lower() != "on":
                    raise RuntimeError("read-only transaction not established")
                session = Session(bind=connection, autoflush=False)
                try:
                    result = plan_segments(snapshot["legacy_rows"], _bulk_case_projection(session))
                finally:
                    session.close()
                result["source_snapshot_sha256"] = snapshot["file_integrity_sha256"]
                result["source_workbook_sha256"] = snapshot["provenance"]["source_workbook_sha256"]
                return result
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--expected-workbook-sha256", default=CANONICAL_WORKBOOK_SHA256)
    parser.add_argument("--expected-snapshot-sha256", default=CANONICAL_SNAPSHOT_SHA256)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    snapshot = load_audited_snapshot_json(
        args.snapshot,
        expected_workbook_sha256=args.expected_workbook_sha256,
        expected_snapshot_sha256=args.expected_snapshot_sha256)
    result = run_readonly(args.database_url, snapshot)
    # Per-case dates are sensitive source evidence: create privately, never overwrite.
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as destination:
        destination.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"summary": result["summary"], "output": str(args.output)}, sort_keys=True))


if __name__ == "__main__":
    main()
