"""V178: confidential, source-grounded reviewer packet. Offline / no write.

Materializes the exact raw Legacy values, pre-existing Outcome values, and
previously-cleared Assessment NULL only into a private 0600 JSON evidence
packet. All decisions are absent; nothing is eligible for automatic apply.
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
    SOURCE_SHA, MANIFEST_SHA, digest, norm, pinned_json, require, source_index,
)
from tools.qualify_db_ktra_two_owners_v174 import ASSESSMENT_SHA
from tools.build_db_ktra_review_queue_v177 import SCHEMA as V177_SCHEMA

V177_SHA = "37426dd336388563a34333361994994115a819148134e170b8439dafabe05049"
SCHEMA = "gxp-v178-confidential-human-evidence/no-write/v1"


def make_packet(source: dict[str, Any], v177: dict[str, Any],
                grade_manifest: dict[str, Any],
                assessment_manifest: dict[str, Any]) -> dict[str, Any]:
    src = source_index(source)
    require(
        v177.get("schema") == V177_SCHEMA
        and v177.get("database") == "gxp_legacy_rehearsal"
        and v177.get("field_review_rows") == 1958
        and v177.get("unique_review_cases") == 1403
        and v177.get("unmapped_source_case_count") == 37
        and v177.get("field_approvals") == 0
        and v177.get("historical_writes_authorized") is False
        and v177.get("database_writes") == 0,
        "V177_CONTRACT"
    )
    require(
        grade_manifest.get("schema") == "gxp-v171b-conditional-grade-review/no-write/v1"
        and grade_manifest.get("candidate_count") == 1194
        and grade_manifest.get("field_approvals") == 0
        and grade_manifest.get("historical_writes_authorized") is False,
        "GRADE_MANIFEST"
    )
    require(
        assessment_manifest.get("schema") == "gxp-v159b-assessment-proposals-readonly/v1"
        and assessment_manifest.get("candidate_count") == 764
        and assessment_manifest.get("approved_fields") == 0
        and assessment_manifest.get("historical_writes_authorized") is False,
        "ASSESSMENT_MANIFEST"
    )
    review_fields = v177.get("fields")
    require(isinstance(review_fields, list) and len(review_fields) == 1958, "REVIEW_ROWS")
    reviews = {}
    for f in review_fields:
        require(isinstance(f, dict), "REVIEW_ROW")
        key = (f.get("legacy_inspection_id"), f.get("field"))
        require(type(key[0]) is int and key[0] in src and key not in reviews, "REVIEW_KEY")
        require(
            f.get("write_authorized") is False
            and f.get("reviewer_decision") is None
            and f.get("approval_reference") is None,
            "REVIEW_DENY_ALL"
        )
        reviews[key] = f
    grades = {r["legacy_inspection_id"]: r for r in grade_manifest.get("records", [])}
    assessments = {r["legacy_inspection_id"]: r for r in assessment_manifest.get("records", [])}
    require(len(grades) == 1194 and len(assessments) == 764, "MANIFEST_IDS")
    items, counts = [], Counter()
    for (key, field), q in sorted(reviews.items()):
        original = src[key]
        if field == "InspectionOutcome.outcome_result":
            m = grades.get(key)
            require(m is not None, "MISSING_GRADE_MANIFEST")
            old = m.get("expected_old_outcome")
            target = norm(original["Đ. giá"])
            require(
                q["case_id"] == m["case_id"]
                and q["owner_id"] == m["outcome_id"]
                and q["owner_row_version_at_snapshot"] == m["expected_row_version"]
                and q["current_value_sha256"] == digest(old)
                and q["source_value_sha256"] == digest(target)
                and m["source_grade_for_human_review"] == target,
                "GRADE_EVIDENCE_DRIFT"
            )
            kind = m["classification"]
            require(kind == q["review_category"], "GRADE_KIND_DRIFT")
            if kind == "REPLACE_EXISTING_PROTECTED_REVIEW":
                require(norm(old) == norm(original["Kết quả"]), "GRADE_OLD_VALUE")
            else:
                require(norm(old) is None, "GRADE_EMPTY_VALUE")
            raw_source_value = original["Đ. giá"]
            normalized_source_value = target
            old_value = old
        elif field == "CaseAssessment.assessment_result":
            m = assessments.get(key)
            require(m is not None, "MISSING_ASSESSMENT_MANIFEST")
            target = norm(original["Kết quả"])
            require(
                target is not None
                and m["assessment_proposed_value"] == target
                and q["case_id"] == m["case_id"]
                and q["owner_id"] == m["assessment_id"]
                and q["owner_row_version_at_snapshot"] == m["assessment_row_version"]
                and q["current_value_sha256"] is None
                and q["source_value_sha256"] == digest(m["assessment_proposed_value"]),
                "ASSESSMENT_EVIDENCE_DRIFT"
            )
            kind = "HISTORICAL_BATCH4_CLEANUP_REVIEW"
            require(kind == q["review_category"], "ASSESSMENT_KIND_DRIFT")
            raw_source_value = original["Kết quả"]
            normalized_source_value = target
            old_value = None
        else:
            require(False, "UNEXPECTED_OWNER_FIELD")
        counts[kind] += 1
        # PII-sensitive raw values deliberately remain local/private.
        items.append({
            "legacy_inspection_id": key,
            "case_id": q["case_id"],
            "field": field,
            "owner_id": q["owner_id"],
            "owner_row_version_at_snapshot": q["owner_row_version_at_snapshot"],
            "source_column": q["source_column"],
            "source_raw_value": raw_source_value,
            "source_normalized_value": normalized_source_value,
            "current_value_at_evidence_snapshot": old_value,
            "source_final_evaluation": original["ĐÁNH GIÁ CUỐI"],
            "source_assessment_value": original["Kết quả"],
            "source_inspection_grade_value": original["Đ. giá"],
            "source_value_sha256": q["source_value_sha256"],
            "current_value_sha256": q["current_value_sha256"],
            "review_category": kind,
            "priority": q["priority"],
            "source_is_simple_grade_code": (
                normalized_source_value in ("A", "B", "C", "D")
                if field == "InspectionOutcome.outcome_result" else None
            ),
            "review_decision": None,
            "reviewer": None,
            "approved": False,
            "write_authorized": False,
        })
    require(
        dict(counts) == {
            "REPLACE_EXISTING_PROTECTED_REVIEW": 555,
            "SENTINEL_REVIEW": 403,
            "SQL_NULL_REVIEW": 236,
            "HISTORICAL_BATCH4_CLEANUP_REVIEW": 764,
        },
        "FIELD_COUNTS"
    )
    require(
        len(items) == 1958 and len({i["case_id"] for i in items}) == 1403,
        "CASE_COUNTS"
    )
    return {
        "schema": SCHEMA,
        "classification": "CONFIDENTIAL_LOCAL_REVIEW_ONLY",
        "source_snapshot_sha256": SOURCE_SHA,
        "v171b_sha256": MANIFEST_SHA,
        "v159b_sha256": ASSESSMENT_SHA,
        "v177_sha256": V177_SHA,
        "total_field_rows": 1958,
        "unique_cases": 1403,
        "counts": dict(sorted(counts.items())),
        "fields": items,
        "human_field_approvals": 0,
        "business_mapping_policy_approved": False,
        "original_import_provenance_verified": False,
        "snapshot_live_current_state_proven": False,
        "rollback_qualified": False,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "v177", "v171b", "v159b", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args(argv)
    report = make_packet(
        pinned_json(args.snapshot, SOURCE_SHA),
        pinned_json(args.v177, V177_SHA),
        pinned_json(args.v171b, MANIFEST_SHA),
        pinned_json(args.v159b, ASSESSMENT_SHA),
    )
    parent = args.output.parent
    require(
        parent.is_dir() and not parent.is_symlink()
        and stat.S_IMODE(parent.stat().st_mode) & 0o077 == 0
        and not args.output.exists() and not args.output.is_symlink(),
        "PRIVATE_OUTPUT"
    )
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
    print("V178_CONFIDENTIAL_EVIDENCE_PACKET=PASS")
    print("FIELDS=1958 CASES=1403")
    print("COUNTS=" + json.dumps(report["counts"], sort_keys=True))
    print("PRIVATE_REVIEW_PACKET=" + str(args.output))
    print("PACKET_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("FIELD_APPROVALS=0 DATABASE_WRITES=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
