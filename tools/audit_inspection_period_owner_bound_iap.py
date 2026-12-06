"""Source/owner-bound rehearsal period plan via read-only IAP and the canonical planner.

No database credentials, no snapshot upload and no writes. The output is a
summary only: private source visits and canonical UUIDs remain in memory.
This is a *candidate* audit, not migration approval or a transactional proof
of suitability at a later write time.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from tools.backfill_inspection_outcome_periods import (
    CANONICAL_SNAPSHOT_SHA256,
    CANONICAL_WORKBOOK_SHA256,
    load_audited_snapshot_json,
)
from tools.plan_inspection_period_segment_reconciliation import plan_segments

SQL = """
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT CASE WHEN current_database() = 'gxp_legacy_rehearsal'
  AND current_setting('transaction_read_only') = 'on'
THEN 'READ_ONLY_CONFIRMED' ELSE 'BLOCKED' END;
SELECT json_build_object(
  'cases', (
    SELECT coalesce(json_agg(json_build_object(
      'id', c.id::text, 'legacy_inspection_id', c.legacy_inspection_id
    ) ORDER BY c.id::text), '[]'::json) FROM "case" c
  ),
  'mappings', (
    SELECT coalesce(json_agg(json_build_object(
      'entity_type', m.entity_type::text, 'legacy_id', m.legacy_id,
      'target_table', m.target_table, 'target_entity_id', m.target_entity_id
    ) ORDER BY m.id::text), '[]'::json)
    FROM legacy_id_map m WHERE m.target_table = 'case'
  ),
  'outcomes', (
    SELECT coalesce(json_agg(json_build_object(
      'id', o.id::text, 'case_id', o.case_id,
      'inspected_on', to_char(o.inspected_on, 'YYYY-MM-DD'),
      'inspected_to_on', to_char(o.inspected_to_on, 'YYYY-MM-DD'),
      'inspection_period_state', o.inspection_period_state
    ) ORDER BY o.id::text), '[]'::json)
    FROM inspection_outcome o
  ),
  'segments', (
    SELECT coalesce(json_agg(json_build_object(
      'inspection_outcome_id', s.inspection_outcome_id,
      'ordinal', s.ordinal,
      'started_on', to_char(s.started_on, 'YYYY-MM-DD'),
      'ended_on', to_char(s.ended_on, 'YYYY-MM-DD')
    ) ORDER BY s.inspection_outcome_id, s.ordinal), '[]'::json)
    FROM inspection_period_segment s
  )
)::text;
ROLLBACK;
"""


def owner_projection(payload):
    if not isinstance(payload, dict) or set(payload) != {
        "cases", "mappings", "outcomes", "segments",
    }:
        raise ValueError("incorrect owner projection shape")
    for name in payload:
        if not isinstance(payload[name], list):
            raise ValueError("invalid projection table: " + name)

    by_case = {}
    for case in payload["cases"]:
        key = str(case["id"])
        if key in by_case:
            raise ValueError("duplicate canonical Case")
        by_case[key] = {
            "id": key,
            "legacy_inspection_id": case["legacy_inspection_id"],
            "legacy_lineage": [],
            "outcomes": [],
        }
    orphan_mappings = 0
    for row in payload["mappings"]:
        owner = by_case.get(str(row["target_entity_id"]))
        if owner is None:
            orphan_mappings += 1
            continue
        owner["legacy_lineage"].append(row)

    outcomes = {}
    orphan_outcomes = 0
    for row in payload["outcomes"]:
        key = str(row["id"])
        if key in outcomes:
            raise ValueError("duplicate Outcome UUID")
        owner = by_case.get(str(row["case_id"]))
        if owner is None:
            orphan_outcomes += 1
            continue
        outcome = {
            "id": key,
            "inspected_on": row["inspected_on"],
            "inspected_to_on": row["inspected_to_on"],
            "inspection_period_state": row["inspection_period_state"],
            "inspection_period_segments": [],
        }
        owner["outcomes"].append(outcome)
        outcomes[key] = outcome
    orphan_segments = 0
    for row in payload["segments"]:
        outcome = outcomes.get(str(row["inspection_outcome_id"]))
        if outcome is None:
            orphan_segments += 1
            continue
        outcome["inspection_period_segments"].append({
            "ordinal": row["ordinal"],
            "started_on": row["started_on"],
            "ended_on": row["ended_on"],
        })
    for outcome in outcomes.values():
        outcome["inspection_period_segments"].sort(key=lambda x: x["ordinal"])
    if orphan_mappings or orphan_outcomes or orphan_segments:
        raise ValueError(
            "orphan Case/Outcome/Segment links; owner projection is unsafe"
        )
    return list(by_case.values())


def candidate_summary(source_rows, payload):
    canonical = owner_projection(payload)
    plan = plan_segments(source_rows, canonical)
    if plan.get("database_mutated") is not False:
        raise ValueError("plan unexpectedly mutated database")
    status = Counter(r["status"] for r in plan["records"])
    state = Counter(r["source_state"] for r in plan["records"])
    candidate_names = {
        "CANDIDATE_SINGLE_SOURCE_VERIFIED",
        "CANDIDATE_MULTI_SOURCE_VERIFIED",
    }
    candidates = [r for r in plan["records"] if r["status"] in candidate_names]
    status_by_state = Counter(
        (r["status"], r["source_state"]) for r in plan["records"]
    )
    # Independent source/date-shape accounting: a candidate is never promoted
    # by the morphology classifier, which runs only after the canonical
    # owner-bound planner has already qualified it.
    single_evidence = Counter()
    expected_segment_count = 0
    for rec in candidates:
        visits = rec["source_visits"]
        expected_segment_count += len(visits)
        if rec["status"] == "CANDIDATE_MULTI_SOURCE_VERIFIED":
            if len(visits) <= 1:
                raise ValueError("multi candidate has insufficient visits")
            if rec.get("observed_scalar_start") is not None or rec.get("observed_scalar_end") is not None:
                raise ValueError("multi candidate retains scalar")
            continue
        if len(visits) != 1:
            raise ValueError("single candidate has incorrect visit count")
        start = rec.get("observed_scalar_start")
        end = rec.get("observed_scalar_end")
        expected_start = visits[0]["started_on"]
        expected_end = visits[0]["ended_on"]
        if start == expected_start and end == expected_end:
            single_evidence["EXACT"] += 1
        elif start == expected_start and end is None:
            single_evidence["START_ONLY"] += 1
        elif start is None and end is None:
            single_evidence["BOTH_NULL"] += 1
        else:
            raise ValueError("candidate scalar evidence does not match source")
    if sum(single_evidence.values()) != sum(
        r["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED" for r in candidates
    ):
        raise ValueError("candidate morphology accounting mismatch")
    if sum(status.values()) != len(source_rows):
        raise ValueError("planner row count mismatch")
    if len(candidates) != plan["summary"]["segment_insert_candidates"]:
        raise ValueError("planner candidate count mismatch")
    # Canonical stable candidate fingerprint ties a *specific* read-only
    # observed owner, visits, scalar and source-owned state together.
    # It detects changes that preserve the aggregate counts. Neither the
    # fingerprint nor the candidate status authorizes a database write.
    evidence = [{
        "legacy_inspection_id": rec["legacy_inspection_id"],
        "case_id": rec["case_id"],
        "outcome_id": rec["outcome_id"],
        "status": rec["status"],
        "source_visits": rec["source_visits"],
        "observed_scalar_start": rec["observed_scalar_start"],
        "observed_scalar_end": rec["observed_scalar_end"],
        "observed_period_state": rec["observed_period_state"],
    } for rec in sorted(candidates, key=lambda r: r["legacy_inspection_id"])]
    evidence_bytes = json.dumps(
        evidence, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    candidate_evidence_sha256 = sha256(evidence_bytes).hexdigest()
    return {
        "source_rows": len(source_rows),
        "canonical_case_rows": len(canonical),
        "legacy_id_map_case_rows": len(payload["mappings"]),
        "inspection_outcome_rows": len(payload["outcomes"]),
        "inspection_segment_rows": len(payload["segments"]),
        "statuses": dict(sorted(status.items())),
        "source_states": dict(sorted(state.items())),
        "status_by_source_state": {
            status + ":" + state: count
            for (status, state), count in sorted(status_by_state.items())
        },
        "single_candidate_scalar_evidence": dict(sorted(single_evidence.items())),
        "candidate_source_segment_count": expected_segment_count,
        "candidate_evidence_sha256": candidate_evidence_sha256,
        "candidate_evidence_schema": "gxp-period-candidate-evidence/v1",
        "candidate_single_count": sum(
            r["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED" for r in candidates
        ),
        "candidate_multi_count": sum(
            r["status"] == "CANDIDATE_MULTI_SOURCE_VERIFIED" for r in candidates
        ),
        "candidate_single_id_sample": sorted(
            r["legacy_inspection_id"] for r in candidates
            if r["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED"
        )[:20],
        "candidate_multi_id_sample": sorted(
            r["legacy_inspection_id"] for r in candidates
            if r["status"] == "CANDIDATE_MULTI_SOURCE_VERIFIED"
        )[:20],
        "write_authorized": False,
        "database_mutated": False,
    }


def fetch_owner_tables_via_iap():
    cmd = [
        "gcloud", "compute", "ssh", "gxp-web-prod",
        "--project=gxp-qlcl-vm", "--zone=asia-southeast1-a",
        "--tunnel-through-iap", "--quiet",
        "--command=sudo -n -u postgres psql -X -q -t -A -v ON_ERROR_STOP=1 -d gxp_legacy_rehearsal",
    ]
    result = subprocess.run(cmd, input=SQL, text=True,
                            capture_output=True, timeout=180, check=False)
    if result.returncode != 0:
        raise RuntimeError("IAP SELECT failed: " + result.stderr[-700:])
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if len(lines) != 2 or lines[0] != "READ_ONLY_CONFIRMED":
        raise RuntimeError("READ ONLY transaction was not verified")
    return json.loads(lines[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args()
    snapshot = load_audited_snapshot_json(
        args.snapshot, expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256,
    )
    summary = candidate_summary(snapshot["legacy_rows"], fetch_owner_tables_via_iap())
    summary["snapshot_sha256"] = snapshot["file_integrity_sha256"]
    print(json.dumps(summary, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
