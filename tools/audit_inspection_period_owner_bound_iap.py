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


def _canonical_sha256(value):
    """Stable JSON encoding for read-only evidence digests."""
    return sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()


def verify_expected_evidence_digest(summary, expected, field):
    """An exact read-only drift gate, never a migration approval."""
    allowed = {
        "candidate_evidence_sha256": "CANDIDATE",
        "owner_evidence_sha256": "OWNER",
        "all_plan_evidence_sha256": "ALL_PLAN",
    }
    if field not in allowed:
        raise ValueError("unsupported digest field")
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError("expected digest must be exactly 64 hex characters")
    try:
        int(expected, 16)
    except ValueError as exc:
        raise ValueError("expected digest is not hexadecimal") from exc
    if summary[field] != expected.lower():
        raise RuntimeError("BLOCKED=" + allowed[field] + "_EVIDENCE_DRIFT")
    return True


def verify_expected_candidate_digest(summary, expected):
    """Backward-compatible candidate drift gate."""
    return verify_expected_evidence_digest(
        summary, expected, "candidate_evidence_sha256")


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
    candidate_evidence_sha256 = _canonical_sha256(evidence)
    # The candidate digest intentionally excludes blocked records. Track all
    # canonical owner rows AND all source-based planner statuses independently
    # so a conflict can drift while the 526 qualified candidates stay intact.
    # No raw business text, dates or canonical UUIDs are printed.
    owner_evidence = [{
        "id": case["id"],
        "legacy_inspection_id": case["legacy_inspection_id"],
        "legacy_lineage": sorted(case["legacy_lineage"], key=lambda row: (
            str(row.get("entity_type")), str(row.get("legacy_id")),
            str(row.get("target_table")), str(row.get("target_entity_id")))),
        "outcomes": sorted(case["outcomes"], key=lambda row: str(row["id"])),
    } for case in sorted(canonical, key=lambda row: str(row["id"]))]
    all_plan_evidence = [{
        "legacy_inspection_id": rec["legacy_inspection_id"],
        "source_state": rec["source_state"],
        "status": rec["status"],
        "case_id": rec["case_id"],
        "outcome_id": rec["outcome_id"],
        "source_visits": rec["source_visits"],
        "current_visits": rec["current_visits"],
        "scalar_conflict_morphology": rec.get("scalar_conflict_morphology"),
        "observed_scalar_start": rec.get("observed_scalar_start"),
        "observed_scalar_end": rec.get("observed_scalar_end"),
        "observed_period_state": rec.get("observed_period_state"),
    } for rec in sorted(plan["records"], key=lambda row: row["legacy_inspection_id"])]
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
        "owner_evidence_sha256": _canonical_sha256(owner_evidence),
        "all_plan_evidence_sha256": _canonical_sha256(all_plan_evidence),
        "complete_evidence_schema": "gxp-period-complete-evidence/v1",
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


def verify_rehearsal_baseline(summary, baseline):
    """Compare every pinned read-only receipt; no migration permission."""
    if not isinstance(baseline, dict) or baseline.get("schema_version") != (
        "gxp-period-rehearsal-readonly-baseline/v1"
    ):
        raise ValueError("unsupported rehearsal baseline schema")
    if baseline.get("database_name") != "gxp_legacy_rehearsal":
        raise ValueError("baseline target is not rehearsal")
    if baseline.get("write_authorized") is not False:
        raise ValueError("a read-only baseline cannot authorize a write")
    if baseline.get("source_snapshot_sha256") != CANONICAL_SNAPSHOT_SHA256:
        raise ValueError("baseline source snapshot differs from audited source")
    if summary.get("snapshot_sha256") != CANONICAL_SNAPSHOT_SHA256:
        raise RuntimeError("BLOCKED=SOURCE_SNAPSHOT_DRIFT")
    for field in (
        "candidate_evidence_sha256", "owner_evidence_sha256",
        "all_plan_evidence_sha256",
    ):
        verify_expected_evidence_digest(summary, baseline.get(field), field)
    required_counts = {
        "source_rows", "canonical_case_rows", "legacy_id_map_case_rows",
        "inspection_outcome_rows", "inspection_segment_rows",
        "candidate_single_count", "candidate_multi_count",
        "candidate_source_segment_count",
    }
    counts = baseline.get("counts")
    if not isinstance(counts, dict) or set(counts) != required_counts:
        raise ValueError("baseline count contract incomplete or unknown")
    for field in sorted(required_counts):
        expected = counts[field]
        if type(expected) is not int or summary.get(field) != expected:
            raise RuntimeError("BLOCKED=BASELINE_COUNT_DRIFT:" + field)
    for field in ("statuses", "single_candidate_scalar_evidence"):
        if summary.get(field) != baseline.get(field):
            raise RuntimeError("BLOCKED=BASELINE_STATUS_DRIFT:" + field)
    if summary.get("write_authorized") is not False or summary.get("database_mutated") is not False:
        raise RuntimeError("BLOCKED=BASELINE_READONLY_INVARIANT")
    return True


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
    parser.add_argument(
        "--expect-baseline-file", type=Path,
        help="Read-only pinned rehearsal receipt; compare all SHA256 and counts.",
    )
    parser.add_argument(
        "--expect-candidate-evidence-sha256",
        help="Optional exact known candidate digest; fail closed on drift.",
    )
    parser.add_argument(
        "--expect-owner-evidence-sha256",
        help="Optional exact known full owner projection digest; fail closed on drift.",
    )
    parser.add_argument(
        "--expect-all-plan-evidence-sha256",
        help="Optional exact known 1533-row planner digest; fail closed on drift.",
    )
    args = parser.parse_args()
    snapshot = load_audited_snapshot_json(
        args.snapshot, expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256,
    )
    summary = candidate_summary(snapshot["legacy_rows"], fetch_owner_tables_via_iap())
    summary["snapshot_sha256"] = snapshot["file_integrity_sha256"]
    expected = (
        (args.expect_candidate_evidence_sha256, "candidate_evidence_sha256"),
        (args.expect_owner_evidence_sha256, "owner_evidence_sha256"),
        (args.expect_all_plan_evidence_sha256, "all_plan_evidence_sha256"),
    )
    for digest, field in expected:
        if digest is not None:
            verify_expected_evidence_digest(summary, digest, field)
    summary["verified_evidence_digests"] = [
        field for digest, field in expected if digest is not None]
    if args.expect_baseline_file is not None:
        baseline = json.loads(args.expect_baseline_file.read_text(encoding="utf-8"))
        verify_rehearsal_baseline(summary, baseline)
        summary["rehearsal_baseline_check"] = "MATCHED"
    print(json.dumps(summary, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
