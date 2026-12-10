"""V179: human-readable review export from a SHA-pinned private V178 packet.

Produces a read-only CSV and concise Markdown summary in a private directory.
No spreadsheet formulas, no approval columns, no SQL, no database access.
CSV is for inspection only: it cannot be fed to an apply tool.
"""
from __future__ import annotations
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
from typing import Any

from tools.qualify_db_ktra_grade_owner_v173 import pinned_json, require, digest

V178_SHA = "22a2946821058d83432a9a402aa9ea0a32555075841115ab7b37ff4bace04a10"
V178_SCHEMA = "gxp-v178-confidential-human-evidence/no-write/v1"
SCHEMA = "gxp-v179-operator-review-export/no-write/v1"

CATEGORIES = {
    "HISTORICAL_BATCH4_CLEANUP_REVIEW": 764,
    "REPLACE_EXISTING_PROTECTED_REVIEW": 555,
    "SENTINEL_REVIEW": 403,
    "SQL_NULL_REVIEW": 236,
}
FIELD_OWNERS = {
    "HISTORICAL_BATCH4_CLEANUP_REVIEW": ("CaseAssessment.assessment_result", "Kết quả"),
    "REPLACE_EXISTING_PROTECTED_REVIEW": ("InspectionOutcome.outcome_result", "Đ. giá"),
    "SENTINEL_REVIEW": ("InspectionOutcome.outcome_result", "Đ. giá"),
    "SQL_NULL_REVIEW": ("InspectionOutcome.outcome_result", "Đ. giá"),
}
HEADER = [
    "legacy_inspection_id", "case_id", "review_category", "risk_priority",
    "target_field", "owner_id", "owner_row_version_at_snapshot",
    "legacy_source_column", "legacy_raw_value", "source_normalized_value",
    "observed_value_at_v176", "legacy_Ket_qua", "legacy_D_gia",
    "legacy_DANH_GIA_CUOI", "source_is_simple_grade_code",
    "source_sha256", "observed_sha256", "evidence_status",
]

def safe_csv(value: Any) -> str:
    """Force untrusted text into inert spreadsheet text, including Unicode whitespace."""
    if value is None:
        return "(SQL NULL)"  # Display-only; no DB round trip.
    if value is True:
        return "TRUE"
    if value is False:
        return "FALSE"
    s = str(value)
    if not s:
        return "(empty string)"
    # Prefix *before* stripping: keep the original raw value intact in the
    # underlying private JSON; CSV is only an escaped, display-safe projection.
    t = s.lstrip()
    if s[0] in ("\t", "\r", "\n") or (t and t[0] in ("=", "+", "-", "@")):
        return "'" + s
    return s


def review_export(packet: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    require(
        packet.get("schema") == V178_SCHEMA
        and packet.get("classification") == "CONFIDENTIAL_LOCAL_REVIEW_ONLY"
        and packet.get("total_field_rows") == 1958
        and packet.get("unique_cases") == 1403
        and packet.get("human_field_approvals") == 0
        and packet.get("business_mapping_policy_approved") is False
        and packet.get("rollback_qualified") is False
        and packet.get("database_writes") == 0
        and packet.get("historical_writes_authorized") is False,
        "V178_CONTRACT",
    )
    items = packet.get("fields")
    require(isinstance(items, list) and len(items) == 1958, "ITEM_COUNT")
    seen = set()
    case_ids = set()
    counts = Counter()
    complexity = Counter()
    projected = []
    for r in items:
        require(isinstance(r, dict), "ITEM_SHAPE")
        key = (r.get("legacy_inspection_id"), r.get("field"))
        kind = r.get("review_category")
        require(
            type(key[0]) is int and key[0] > 0
            and isinstance(key[1], str)
            and key not in seen and kind in CATEGORIES,
            "ITEM_KEY",
        )
        seen.add(key)
        require(
            (key[1], r.get("source_column")) == FIELD_OWNERS[kind]
            and r.get("review_decision") is None
            and r.get("reviewer") is None
            and r.get("approved") is False
            and r.get("write_authorized") is False,
            "SOURCE_OWNER_DENY",
        )
        require(
            r.get("source_value_sha256") == digest(r.get("source_normalized_value"))
            and r.get("current_value_sha256") ==
                digest(r.get("current_value_at_evidence_snapshot")),
            "EVIDENCE_VALUE_SHA",
        )
        if key[1] == "CaseAssessment.assessment_result":
            require(r.get("current_value_at_evidence_snapshot") is None, "ASSESSMENT_OLD_VALUE")
        if kind == "SENTINEL_REVIEW":
            require(r.get("current_value_at_evidence_snapshot") == "-", "SENTINEL_OLD_VALUE")
        if kind == "SQL_NULL_REVIEW":
            require(r.get("current_value_at_evidence_snapshot") is None, "OUTCOME_NULL_OLD_VALUE")
        case_ids.add(r["case_id"])
        counts[kind] += 1
        if key[1] == "InspectionOutcome.outcome_result":
            shape = "SIMPLE_A_D" if r.get("source_is_simple_grade_code") is True else "NONSTANDARD_GRADE_SOURCE"
            complexity[shape] += 1
        projected.append({
            "legacy_inspection_id": r["legacy_inspection_id"],
            "case_id": r["case_id"],
            "review_category": kind,
            "risk_priority": r["priority"],
            "target_field": r["field"],
            "owner_id": r["owner_id"],
            "owner_row_version_at_snapshot": r["owner_row_version_at_snapshot"],
            "legacy_source_column": r["source_column"],
            "legacy_raw_value": r["source_raw_value"],
            "source_normalized_value": r["source_normalized_value"],
            "observed_value_at_v176": r["current_value_at_evidence_snapshot"],
            "legacy_Ket_qua": r["source_assessment_value"],
            "legacy_D_gia": r["source_inspection_grade_value"],
            "legacy_DANH_GIA_CUOI": r["source_final_evaluation"],
            "source_is_simple_grade_code": r["source_is_simple_grade_code"],
            "source_sha256": r["source_value_sha256"],
            "observed_sha256": r["current_value_sha256"],
            "evidence_status": "REVIEW_ONLY_NOT_APPROVED",
        })
    require(dict(counts) == CATEGORIES and len(case_ids) == 1403, "COHORT_COUNT")
    require(sum(complexity.values()) == 1194, "COMPLEXITY_COUNT")
    priority = {key: i for i, key in enumerate(CATEGORIES)}
    projected.sort(key=lambda row: (priority[row["review_category"]], row["legacy_inspection_id"]))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=HEADER, extrasaction="raise", lineterminator="\n")
    writer.writeheader()
    for item in projected:
        writer.writerow({k: safe_csv(item[k]) for k in HEADER})
    csv_data = "\ufeff" + output.getvalue()
    summary = {
        "schema": SCHEMA,
        "source_v178_sha256": V178_SHA,
        "field_reviews": 1958,
        "unique_cases": 1403,
        "counts": dict(sorted(counts.items())),
        "grade_source_shapes": dict(sorted(complexity.items())),
        "csv_rows": 1958,
        "evidence_vintage": "V176 (not rechecked against live database)",
        "report_is_executable_apply_input": False,
        "business_owner_approval_recorded": False,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }
    lines = [
        "# V179 — Hồ sơ kiểm tra nghiệp vụ (chỉ xem, KHÔNG có quyền ghi)",
        "",
        "Nguồn chứng cứ: V178 SHA256 `" + V178_SHA + "`.",
        "",
        "| Hạng mục | Số lượng |",
        "|---|---:|",
        "| Sai lệch cấp trường | 1.958 |",
        "| Case duy nhất | 1.403 |",
    ]
    for label, number in sorted(counts.items()):
        lines.append(f"| {label} | {number} |")
    lines += [
        "",
        "## Các giới hạn bắt buộc",
        "",
        "- Giá trị 'hiện tại' là tại lần kiểm tra V176, **không xác thực lại database khi xuất V179**.",
        "- Giá trị SQL NULL, chuỗi rỗng và dấu '-' cần đọc cùng nguồn JSON gốc; CSV chỉ để xem.",
        "- Các chuỗi bắt đầu bằng ký tự giống công thức Excel được thêm dấu nháy đơn để vô hiệu hóa công thức.",
        "- Không có cột quyết định hoặc xác nhận; không dùng CSV làm dữ liệu nhập vào chương trình sửa.",
        "- Mọi quyết định thay đổi cần hồ sơ phê duyệt riêng, bằng chứng import và backup/rollback được kiểm tra độc lập.",
        "",
        "## Phân loại nguồn Đ. giá",
        "",
    ]
    for label, count in sorted(complexity.items()):
        lines.append(f"- {label}: {count}")
    return csv_data, "\n".join(lines) + "\n", summary


def write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--v178", type=Path, required=True)
    p.add_argument("--output-prefix", type=Path, required=True)
    args = p.parse_args(argv)
    doc = pinned_json(args.v178, V178_SHA)
    csv_text, markdown, summary = review_export(doc)
    parent = args.output_prefix.parent
    paths = [
        Path(str(args.output_prefix) + ".csv"),
        Path(str(args.output_prefix) + "-summary.md"),
        Path(str(args.output_prefix) + "-manifest.json"),
    ]
    require(
        parent.is_dir() and not parent.is_symlink()
        and stat.S_IMODE(parent.stat().st_mode) & 0o077 == 0
        and all(not path.exists() and not path.is_symlink() for path in paths),
        "PRIVATE_OUTPUT",
    )
    raw = [
        csv_text.encode("utf-8"),
        markdown.encode("utf-8"),
        json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8"),
    ]
    for path, data in zip(paths, raw):
        write_private(path, data)
    print("V179_REVIEW_EXPORT=PASS")
    print("FIELD_REVIEWS=1958 UNIQUE_CASES=1403")
    print("GRADE_SOURCE_SHAPES=" + json.dumps(summary["grade_source_shapes"], sort_keys=True))
    for path, data in zip(paths, raw):
        print("PRIVATE_FILE=" + str(path) + " SHA256=" + sha256(data).hexdigest())
    print("DATABASE_WRITES=0 FIELD_APPROVALS=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
