"""V177: build a private human-adjudication queue, never an apply manifest.

V175 live rehearsal evidence and V174 two-owner qualification must be pinned.
Emits one row per review field (1,958), groups them into 1,403 cases, and
separately lists the 37 source IDs without a canonical Case. The queue has no
approval state, execution SQL, migration command, or write authorization.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from typing import Any

from tools.qualify_db_ktra_grade_owner_v173 import (
    SOURCE_SHA, MANIFEST_SHA, pinned_json, require, source_index, digest,
)
from tools.qualify_db_ktra_two_owners_v174 import (
    ASSESSMENT_SHA, combine,
)
from tools.qualify_db_ktra_live_v175 import BASELINE_SHA

V174_SHA = "429cbfea1d88c52d3ee9e458b66ae062e7934ebfe69641b75606fc9283422fa0"
V176_LIVE_SHA = "a866478756eb4dc80dbd4b461b559fcab9b9724b8db97e7b4d964924c7c3af89"
SCHEMA = "gxp-v177-manual-adjudication-queue/no-write/v1"
OUTCOME_PRIORITY = {
    "REPLACE_EXISTING_PROTECTED_REVIEW": "HIGH_PROTECTED_EXISTING_VALUE",
    "SENTINEL_REVIEW": "MEDIUM_SOURCE_SCOPE_AND_SENTINEL",
    "SQL_NULL_REVIEW": "MEDIUM_SOURCE_SCOPE_AND_NULL",
}


def prepare_queue(
    source: dict[str, Any],
    grade: dict[str, Any],
    assessment: dict[str, Any],
    baseline: dict[str, Any],
    v174: dict[str, Any],
    live_report: dict[str, Any],
) -> dict[str, Any]:
    combined = combine(source, grade, assessment)
    require(combined == v174, "V174_DRIFT")
    require(
        live_report.get("schema") == "gxp-v175-live-two-owner-revalidation/read-only/v1"
        and live_report.get("database") == "gxp_legacy_rehearsal"
        and live_report.get("revision") == "20261125_0034"
        and live_report.get("live_case_count") == 1496
        and live_report.get("review_fields") == 1958
        and live_report.get("unique_review_cases") == 1403
        and live_report.get("revalidated_in_readonly_snapshot") is True
        and live_report.get("human_field_approvals") == 0
        and live_report.get("database_writes") == 0
        and live_report.get("historical_writes_authorized") is False,
        "LIVE_REPORT_GATE",
    )
    require(
        baseline.get("schema") == "gxp-v169b-live-grade-preflight/read-only/v1"
        and baseline.get("database") == "gxp_legacy_rehearsal"
        and baseline.get("revision") == "20261125_0034"
        and baseline.get("database_writes") == 0,
        "BASELINE_GATE",
    )
    base_rows = baseline.get("records")
    require(isinstance(base_rows, list) and len(base_rows) == 1496, "BASELINE_COUNT")
    by_base = {r["legacy_inspection_id"]: r for r in base_rows}
    require(len(by_base) == 1496, "BASELINE_DUPLICATE")
    ids = source_index(source)
    require(set(by_base).issubset(ids), "BASELINE_SOURCE_IDS")

    grades = {r["legacy_inspection_id"]: r for r in grade["records"]}
    assessments = {r["legacy_inspection_id"]: r for r in assessment["records"]}
    require(len(grades) == 1194 and len(assessments) == 764, "REVIEW_IDS")
    seen = set()
    cases = []
    fields = []
    counts = Counter()

    for key in sorted(set(grades) | set(assessments)):
        b = by_base.get(key)
        require(b is not None, "OWNER_NOT_IN_BASELINE")
        g, a = grades.get(key), assessments.get(key)
        owner_records = []
        if g is not None:
            require(
                g["case_id"] == b["case_id"]
                and g["outcome_id"] == b["outcome_id"]
                and g["expected_row_version"] == b["outcome_version"]
                and g["expected_old_outcome_sha256"] == b["current_outcome_sha256"],
                "OUTCOME_BASELINE_LINK",
            )
            owner_records.append({
                "field": "InspectionOutcome.outcome_result",
                "owner_id": g["outcome_id"],
                "owner_row_version_at_snapshot": g["expected_row_version"],
                "source_column": "Đ. giá",
                "source_value_sha256": g["source_grade_sha256"],
                "current_value_sha256": g["expected_old_outcome_sha256"],
                "review_category": g["classification"],
                "priority": OUTCOME_PRIORITY[g["classification"]],
            })
            counts[g["classification"]] += 1
        if a is not None:
            require(
                a["case_id"] == b["case_id"]
                and a["assessment_id"] == b["assessment_id"]
                and a["outcome_id"] == b["outcome_id"]
                and a["assessment_row_version"] == b["assessment_version"]
                and digest(a["assessment_proposed_value"]) ==
                    digest(str(a["assessment_proposed_value"]))
                and a["assessment_proposed_value"] == source_index_value(source, key),
                "ASSESSMENT_BASELINE_LINK",
            )
            owner_records.append({
                "field": "CaseAssessment.assessment_result",
                "owner_id": a["assessment_id"],
                "owner_row_version_at_snapshot": a["assessment_row_version"],
                "source_column": "Kết quả",
                "source_value_sha256": digest(a["assessment_proposed_value"]),
                "current_value_sha256": None,
                "review_category": "HISTORICAL_BATCH4_CLEANUP_REVIEW",
                "priority": "HIGH_HISTORICAL_CLEANUP",
            })
            counts["HISTORICAL_BATCH4_CLEANUP_REVIEW"] += 1
        require(len(owner_records) in (1, 2), "OWNER_COUNT")
        kind = (
            "BOTH_OWNERS" if len(owner_records) == 2 else
            "OUTCOME_ONLY" if g is not None else "ASSESSMENT_ONLY"
        )
        counts["CASE_" + kind] += 1
        cases.append({
            "legacy_inspection_id": key,
            "case_id": b["case_id"],
            "review_group": kind,
            "fields_to_review": [x["field"] for x in owner_records],
            "review_completed": False,
            "approval_reference": None,
            "eligible_for_write": False,
        })
        for record in owner_records:
            fields.append({
                "legacy_inspection_id": key,
                "case_id": b["case_id"],
                **record,
                "review_completed": False,
                "reviewer_decision": None,
                "reviewer_identity": None,
                "approval_reference": None,
                "write_authorized": False,
            })
        seen.add(key)
    unmapped = sorted(set(ids) - set(by_base))
    require(
        len(seen) == 1403 and len(fields) == 1958
        and len(unmapped) == 37
        and counts["CASE_BOTH_OWNERS"] == 555
        and counts["CASE_ASSESSMENT_ONLY"] == 209
        and counts["CASE_OUTCOME_ONLY"] == 639
        and counts["HISTORICAL_BATCH4_CLEANUP_REVIEW"] == 764,
        "FINAL_COUNTS",
    )
    require(all(x["reviewer_decision"] is None and not x["write_authorized"] for x in fields), "DENY_ALL")
    return {
        "schema": SCHEMA,
        "database": "gxp_legacy_rehearsal",
        "source_snapshot_sha256": SOURCE_SHA,
        "v169b_sha256": BASELINE_SHA,
        "v171b_sha256": MANIFEST_SHA,
        "v159b_sha256": ASSESSMENT_SHA,
        "v174_sha256": V174_SHA,
        "v176_live_sha256": V176_LIVE_SHA,
        "source_case_ids": 1533,
        "canonical_cases_rechecked": 1496,
        "unique_review_cases": len(cases),
        "field_review_rows": len(fields),
        "unmapped_source_case_count": len(unmapped),
        "unmapped_source_legacy_ids": unmapped,
        "counts": dict(sorted(counts.items())),
        "cases": cases,
        "fields": fields,
        "policy_approval": "NOT_GRANTED",
        "field_approvals": 0,
        "original_import_provenance_verified": False,
        "rollback_qualified": False,
        "current_database_revalidated_in_this_run": False,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }


def source_index_value(source: dict[str, Any], key: int) -> str | None:
    from tools.qualify_db_ktra_grade_owner_v173 import norm
    return norm(source_index(source)[key]["Kết quả"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "v169b", "v171b", "v159b", "v174", "v176live", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args(argv)
    result = prepare_queue(
        pinned_json(args.snapshot, SOURCE_SHA),
        pinned_json(args.v171b, MANIFEST_SHA),
        pinned_json(args.v159b, ASSESSMENT_SHA),
        pinned_json(args.v169b, BASELINE_SHA),
        pinned_json(args.v174, V174_SHA),
        pinned_json(args.v176live, V176_LIVE_SHA),
    )
    parent = args.output.parent
    require(parent.is_dir() and not parent.is_symlink()
            and stat.S_IMODE(parent.stat().st_mode) & 0o077 == 0
            and not args.output.exists() and not args.output.is_symlink(), "PRIVATE_OUTPUT")
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    print("V177_MANUAL_REVIEW_QUEUE=PASS")
    print("FIELD_REVIEWS=1958 REVIEW_CASES=1403 UNMAPPED_SOURCE=37")
    print("COUNTS=" + json.dumps(result["counts"], sort_keys=True))
    print("PRIVATE_REVIEW_QUEUE=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("FIELD_APPROVALS=0 DATABASE_WRITES=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
