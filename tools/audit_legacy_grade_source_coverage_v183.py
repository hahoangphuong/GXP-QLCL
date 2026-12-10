"""V183 complete source coverage for legacy inspection grade, strictly offline.

Reconcile all 1,533 valid source IDs with V178's 442 non-simple source IDs (including 2 now-convertible tokens).
Disclose no raw personal names to stdout; store detailed residual only under
private 0600 path. This is an audit, not a data restoration proposal.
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
    SOURCE_SHA, pinned_json, require, source_index, norm,
)
from tools.build_db_ktra_human_evidence_v178 import SCHEMA as V178_SCHEMA
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

V178_SHA = "22a2946821058d83432a9a402aa9ea0a32555075841115ab7b37ff4bace04a10"
SCHEMA = "gxp-v183-total-grade-source-coverage/no-write/v1"
EXPECTED_GROUPS = {
    "ALREADY_CANONICAL": 752,
    "CANONICALIZED": 2,
    "EMPTY": 226,
    "PRESERVE_LITERAL": 553,
}
REVIEW_EXCLUDED = {"Đạt", "Kh. Đạt", "Kh. đạt", "Kh. Đạt (Chờ báo cáo khắc phục)",
                   "Khắc phục", "khắc phục", "Khắc phục (Mức độ 2)", "Báo cáo khắc phục"}
SAFE_PRINT_VALUES = {"-", "???", "?", "N/A", "NA", "NULL", "null", "None", "Chưa đánh giá", "Chưa có"}
REQUIRED_REVIEW_COHORT = {
    "SIMPLE_A_D": 752,
    "NONSTANDARD_GRADE_SOURCE": 442,
}


def categorize(value: Any) -> tuple[str, str | None]:
    if value is None:
        return "EMPTY", None
    # Validate the raw type *before* str() can turn booleans or floats
    # into seemingly legitimate free-text values.
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise TypeError("Unexpected legacy inspection grade source type")
    before = str(value)
    if before.strip() == "":
        return "EMPTY", None
    canonical = normalize_legacy_inspection_grade(value)
    if before != canonical:
        return "CANONICALIZED", canonical
    if canonical in ("A", "B", "C", "D"):
        return "ALREADY_CANONICAL", canonical
    return "PRESERVE_LITERAL", canonical


def audit(source: dict[str, Any], packet: dict[str, Any]) -> dict[str, Any]:
    require(
        packet.get("schema") == V178_SCHEMA
        and packet.get("total_field_rows") == 1958
        and packet.get("unique_cases") == 1403
        and packet.get("human_field_approvals") == 0
        and packet.get("historical_writes_authorized") is False
        and packet.get("database_writes") == 0,
        "PACKET_CONTRACT",
    )
    ids = source_index(source)
    require(len(ids) == 1533, "SOURCE_COUNT")
    review_rows = packet.get("fields")
    require(isinstance(review_rows, list), "REVIEW_ITEMS")
    covered_nonstandard = set()
    review_count = Counter()
    for f in review_rows:
        require(isinstance(f, dict), "REVIEW_SHAPE")
        if f.get("field") != "InspectionOutcome.outcome_result":
            continue
        key = f.get("legacy_inspection_id")
        require(
            type(key) is int and key in ids
            and f.get("approved") is False
            and f.get("write_authorized") is False
            and f.get("review_decision") is None,
            "REVIEW_OWNER",
        )
        shape = (
            "SIMPLE_A_D" if f.get("source_is_simple_grade_code") is True
            else "NONSTANDARD_GRADE_SOURCE"
        )
        review_count[shape] += 1
        if shape == "NONSTANDARD_GRADE_SOURCE":
            require(key not in covered_nonstandard, "REVIEW_DUPLICATE")
            require(norm(ids[key].get("Đ. giá")) == norm(f.get("source_normalized_value")),
                    "REVIEW_SOURCE_DRIFT")
            covered_nonstandard.add(key)
    require(dict(review_count) == REQUIRED_REVIEW_COHORT, "REVIEW_COUNTS")
    require(len(covered_nonstandard) == 442, "REVIEW_NONSTANDARD_COUNT")

    groups = Counter()
    residual = []
    already = []
    changed = []
    for key, row in sorted(ids.items()):
        original = row.get("Đ. giá")
        bucket, normalized = categorize(original)
        groups[bucket] += 1
        if bucket == "PRESERVE_LITERAL":
            if key not in covered_nonstandard:
                residual.append({
                    "legacy_inspection_id": key,
                    "source_raw_value": original,
                    "source_value_sha256": sha256(
                        json.dumps(original, ensure_ascii=False, sort_keys=True).encode("utf-8")
                    ).hexdigest(),
                    "source_assessment": row.get("Kết quả"),
                    "source_final_evaluation": row.get("ĐÁNH GIÁ CUỐI"),
                    "source_was_reviewed_in_V178": False,
                    "write_authorized": False,
                    "human_approval": False,
                })
        elif key in covered_nonstandard:
            require(bucket == "CANONICALIZED", "NONSTANDARD_CROSS_GROUP")
        if bucket == "ALREADY_CANONICAL":
            already.append(key)
        elif bucket == "CANONICALIZED":
            changed.append({"legacy_inspection_id": key, "normalized": normalized})
    require(dict(groups) == EXPECTED_GROUPS, "SOURCE_COHORT_DRIFT")
    require(len(residual) == 113, "RESIDUAL_113_COUNT")
    require(
        [(x["legacy_inspection_id"], x["normalized"]) for x in changed] == [(507, "C"), (1387, "B")],
        "SOURCE_2_CONVERSIONS",
    )
    residual_counts = Counter(str(x["source_raw_value"]) for x in residual)
    safe_counts = {
        (value if value in SAFE_PRINT_VALUES else "[REDACTED_OTHER]"): count
        for value, count in residual_counts.items()
        if value in SAFE_PRINT_VALUES
    }
    safe_counts["[REDACTED_OTHER]"] = sum(
        count for value, count in residual_counts.items()
        if value not in SAFE_PRINT_VALUES
    )
    require(sum(safe_counts.values()) == 113, "REDACTION_COUNT")
    return {
        "schema": SCHEMA,
        "source_snapshot_sha256": SOURCE_SHA,
        "source_v178_sha256": V178_SHA,
        "source_valid_ids": 1533,
        "groups": dict(sorted(groups.items())),
        "reviewed_nonstandard_442": 442,
        "not_in_v178_review_preserve_literal_113": 113,
        "residual_private_rows": residual,
        "residual_safe_distribution": dict(sorted(safe_counts.items())),
        "changed_id_normalized": changed,
        "original_import_provenance_verified": False,
        "human_field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", required=True, type=Path)
    p.add_argument("--v178", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args(argv)
    report = audit(
        pinned_json(args.snapshot, SOURCE_SHA),
        pinned_json(args.v178, V178_SHA),
    )
    parent = args.output.parent
    require(
        parent.is_dir() and not parent.is_symlink()
        and stat.S_IMODE(parent.stat().st_mode) & 0o077 == 0
        and not args.output.exists() and not args.output.is_symlink(),
        "PRIVATE_OUTPUT",
    )
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
    print("V183_SOURCE_COVERAGE=PASS")
    print("SOURCE_VALID_IDS=1533")
    print("GROUPS=" + json.dumps(report["groups"], sort_keys=True))
    print("REVIEWED_NONSTANDARD_442=442 RESIDUAL_113=113")
    print("RESIDUAL_SAFE_DISTRIBUTION=" + json.dumps(
        report["residual_safe_distribution"], ensure_ascii=False, sort_keys=True))
    print("PRIVATE_REPORT=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 FIELD_APPROVALS=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
