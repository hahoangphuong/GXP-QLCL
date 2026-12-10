"""V175: exact-head, read-only rehearsal revalidation for the V174 two-owner audit.

The PostgreSQL transaction is REPEATABLE READ READ ONLY. Every one of the
1,496 imported cases is compared with the SHA-pinned V169B baseline; the
1,403 review cases additionally match the two SHA-pinned manifests.
This program cannot approve, prepare, or apply any historical write.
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

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

from tools.env_utils import parse_env_file
from tools.qualify_db_ktra_grade_owner_v173 import (
    SOURCE_SHA, MANIFEST_SHA, digest, norm, pinned_json, require, source_index,
)
from tools.qualify_db_ktra_two_owners_v174 import ASSESSMENT_SHA, combine

BASELINE_SHA = "e8308785797a17607b3c2395d10bd4c29581db8516f89f6435c8070a86fe8138"
V174_SHA = "429cbfea1d88c52d3ee9e458b66ae062e7934ebfe69641b75606fc9283422fa0"
SCHEMA = "gxp-v175-live-two-owner-revalidation/read-only/v1"
REQUIRED_REVISION = "20261125_0034"

SQL = """
SELECT c.id::text AS case_id, c.legacy_inspection_id,
       s.legacy_site_id,
       a.id::text AS assessment_id,
       a.row_version AS assessment_version, a.assessment_result,
       o.id::text AS outcome_id,
       o.row_version AS outcome_version,
       o.outcome_result, o.final_evaluation
FROM "case" c
JOIN site s ON s.id = c.site_id
JOIN case_assessment a ON a.case_id = c.id
JOIN inspection_outcome o ON o.case_id = c.id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id
LIMIT 20001
"""


def db_url(env_path: Path) -> URL:
    e = parse_env_file(env_path)
    if (e.get("DATABASE_URL") or "").strip():
        u = make_url(e["DATABASE_URL"].strip())
    else:
        require(all(e.get(k) for k in ("DB_NAME", "DB_USER", "DB_PASSWORD")), "DB_ENV")
        port = str(e.get("DB_PORT") or "5432")
        require(port.isascii() and port.isdecimal() and 1 <= int(port) <= 65535, "DB_PORT")
        u = URL.create(
            e.get("DB_DRIVER") or "postgresql+psycopg",
            username=e["DB_USER"], password=e["DB_PASSWORD"],
            host=e.get("DB_HOST") or "127.0.0.1",
            port=int(port), database=e["DB_NAME"],
        )
    require(
        u.drivername == "postgresql+psycopg"
        and u.database == "gxp_legacy_rehearsal"
        and u.username == "gxp_app"
        and u.host in ("127.0.0.1", "localhost", "::1"),
        "DB_TARGET",
    )
    return u


def verify_live(
    live: list[dict[str, Any]],
    snapshot: dict[str, Any],
    v169b: dict[str, Any],
    v171b: dict[str, Any],
    v159b: dict[str, Any],
    v174: dict[str, Any],
) -> dict[str, Any]:
    expected_joint = combine(snapshot, v171b, v159b)
    require(v174 == expected_joint, "V174_CONTENT_DRIFT")
    require(
        v169b.get("schema") == "gxp-v169b-live-grade-preflight/read-only/v1"
        and v169b.get("database") == "gxp_legacy_rehearsal"
        and v169b.get("revision") == REQUIRED_REVISION
        and v169b.get("database_writes") == 0
        and v169b.get("historical_writes_authorized") is False,
        "V169B_CONTRACT",
    )
    previous = v169b.get("records")
    require(isinstance(previous, list) and len(previous) == 1496, "V169B_COUNT")
    baseline = {r["legacy_inspection_id"]: r for r in previous}
    require(len(baseline) == 1496, "V169B_DUPLICATE")
    legacy = source_index(snapshot)
    outcome_review = {r["legacy_inspection_id"]: r for r in v171b["records"]}
    assessment_review = {r["legacy_inspection_id"]: r for r in v159b["records"]}
    require(len(outcome_review) == 1194 and len(assessment_review) == 764, "MANIFEST_COUNTS")
    require(isinstance(live, list) and len(live) == 1496, "LIVE_COUNT")
    seen = set()
    counts = Counter()
    for x in live:
        key = x.get("legacy_inspection_id")
        require(
            type(key) is int and key in legacy and key in baseline
            and key not in seen, "LIVE_IDENTITY",
        )
        seen.add(key)
        old = baseline[key]
        src = legacy[key]
        require(
            x.get("case_id") == old["case_id"]
            and x.get("legacy_site_id") == old["legacy_site_id"]
            and x.get("assessment_id") == old["assessment_id"]
            and x.get("outcome_id") == old["outcome_id"]
            and x.get("assessment_version") == old["assessment_version"]
            and x.get("outcome_version") == old["outcome_version"],
            "OWNER_VERSION_DRIFT",
        )
        require(
            digest(x.get("outcome_result")) == old["current_outcome_sha256"]
            and digest(x.get("final_evaluation")) == old["final_evaluation_sha256"],
            "VALUE_DRIFT",
        )
        require(
            norm(x.get("final_evaluation")) == norm(src["ĐÁNH GIÁ CUỐI"]),
            "SOURCE_FINAL_DRIFT",
        )
        ar = assessment_review.get(key)
        gr = outcome_review.get(key)
        if ar is not None:
            require(
                x["assessment_result"] is None
                and x["assessment_id"] == ar["assessment_id"]
                and x["assessment_version"] == ar["assessment_row_version"]
                and x["outcome_id"] == ar["outcome_id"]
                and x["outcome_version"] == ar["outcome_row_version"]
                and x["outcome_result"] == ar["outcome_current_value"]
                and norm(src["Kết quả"]) == ar["assessment_proposed_value"],
                "PROTECTED_ASSESSMENT_DRIFT",
            )
            counts["PROTECTED_ASSESSMENT_SQL_NULL"] += 1
        else:
            require(
                norm(src["Kết quả"]) is None
                and norm(x["assessment_result"]) is None,
                "CONTROL_ASSESSMENT_DRIFT",
            )
            require(x["assessment_result"] is None or x["assessment_result"] == "-", "CONTROL_STORAGE_DRIFT")
            counts["CONTROL_ASSESSMENT_NULL" if x["assessment_result"] is None else "CONTROL_ASSESSMENT_DASH"] += 1
            counts["CONTROL_ASSESSMENT_EMPTY"] += 1
        if gr is not None:
            require(
                gr["case_id"] == x["case_id"]
                and gr["outcome_id"] == x["outcome_id"]
                and gr["expected_row_version"] == x["outcome_version"]
                and gr["expected_old_outcome"] == x["outcome_result"]
                and norm(src["Đ. giá"]) == gr["source_grade_for_human_review"],
                "GRADE_REVIEW_DRIFT",
            )
            counts[gr["classification"]] += 1
        else:
            require(
                norm(src["Đ. giá"]) is None
                or norm(src["Đ. giá"]) == norm(x["outcome_result"]),
                "UNREVIEWED_GRADE_DRIFT",
            )
            counts["OUTCOME_PRESERVE"] += 1
        if gr is not None and ar is not None:
            counts["TWO_OWNER_CASE"] += 1
        elif gr is not None:
            counts["OUTCOME_ONLY_CASE"] += 1
        elif ar is not None:
            counts["ASSESSMENT_ONLY_CASE"] += 1
        else:
            counts["NEITHER_REVIEW"] += 1
    require(seen == set(baseline), "LIVE_POPULATION_DRIFT")
    expected_counts = {
        "PROTECTED_ASSESSMENT_SQL_NULL": 764,
        "CONTROL_ASSESSMENT_EMPTY": 732,
        "CONTROL_ASSESSMENT_NULL": 319,
        "CONTROL_ASSESSMENT_DASH": 413,
        "SQL_NULL_REVIEW": 236,
        "SENTINEL_REVIEW": 403,
        "REPLACE_EXISTING_PROTECTED_REVIEW": 555,
        "OUTCOME_PRESERVE": 302,
        "TWO_OWNER_CASE": 555,
        "OUTCOME_ONLY_CASE": 639,
        "ASSESSMENT_ONLY_CASE": 209,
        "NEITHER_REVIEW": 93,
    }
    require(dict(counts) == expected_counts, "LIVE_COHORT_DRIFT")
    return {
        "schema": SCHEMA,
        "database": "gxp_legacy_rehearsal",
        "revision": REQUIRED_REVISION,
        "live_case_count": len(live),
        "unique_review_cases": 1403,
        "review_fields": 1958,
        "counts": dict(sorted(counts.items())),
        "v169b_sha256": BASELINE_SHA,
        "v174_sha256": V174_SHA,
        "revalidated_in_readonly_snapshot": True,
        "authorization_for_historical_writes": False,
        "mapping_adjudication_verified": False,
        "source_at_original_import_proven": False,
        "human_field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot", required=True, type=Path)
    p.add_argument("--v169b", required=True, type=Path)
    p.add_argument("--v171b", required=True, type=Path)
    p.add_argument("--v159b", required=True, type=Path)
    p.add_argument("--v174", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args(argv)
    source = pinned_json(args.snapshot, SOURCE_SHA)
    a169 = pinned_json(args.v169b, BASELINE_SHA)
    a171 = pinned_json(args.v171b, MANIFEST_SHA)
    a159 = pinned_json(args.v159b, ASSESSMENT_SHA)
    a174 = pinned_json(args.v174, V174_SHA)
    url = db_url(Path("/etc/gxp/runtime.env"))
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                require(conn.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on", "DB_READONLY")
                require(conn.exec_driver_sql("SELECT current_database()").scalar_one() == "gxp_legacy_rehearsal", "DB_NAME")
                require(conn.exec_driver_sql("SELECT current_user").scalar_one() == "gxp_app", "DB_ROLE")
                require(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == REQUIRED_REVISION, "DB_REVISION")
                conn.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                conn.exec_driver_sql("SET LOCAL lock_timeout='5s'")
                live = [dict(row) for row in conn.execute(text(SQL)).mappings()]
                report = verify_live(live, source, a169, a171, a159, a174)
            finally:
                conn.rollback()
    finally:
        engine.dispose()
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
    print("V175_LIVE_TWO_OWNER=PASS")
    print("LIVE_CASES=1496 REVIEW_CASES=1403 FIELD_REVIEWS=1958")
    print("COUNTS=" + json.dumps(report["counts"], sort_keys=True))
    print("PRIVATE_REPORT=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
