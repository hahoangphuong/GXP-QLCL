"""V174: joint source-owner qualification for historical db.ktra.

Offline only. Treat September Batch 4 as historical evidence; never call its
apply tool. This module combines two *distinct field* review cohorts, not an
automatic remediation plan. All fields remain denied for write.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from typing import Any

from tools.qualify_db_ktra_grade_owner_v173 import (
    SOURCE_SHA, MANIFEST_SHA, digest, norm, pinned_json, qualify, require,
    source_index,
)

ASSESSMENT_SHA = "9dc4bc503d9f954b04310239e12f6e2db305e56797aa2a2bceb68cd52ec65641"
SCHEMA = "gxp-v174-two-owner-historical-qualification/no-write/v1"


def combine(source: dict[str, Any], grade_manifest: dict[str, Any],
            assessment_manifest: dict[str, Any]) -> dict[str, Any]:
    grade_report = qualify(source, grade_manifest)
    legacy = source_index(source)
    require(
        assessment_manifest.get("schema") == "gxp-v159b-assessment-proposals-readonly/v1"
        and assessment_manifest.get("database") == "gxp_legacy_rehearsal"
        and assessment_manifest.get("candidate_count") == 764
        and assessment_manifest.get("approved_fields") == 0
        and assessment_manifest.get("database_writes") == 0
        and assessment_manifest.get("historical_writes_authorized") is False,
        "ASSESSMENT_MANIFEST_CONTRACT",
    )
    ar = assessment_manifest.get("records")
    require(isinstance(ar, list) and len(ar) == 764, "ASSESSMENT_MANIFEST_COUNT")
    grade_by = {f["legacy_inspection_id"]: f for f in grade_report["records"]}
    require(len(grade_by) == 1194, "GRADE_IDENTITY")
    protected = {}
    for item in ar:
        require(isinstance(item, dict), "ASSESSMENT_RECORD")
        key = item.get("legacy_inspection_id")
        require(type(key) is int and key in legacy and key not in protected, "ASSESSMENT_IDENTITY")
        require(
            item.get("write_authorized") is False
            and item.get("approval_reference") is None
            and item.get("proposed_replacement_value") is None,
            "ASSESSMENT_DENY_ALL",
        )
        src = norm(legacy[key]["Kết quả"])
        require(src is not None and src == item.get("assessment_proposed_value"), "ASSESSMENT_SOURCE")
        require(
            item.get("outcome_current_value") == src
            and isinstance(item.get("case_id"), str) and bool(item["case_id"])
            and isinstance(item.get("assessment_id"), str) and bool(item["assessment_id"])
            and isinstance(item.get("outcome_id"), str) and bool(item["outcome_id"])
            and type(item.get("assessment_row_version")) is int
            and item["assessment_row_version"] >= 2
            and type(item.get("outcome_row_version")) is int
            and item["outcome_row_version"] >= 1,
            "ASSESSMENT_OWNER_LOCK",
        )
        if key in grade_by:
            g = grade_by[key]
            require(
                g["case_id"] == item["case_id"]
                and g["outcome_id"] == item["outcome_id"]
                and g["outcome_row_version_at_snapshot"] == item["outcome_row_version"]
                and g["classification"] == "REPLACE_EXISTING_PROTECTED_REVIEW"
                and g["expected_old_outcome_sha256"] == digest(src),
                "CROSS_OWNER_LOCK",
            )
        protected[key] = {
            "legacy_inspection_id": key,
            "case_id": item["case_id"],
            "assessment_id": item["assessment_id"],
            "assessment_version_at_snapshot": item["assessment_row_version"],
            "source_ket_qua_sha256": digest(src),
            "source_grade_sha256": digest(norm(legacy[key]["Đ. giá"])),
            "assessment_source_present_current_null_at_snapshot": True,
            "historic_batch4_cleanup_indicator": True,
            "historical_restore_authorized": False,
            "write_authorized": False,
        }
    overlap = set(grade_by) & set(protected)
    require(len(overlap) == 555, "OVERLAP_COUNT")
    require(
        len(set(grade_by) | set(protected)) == 1403
        and not (set(protected) - set(legacy)),
        "UNIQUE_CASE_COUNT",
    )
    groups = Counter(f["classification"] for f in grade_by.values())
    return {
        "schema": SCHEMA,
        "database": "gxp_legacy_rehearsal",
        "owner_contract": grade_report["owner_contract"],
        "assessment_missing_review_fields": 764,
        "outcome_grade_review_fields": 1194,
        "field_level_reviews": 1958,
        "unique_legacy_cases": 1403,
        "same_case_two_owner_reviews": 555,
        "assessment_only_cases": 209,
        "outcome_only_cases": 639,
        "outcome_review_breakdown": dict(sorted(groups.items())),
        "grade_records": grade_report["records"],
        "assessment_records": [protected[k] for k in sorted(protected)],
        "source_at_original_import_proven": False,
        "present_database_state_revalidated": False,
        "mapping_adjudication_verified": False,
        "field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", required=True, type=Path)
    p.add_argument("--v171b", required=True, type=Path)
    p.add_argument("--v159b", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args(argv)
    result = combine(
        pinned_json(args.snapshot, SOURCE_SHA),
        pinned_json(args.v171b, MANIFEST_SHA),
        pinned_json(args.v159b, ASSESSMENT_SHA),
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
    print("V174_JOINT_OWNER_QUALIFICATION=PASS")
    print("FIELD_REVIEWS=1958 UNIQUE_CASES=1403 OVERLAP=555")
    print("ASSESSMENT_ONLY=209 OUTCOME_ONLY=639")
    print("OUTCOME_COUNTS=" + json.dumps(result["outcome_review_breakdown"], sort_keys=True))
    print("PRIVATE_REPORT=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("FIELD_APPROVALS=0 DATABASE_WRITES=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
