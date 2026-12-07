"""Read-only diagnostic of historical scalar dates against the audited source.

Reports exact date relationships and whether a different source date *happens*
to match the stored scalar. A matching secondary source field is NOT proof
of ownership and never qualifies a segment write.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime
import json
from pathlib import Path
import subprocess

from backend.app.domain.inspection_periods import InspectionPeriodSourceState, parse_legacy_inspection_periods
from backend.app.domain.phase2_import import normalize_row, parse_dt, parse_int
from tools.backfill_inspection_outcome_periods import (
    CANONICAL_SNAPSHOT_SHA256,
    CANONICAL_WORKBOOK_SHA256,
    load_audited_snapshot_json,
)

SQL = """
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT CASE WHEN current_database() = 'gxp_legacy_rehearsal'
    AND current_setting('transaction_read_only') = 'on'
    THEN 'READ_ONLY_CONFIRMED' ELSE 'BLOCKED' END;
SELECT COALESCE(json_agg(json_build_object(
    'id', c.legacy_inspection_id,
    'start', to_char(o.inspected_on, 'YYYY-MM-DD'),
    'end', to_char(o.inspected_to_on, 'YYYY-MM-DD'),
    'state', o.inspection_period_state
) ORDER BY c.legacy_inspection_id, c.id::text, o.id::text), '[]'::json)::text
FROM "case" c
LEFT JOIN inspection_outcome o ON o.case_id = c.id;
ROLLBACK;
"""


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
    if value is None:
        return None
    raise ValueError("invalid database scalar date")


def _source_date(value):
    dt = parse_dt(str(value or ""))
    return None if dt is None else dt.date()


def classify_scalar(start, end, source_segments):
    """Non-eligible morphology classification; not a write authorization."""
    if len(source_segments) > 1:
        return "MULTI_VISIT_NO_SCALAR" if start is None and end is None else "MULTI_VISIT_SCALAR_REVIEW"
    if len(source_segments) != 1:
        raise ValueError("KNOWN source without a visit")
    seg = source_segments[0]
    a, b = seg.started_on, seg.ended_on
    if start == a and end == b:
        return "EXACT"
    if start == a and end is None:
        return "START_ONLY"
    if start is None and end is None:
        return "BOTH_NULL"
    if start == b and b != a and end is None:
        return "END_AS_START"
    if start != a and start != b and end is None:
        return "OTHER_START_END_NULL"
    return "OTHER_SCALAR_CONFLICT"


def analyze(source_rows, database_rows):
    source = {}
    for raw in source_rows:
        source_row = raw.get("__source_ktra", raw)
        if not isinstance(source_row, dict):
            raise ValueError("invalid source row")
        row = normalize_row(source_row)
        ident = parse_int(row.get("ID"))
        if ident is None or ident in source:
            raise ValueError("invalid or duplicate source legacy ID")
        source[ident] = row

    database = {}
    for raw in database_rows:
        if not isinstance(raw, dict):
            raise ValueError("invalid database row")
        ident = raw.get("id")
        if type(ident) is not int or ident not in source or ident in database:
            raise ValueError("missing/duplicate/non-source database legacy ID")
        if "start" not in raw or "end" not in raw:
            raise ValueError("missing scalar projection")
        database[ident] = raw
    if not database:
        raise ValueError("empty database population")
    states = Counter()
    statuses = Counter()
    other_source_dates = Counter()
    other_start_relative = Counter()
    delta_days = Counter()
    calendar_relationships = Counter()
    delta_bands = Counter()
    outlier_ids = defaultdict(list)
    state_by_morphology = Counter()
    examples = defaultdict(list)
    for ident, row in sorted(source.items()):
        raw = database.get(ident)
        parsed = parse_legacy_inspection_periods(row.get("inspected_at"))
        if raw is None:
            states["SOURCE_NOT_IN_DATABASE:" + parsed.state.value] += 1
            continue
        if parsed.state != InspectionPeriodSourceState.KNOWN:
            states["SOURCE_" + parsed.state.value] += 1
            continue
        start, end = _date(raw["start"]), _date(raw["end"])
        status = classify_scalar(start, end, parsed.segments)
        statuses[status] += 1
        state_by_morphology[status + ":" + str(raw.get("state"))] += 1
        if len(examples[status]) < 10:
            examples[status].append(ident)
        if status in {"END_AS_START", "OTHER_START_END_NULL"}:
            for field in ("submitted_at", "assessed_at"):
                date_field = _source_date(row.get(field))
                if date_field is not None and start == date_field:
                    other_source_dates[status + ":MATCH_" + field.upper()] += 1
            if status == "OTHER_START_END_NULL":
                segment = parsed.segments[0]
                delta = (start - segment.ended_on).days
                other_start_relative[
                    "AFTER_SOURCE_END" if delta > 0 else
                    "BEFORE_SOURCE_START" if start < segment.started_on
                    else "INSIDE_SOURCE_RANGE"
                ] += 1
                delta_days[str(delta)] += 1
                absolute = abs(delta)
                band = (
                    "1_TO_7_DAYS" if absolute <= 7 else
                    "8_TO_31_DAYS" if absolute <= 31 else
                    "32_TO_90_DAYS" if absolute <= 90 else
                    "91_TO_365_DAYS" if absolute <= 365 else
                    "OVER_365_DAYS"
                )
                delta_bands[band] += 1
                if absolute > 90:
                    outlier_ids[band].append(ident)
                # These are diagnostics about date text, not repair heuristics.
                # A swapped day/month only counts when both are actual dates.
                if start.year == segment.ended_on.year:
                    calendar_relationships["SAME_END_YEAR"] += 1
                if start.day == segment.ended_on.day:
                    calendar_relationships["SAME_END_DAY_OF_MONTH"] += 1
                if start.month == segment.ended_on.month:
                    calendar_relationships["SAME_END_MONTH"] += 1
                if (segment.ended_on.day <= 12 and segment.ended_on.month <= 12
                        and start.year == segment.ended_on.year
                        and start.month == segment.ended_on.day
                        and start.day == segment.ended_on.month):
                    calendar_relationships["POSSIBLE_DAY_MONTH_SWAP"] += 1
    if sum(delta_days.values()) != statuses["OTHER_START_END_NULL"]:
        raise ValueError("scalar delta classification is incomplete")
    if sum(delta_bands.values()) != statuses["OTHER_START_END_NULL"]:
        raise ValueError("scalar delta bands do not partition all records")
    return {
        "source_rows": len(source),
        "database_rows": len(database),
        "status_counts": dict(sorted(statuses.items())),
        "source_state_counts": dict(sorted(states.items())),
        "secondary_source_date_matches": dict(sorted(other_source_dates.items())),
        "other_scalar_relation": dict(sorted(other_start_relative.items())),
        "other_scalar_delta_bands": dict(sorted(delta_bands.items())),
        "other_scalar_outlier_ids": {k: sorted(v) for k, v in sorted(outlier_ids.items())},
        "morphology_by_stored_period_state": dict(sorted(state_by_morphology.items())),
        "other_scalar_delta_days_from_source_end": dict(
            sorted(delta_days.items(), key=lambda item: int(item[0]))),
        "other_scalar_calendar_relationships": dict(sorted(calendar_relationships.items())),
        "sample_ids": dict(sorted(examples.items())),
        "database_mutated": False,
        "write_eligibility_assessed": False,
    }


def fetch_rehearsal_rows():
    cmd = [
        "gcloud", "compute", "ssh", "gxp-web-prod",
        "--project=gxp-qlcl-vm", "--zone=asia-southeast1-a",
        "--tunnel-through-iap", "--quiet",
        "--command=sudo -n -u postgres psql -X -q -t -A -v ON_ERROR_STOP=1 -d gxp_legacy_rehearsal",
    ]
    result = subprocess.run(cmd, input=SQL, text=True, capture_output=True, timeout=180, check=False)
    if result.returncode != 0:
        raise RuntimeError("IAP/READ_ONLY query failed: " + result.stderr[-700:])
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if len(lines) != 2 or lines[0] != "READ_ONLY_CONFIRMED":
        raise RuntimeError("read-only PostgreSQL evidence absent or malformed")
    rows = json.loads(lines[1])
    if not isinstance(rows, list):
        raise ValueError("database result must be an array")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args()
    snapshot = load_audited_snapshot_json(
        args.snapshot, expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256)
    result = analyze(snapshot["legacy_rows"], fetch_rehearsal_rows())
    result["snapshot_sha256"] = snapshot["file_integrity_sha256"]
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
