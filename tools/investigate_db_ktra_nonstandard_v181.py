"""V181 investigation of 442 non-A-D Legacy grade values.

Read-only, offline, SHA-pinned input. It separates 427 result-like values,
12 remediation-like values and 3 unresolved anomalies. The full sensitive
15-record context is written only to a mode-0600 private JSON. No automatic
normalization, approvals or writes. The terminal summary suppresses raw names.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from typing import Any

from tools.qualify_db_ktra_grade_owner_v173 import (
    SOURCE_SHA, digest, norm, pinned_json, require, source_index,
)
from tools.build_db_ktra_human_evidence_v178 import SCHEMA as V178_SCHEMA

V178_SHA = "22a2946821058d83432a9a402aa9ea0a32555075841115ab7b37ff4bace04a10"
SCHEMA = "gxp-v181-nonstandard-grade-investigation/no-write/v1"
EXPECTED = {
    "Đạt": 375,
    "Kh. Đạt": 50,
    "Kh. đạt": 1,
    "Kh. Đạt (Chờ báo cáo khắc phục)": 1,
    "Khắc phục": 6,
    "khắc phục": 4,
    "Khắc phục (Mức độ 2)": 1,
    "Báo cáo khắc phục": 1,
    "c": 1,
    "2": 1,
}
RESULT_VALUES = {"Đạt", "Kh. Đạt", "Kh. đạt", "Kh. Đạt (Chờ báo cáo khắc phục)"}
REMEDIATION_VALUES = {"Khắc phục", "khắc phục", "Khắc phục (Mức độ 2)", "Báo cáo khắc phục"}
ANOMALY_VALUES = {"c", "2"}
CONTEXT_EXACT = {
    "Mã hồ sơ", "MÃ DC", "Ngày K.tra", "Q. định", "B. bản",
    "Thẩm định HSĐK", "Kết quả", "Đ. giá", "ĐÁNH GIÁ CUỐI",
    "HẠN KT TUÂN THỦ", "T.tra viên", "Người thẩm định",
    "ID ĐỢT KTRA", "ID CC", "ID CC GPs",
}
CONTEXT_KEYWORDS = (
    "KHẮC PHỤC", "CAPA", "ĐÁNH GIÁ", "THẨM ĐỊNH", "KẾT QUẢ",
    "BIÊN BẢN", "HỒ SƠ", "Q. ĐỊNH", "B. BẢN", "K. TRA", "K.TRA",
)

def group(value: str, unexpected: str) -> str:
    if value in RESULT_VALUES:
        return "RESULT_LITERAL_REVIEW"
    if value in REMEDIATION_VALUES:
        return "REMEDIATION_CONTEXT_REVIEW"
    if value == "c":
        return "LOWERCASE_C_REVIEW"
    if value == "2":
        return "NUMERIC_TWO_REVIEW"
    require(value == unexpected, "UNEXPECTED_VALUE")
    return "UNCLASSIFIED_TEXT_REVIEW"


def investigate(rows: list[dict[str, Any]], source_rows: dict[int, dict[str, Any]]) -> dict[str, Any]:
    require(len(rows) == 442, "INPUT_COUNT")
    counts = Counter(str(r.get("source_normalized_value")) for r in rows)
    require(len(counts) == 11, "DISTINCT_SOURCE_VALUES")
    require(all(counts.get(k) == n for k, n in EXPECTED.items()), "KNOWN_VALUE_COUNTS")
    unknowns = [(v, n) for v, n in counts.items() if v not in EXPECTED]
    require(len(unknowns) == 1 and unknowns[0][1] == 1, "ANOMALY_COHORT")
    unknown = unknowns[0][0]
    require(unknown not in ("", "None", "null"), "ANOMALY_EMPTY")
    seen = set()
    grouped = Counter()
    cases = []
    selected = []
    for r in rows:
        key = r.get("legacy_inspection_id")
        require(type(key) is int and key not in seen and key in source_rows, "SOURCE_IDENTITY")
        seen.add(key)
        raw = source_rows[key]
        value = str(r.get("source_normalized_value"))
        kind = group(value, unknown)
        require(
            norm(raw.get("Đ. giá")) == value
            and r.get("field") == "InspectionOutcome.outcome_result"
            and r.get("source_column") == "Đ. giá"
            and r.get("write_authorized") is False
            and r.get("approved") is False
            and r.get("review_decision") is None
            and r.get("source_value_sha256") == digest(value)
            and r.get("current_value_sha256") ==
                digest(r.get("current_value_at_evidence_snapshot")),
            "SOURCE_OWNER_INTEGRITY",
        )
        grouped[kind] += 1
        if kind != "RESULT_LITERAL_REVIEW":
            safe_context = {
                k: v for k, v in raw.items()
                if k in CONTEXT_EXACT
                or any(term in str(k).upper() for term in CONTEXT_KEYWORDS)
            }
            same_value_fields = [
                k for k, v in raw.items()
                if k != "Đ. giá" and isinstance(v, (str, int, float))
                and norm(v) == value
            ]
            field = {
                "legacy_inspection_id": key,
                "case_id": r["case_id"],
                "group": kind,
                "source_grade_raw": raw["Đ. giá"],
                "source_assessment_raw": raw.get("Kết quả"),
                "source_final_raw": raw.get("ĐÁNH GIÁ CUỐI"),
                "observed_outcome_v176": r.get("current_value_at_evidence_snapshot"),
                "owner_id": r.get("owner_id"),
                "owner_row_version_at_snapshot": r.get("owner_row_version_at_snapshot"),
                "legacy_source_context": safe_context,
                "other_exact_matching_source_columns": same_value_fields,
                "source_raw_row_sha256": sha256(
                    json.dumps(raw, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
                ).hexdigest(),
                "possible_data_entry_anomaly": kind in {
                    "LOWERCASE_C_REVIEW", "NUMERIC_TWO_REVIEW", "UNCLASSIFIED_TEXT_REVIEW"
                },
                "requires_human_adjudication": True,
                "business_interpretation_confirmed": False,
                "approval_reference": None,
                "write_authorized": False,
            }
            selected.append(field)
            cases.append({
                "legacy_inspection_id": key,
                "group": kind,
                "other_exact_source_field_keys": same_value_fields,
                "context_field_count": len(safe_context),
                "potentially_personal_raw_value_redacted": kind == "UNCLASSIFIED_TEXT_REVIEW",
            })
    require(
        dict(grouped) == {
            "RESULT_LITERAL_REVIEW": 427,
            "REMEDIATION_CONTEXT_REVIEW": 12,
            "LOWERCASE_C_REVIEW": 1,
            "NUMERIC_TWO_REVIEW": 1,
            "UNCLASSIFIED_TEXT_REVIEW": 1,
        },
        "GROUP_COUNTS",
    )
    require(len(selected) == 15 and len(cases) == 15, "SELECTED_COUNT")
    selected.sort(key=lambda x: x["legacy_inspection_id"])
    cases.sort(key=lambda x: x["legacy_inspection_id"])
    return {
        "schema": SCHEMA,
        "source_v178_sha256": V178_SHA,
        "source_snapshot_sha256": SOURCE_SHA,
        "count_nonstandard": 442,
        "distinct_values": 11,
        "result_literal_review_count": 427,
        "remediation_context_review_count": 12,
        "unresolved_anomaly_count": 3,
        "group_counts": dict(sorted(grouped.items())),
        "result_literal_preservation": {
            "Đạt": 375,
            "Kh. Đạt": 50,
            "Kh. đạt": 1,
            "Kh. Đạt (Chờ báo cáo khắc phục)": 1,
            "mapping_to_A_D_authorized": False,
            "abbreviation_expansion_authorized": False,
            "conditional_text_discard_authorized": False,
        },
        "private_selected_records": selected,
        "redacted_terminal_summary": cases,
        "current_database_revalidated_in_this_run": False,
        "human_field_approvals": 0,
        "automatic_assignment_count": 0,
        "historical_writes_authorized": False,
        "database_writes": 0,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", type=Path, required=True)
    p.add_argument("--v178", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    packet = pinned_json(args.v178, V178_SHA)
    require(
        packet.get("schema") == V178_SCHEMA
        and packet.get("total_field_rows") == 1958
        and packet.get("unique_cases") == 1403
        and packet.get("human_field_approvals") == 0
        and packet.get("historical_writes_authorized") is False
        and packet.get("database_writes") == 0,
        "V178_PACKET",
    )
    records = [
        r for r in packet["fields"]
        if r["field"] == "InspectionOutcome.outcome_result"
        and r["source_is_simple_grade_code"] is False
    ]
    report = investigate(records, source_index(pinned_json(args.snapshot, SOURCE_SHA)))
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
    print("V181_NONSTANDARD_CONTEXT=PASS")
    print("NONSTANDARD=442 DISTINCT_VALUES=11 RESULT_LITERALS=427 REMEDIATION=12 ANOMALIES=3")
    print("GROUP_COUNTS=" + json.dumps(report["group_counts"], sort_keys=True))
    print("REDACTED_SELECTED_15")
    for item in report["redacted_terminal_summary"]:
        print(
            "ID=" + str(item["legacy_inspection_id"]) +
            " GROUP=" + item["group"] +
            " MATCHING_COLUMNS=" + repr(item["other_exact_source_field_keys"]) +
            " CONTEXT_FIELD_COUNT=" + str(item["context_field_count"]) +
            " RAW_REDACTED=" + str(item["potentially_personal_raw_value_redacted"])
        )
    print("PRIVATE_REPORT=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 FIELD_APPROVALS=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
