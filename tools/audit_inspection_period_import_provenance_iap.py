"""READ-ONLY aggregate provenance probes of rehearsal inspection owners.

Reports time-window distributions only; does not expose IDs, actors, events'
payload, individual timestamps or raw database rows. Timestamps and audit rows
are circumstantial evidence, not proof of an importer version.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

EXPECTED_DB = "gxp_legacy_rehearsal"
SQL = r"""
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout='30s';
SET LOCAL lock_timeout='5s';
SELECT CASE WHEN current_database() = 'gxp_legacy_rehearsal'
                 AND current_setting('transaction_read_only') = 'on'
       THEN 'READ_ONLY_CONFIRMED' ELSE 'BLOCKED' END;
WITH outcomes AS (
  SELECT to_char(created_at AT TIME ZONE 'UTC','YYYY-MM-DD') AS created_day,
         count(*)::int AS n
  FROM inspection_outcome GROUP BY 1
),
outcome_updates AS (
  SELECT to_char(updated_at AT TIME ZONE 'UTC','YYYY-MM-DD') AS updated_day,
         count(*)::int AS n,
         count(*) FILTER (WHERE updated_at > created_at + interval '1 second')::int AS later_updates
  FROM inspection_outcome GROUP BY 1
),
cases AS (
  SELECT to_char(created_at AT TIME ZONE 'UTC','YYYY-MM-DD') AS created_day,
         count(*)::int AS n FROM "case" GROUP BY 1
),
audit AS (
  SELECT to_char(created_at AT TIME ZONE 'UTC','YYYY-MM-DD') AS observed_day,
         action, entity_type, count(*)::int AS n
  FROM audit_event
  WHERE lower(action) LIKE '%import%'
     OR lower(entity_type) LIKE '%import%'
     OR lower(action) LIKE '%migration%'
     OR lower(entity_type) LIKE '%migration%'
  GROUP BY 1,2,3
)
SELECT json_build_object(
 'database',current_database(),
 'inspection_outcome_count',(SELECT count(*) FROM inspection_outcome),
 'canonical_case_count',(SELECT count(*) FROM "case"),
 'legacy_case_mapping_count',(SELECT count(*) FROM legacy_id_map WHERE target_table='case'),
 'segment_count',(SELECT count(*) FROM inspection_period_segment),
 'audit_total',(SELECT count(*) FROM audit_event),
 'audit_import_or_migration_total',(SELECT coalesce(sum(n),0) FROM audit),
 'inspection_outcome_created_utc_day', (SELECT coalesce(json_agg(json_build_object('day',created_day,'count',n) ORDER BY created_day),'[]'::json) FROM outcomes),
 'inspection_outcome_updated_utc_day', (SELECT coalesce(json_agg(json_build_object('day',updated_day,'count',n,'later_updates',later_updates) ORDER BY updated_day),'[]'::json) FROM outcome_updates),
 'case_created_utc_day',(SELECT coalesce(json_agg(json_build_object('day',created_day,'count',n) ORDER BY created_day),'[]'::json) FROM cases),
 'audit_import_migration_aggregate',(SELECT coalesce(json_agg(json_build_object('day',observed_day,'action',action,'entity_type',entity_type,'count',n) ORDER BY observed_day,action,entity_type),'[]'::json) FROM audit)
)::text;
ROLLBACK;
"""


class ProvenanceError(RuntimeError):
    pass


def _guard(ok, tag):
    if not ok:
        raise ProvenanceError("BLOCKED=PROVENANCE_" + tag)


def parse_read_only_result(lines, *, expected_cases=1496,
                           expected_outcomes=1496, expected_segments=0,
                           expected_mappings=1496):
    nonempty = [line.strip() for line in lines if line.strip()]
    _guard(len(nonempty) == 2 and nonempty[0] == "READ_ONLY_CONFIRMED",
           "READ_ONLY_UNCONFIRMED")
    result = json.loads(nonempty[1])
    _guard(type(result) is dict and result.get("database") == EXPECTED_DB,
           "WRONG_DATABASE")
    for field, expected in (
        ("canonical_case_count", expected_cases),
        ("inspection_outcome_count", expected_outcomes),
        ("legacy_case_mapping_count", expected_mappings),
        ("segment_count", expected_segments),
    ):
        _guard(type(result.get(field)) is int and result[field] == expected,
               "OWNER_POPULATION_DRIFT")
    for name, amount_key in (
        ("inspection_outcome_created_utc_day", "inspection_outcome_count"),
        ("case_created_utc_day", "canonical_case_count"),
    ):
        data = result.get(name)
        _guard(isinstance(data, list)
               and sum(d["count"] for d in data) == result[amount_key],
               "DATE_PARTITION_DRIFT")
    updated = result.get("inspection_outcome_updated_utc_day")
    _guard(isinstance(updated, list)
           and sum(d["count"] for d in updated) ==
           result["inspection_outcome_count"], "UPDATE_PARTITION_DRIFT")
    _guard(all(type(d["later_updates"]) is int and
               0 <= d["later_updates"] <= d["count"] for d in updated),
           "UPDATE_PARTITION_DRIFT")
    audit = result.get("audit_import_migration_aggregate")
    _guard(isinstance(audit, list) and
           sum(d["count"] for d in audit) ==
           result.get("audit_import_or_migration_total"),
           "AUDIT_PARTITION_DRIFT")
    _guard(type(result.get("audit_total")) is int
           and result["audit_total"] >= result["audit_import_or_migration_total"],
           "AUDIT_PARTITION_DRIFT")
    # Never call creation/update day coincidence evidence of a proven writer.
    return {
        "schema_version": "gxp-inspection-period-readonly-provenance/v1",
        "database": EXPECTED_DB,
        "owner_population_baseline": "MATCHED",
        "inspection_outcome_count": result["inspection_outcome_count"],
        "canonical_case_count": result["canonical_case_count"],
        "legacy_case_mapping_count": result["legacy_case_mapping_count"],
        "segment_count": result["segment_count"],
        "audit_total": result["audit_total"],
        "audit_import_or_migration_total": result["audit_import_or_migration_total"],
        "inspection_outcome_created_utc_day": result["inspection_outcome_created_utc_day"],
        "inspection_outcome_updated_utc_day": updated,
        "case_created_utc_day": result["case_created_utc_day"],
        "audit_import_migration_aggregate": audit,
        "historical_importer_commit_confirmed": False,
        "scalar_write_root_cause_confirmed": False,
        "write_authorized": False,
        "database_mutated": False,
    }


def fetch_rehearsal_aggregate():
    cmd = [
        "gcloud", "compute", "ssh", "gxp-web-prod",
        "--project=gxp-qlcl-vm", "--zone=asia-southeast1-a",
        "--tunnel-through-iap", "--quiet",
        "--command=sudo -n -u postgres psql -X -q -t -A -v ON_ERROR_STOP=1 -d gxp_legacy_rehearsal",
    ]
    completed = subprocess.run(
        cmd, input=SQL, text=True, capture_output=True, timeout=180, check=False)
    if completed.returncode:
        raise ProvenanceError("BLOCKED=PROVENANCE_IAP_QUERY_FAILED")
    return completed.stdout.splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    args = parser.parse_args()
    try:
        with open(args.baseline, encoding="utf-8") as file:
            baseline = json.load(file)
        _guard(baseline.get("schema_version") ==
               "gxp-period-rehearsal-readonly-baseline/v1"
               and baseline.get("database_name") == EXPECTED_DB
               and baseline.get("write_authorized") is False,
               "BASELINE_MISMATCH")
        counts = baseline["counts"]
        result = parse_read_only_result(
            fetch_rehearsal_aggregate(),
            expected_cases=counts["canonical_case_rows"],
            expected_outcomes=counts["inspection_outcome_rows"],
            expected_mappings=counts["legacy_id_map_case_rows"],
            expected_segments=counts["inspection_segment_rows"])
    except Exception as exc:
        if isinstance(exc, ProvenanceError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PROVENANCE_FAILED:" + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
