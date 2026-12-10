"""Offline deny-all V173 owner qualification. Never connects to any database.

Current source mapping: Kết quả -> CaseAssessment.assessment_result;
Đ. giá -> InspectionOutcome.outcome_result;
ĐÁNH GIÁ CUỐI -> InspectionOutcome.final_evaluation.
Historical September 2026 Batch 4 is evidence, not a reusable write policy.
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

SCHEMA = "gxp-v173-grade-owner-qualification/no-write/v1"
SOURCE_SHA = "b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"
MANIFEST_SHA = "40b126d37b80d34a162e082795d7c5822a25d092f94fb358f93c94a9bc9a5cf0"
GROUPS = {"SQL_NULL_REVIEW": 236, "SENTINEL_REVIEW": 403, "REPLACE_EXISTING_PROTECTED_REVIEW": 555}


def require(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError("BLOCKED=V173_" + code)


def norm(value: object) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return None if s in ("", "-", "???", "\\") else s


def digest(value: object) -> str | None:
    return None if value is None else sha256(str(value).encode("utf-8")).hexdigest()


def pinned_json(path: Path, expected_sha: str) -> dict[str, Any]:
    require(path.is_file() and not path.is_symlink(), "INPUT_PATH")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected_sha, "INPUT_SHA")
    doc = json.loads(raw)
    require(isinstance(doc, dict), "INPUT_SCHEMA")
    return doc


def source_index(doc: dict[str, Any]) -> dict[int, dict[str, Any]]:
    rows = doc.get("db.ktra")
    require(isinstance(rows, list), "SOURCE_ROWS")
    result = {}
    for row in rows:
        require(isinstance(row, dict), "SOURCE_ROW")
        raw = str(row.get("ID") or "").strip()
        if not re.fullmatch(r"[0-9]+(?:\.0+)?", raw):
            continue
        key = int(raw.split(".")[0])
        require(key > 0 and key not in result, "SOURCE_ID")
        require(all(k in row for k in ("Kết quả", "Đ. giá", "ĐÁNH GIÁ CUỐI")), "SOURCE_COLUMNS")
        result[key] = row
    require(len(result) == 1533, "SOURCE_COUNT")
    return result


def qualify(source: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    lookup = source_index(source)
    require(
        manifest.get("schema") == "gxp-v171b-conditional-grade-review/no-write/v1"
        and manifest.get("database") == "gxp_legacy_rehearsal"
        and manifest.get("revision") == "20261125_0034"
        and manifest.get("candidate_count") == 1194
        and manifest.get("field_approvals") == 0
        and manifest.get("database_writes") == 0
        and manifest.get("historical_writes_authorized") is False,
        "MANIFEST_CONTRACT",
    )
    items = manifest.get("records")
    require(isinstance(items, list) and len(items) == 1194, "MANIFEST_COUNT")
    seen = set()
    counts = Counter()
    facts = []
    for item in items:
        require(isinstance(item, dict), "MANIFEST_ROW")
        key = item.get("legacy_inspection_id")
        require(type(key) is int and key in lookup and key not in seen, "MANIFEST_ID")
        seen.add(key)
        require(
            item.get("proposal_only") is True
            and item.get("write_authorized") is False
            and item.get("field_specific_approval_reference") is None,
            "DENY_ALL",
        )
        row = lookup[key]
        grade = norm(row["Đ. giá"])
        assessment = norm(row["Kết quả"])
        final = norm(row["ĐÁNH GIÁ CUỐI"])
        old = item.get("expected_old_outcome")
        kind = item.get("classification")
        require(kind in GROUPS and grade is not None, "CLASSIFICATION")
        require(
            grade == item.get("source_grade_for_human_review")
            and digest(grade) == item.get("source_grade_sha256")
            and digest(old) == item.get("expected_old_outcome_sha256")
            and digest(assessment) == item.get("source_assessment_sha256"),
            "VALUE_FENCE",
        )
        # No source-at-import attestation is claimed. A nonempty final source
        # can be cross-checked; an empty source cannot attest current raw final.
        if final is not None:
            require(digest(final) == item.get("final_evaluation_sha256"), "FINAL_FENCE")
        if kind == "SQL_NULL_REVIEW":
            require(old is None and assessment is None, "NULL_BOUNDARY")
        elif kind == "SENTINEL_REVIEW":
            require(old == "-" and assessment is None, "SENTINEL_BOUNDARY")
        else:
            require(
                old is not None and norm(old) == assessment
                and assessment is not None and grade != assessment,
                "COPY_BOUNDARY",
            )
        require(
            type(item.get("expected_row_version")) is int
            and item["expected_row_version"] >= 1
            and isinstance(item.get("case_id"), str) and bool(item["case_id"])
            and isinstance(item.get("outcome_id"), str) and bool(item["outcome_id"]),
            "OWNER_VERSION",
        )
        counts[kind] += 1
        facts.append({
            "legacy_inspection_id": key,
            "case_id": item["case_id"],
            "outcome_id": item["outcome_id"],
            "outcome_row_version_at_snapshot": item["expected_row_version"],
            "expected_old_outcome_sha256": item["expected_old_outcome_sha256"],
            "source_grade_sha256": item["source_grade_sha256"],
            "classification": kind,
            "eligible_for_automatic_apply": False,
            "write_authorized": False,
        })
    require({k: counts[k] for k in GROUPS} == GROUPS, "COHORT_COUNTS")
    return {
        "schema": SCHEMA,
        "owner_contract": {
            "Kết quả": "CaseAssessment.assessment_result",
            "Đ. giá": "InspectionOutcome.outcome_result",
            "ĐÁNH GIÁ CUỐI": "InspectionOutcome.final_evaluation",
        },
        "status": "REVIEW_ONLY_NO_WRITE_AUTHORIZATION",
        "count": len(facts),
        "counts": dict(sorted(counts.items())),
        "historical_batch4_apply_not_replayable": True,
        "source_at_original_import_proven": False,
        "current_database_revalidated": False,
        "human_field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
        "records": facts,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", type=Path, required=True)
    p.add_argument("--v171b", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    report = qualify(pinned_json(args.snapshot, SOURCE_SHA), pinned_json(args.v171b, MANIFEST_SHA))
    parent = args.output.parent
    require(
        parent.is_dir() and not parent.is_symlink()
        and stat.S_IMODE(parent.stat().st_mode) & 0o077 == 0
        and not args.output.is_symlink() and not args.output.exists(),
        "PRIVATE_OUTPUT",
    )
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    print("V173_OFFLINE_OWNER_QUALIFICATION=PASS")
    print("COUNTS=" + json.dumps(report["counts"], sort_keys=True))
    print("PRIVATE_REPORT=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
