"""V61 frozen-source versus canonical minutes integrity audit (read-only).

Reports aggregate classes only. No Case identities, raw dates or documents are
printed; no historical repairs, data inference or signed-document approval.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from typing import Any

from backend.app.domain.inspection_minutes_source import parse_source_minutes
from tools.audit_legacy_case_parity_readonly import (
    database_url_from_runtime_file, REHEARSAL_DB, REQUIRED_REVISION,
)


def source_minutes(snapshot: dict) -> dict[int, str | None]:
    sheets = snapshot.get("sheets", snapshot)
    rows = sheets.get("db.ktra")
    if not isinstance(rows, list) or len(rows) != 1543:
        raise ValueError("BLOCKED=V61_SOURCE_ROWS")
    result: dict[int, str | None] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("BLOCKED=V61_SOURCE_ROW_TYPE")
        ident = str(row.get("ID") or "").strip()
        if not ident:
            continue  # blanked historic source IDs do not constitute an owner
        if not ident.isdecimal():
            raise ValueError("BLOCKED=V61_SOURCE_ID_FORMAT")
        number = int(ident)
        if number in result:
            raise ValueError("BLOCKED=V61_SOURCE_ID_DUPLICATE")
        raw = row.get("B. bản")
        if raw is not None and not isinstance(raw, str):
            raise ValueError("BLOCKED=V61_MINUTES_CELL_TYPE")
        result[number] = raw
    return result



def site_fk_provenance(snapshot: dict) -> dict[int, str]:
    """Classify source-site FK evidence without assigning missing sites."""
    sheets = snapshot.get("sheets", snapshot)
    sites = sheets.get("db.cso")
    if not isinstance(sites, list):
        raise ValueError("BLOCKED=V63_SITE_SOURCE_MISSING")
    valid_sites = set()
    for row in sites:
        raw = str(row.get("ID") or "").strip()
        if raw:
            if not raw.isdecimal() or int(raw) in valid_sites:
                raise ValueError("BLOCKED=V63_SITE_ID_INVALID")
            valid_sites.add(int(raw))
    result = {}
    for row in sheets["db.ktra"]:
        raw_id = str(row.get("ID") or "").strip()
        if not raw_id:
            continue
        if not raw_id.isdecimal() or int(raw_id) in result:
            raise ValueError("BLOCKED=V63_CASE_ID_INVALID")
        site_ref = str(row.get("ID CƠ SỞ") or "").strip()
        if not site_ref:
            state = "SOURCE_SITE_FK_EMPTY"
        elif not site_ref.isdecimal():
            state = "SOURCE_SITE_FK_INVALID"
        elif int(site_ref) not in valid_sites:
            state = "SOURCE_SITE_FK_NOT_IN_V1"
        else:
            state = "SOURCE_SITE_FK_PRESENT_IN_V1"
        result[int(raw_id)] = state
    return result

def classify_source_value(raw: str | None) -> str:
    """Classify missing sentinels distinctly from actual unresolved text."""
    if not _present(raw):
        return "EMPTY"
    if raw.strip() in {"-", "???", "\\\\"}:
        return "MISSING_SENTINEL"
    occurrences = parse_source_minutes(raw)
    if not occurrences:
        return "UNPARSED_TEXT"
    return "SINGLE" if len(occurrences) == 1 else "MULTI"


def _present(value: Any) -> bool:
    return value is not None and bool(str(value).strip())


def _equal_optional(value: Any, expected: Any) -> bool:
    if not _present(expected):
        return not _present(value)
    return value == expected


def classify_owner(raw: str | None, owner: dict, children: list[dict]) -> str:
    """Exclusive status, preserving the distinctions between raw and scalar.

    Legacy canonical may store raw at either bbkt_reference or
    minutes_legacy_raw. Only a complete exact child sequence is accepted.
    """
    parsed = parse_source_minutes(raw)
    raw_present = _present(raw)
    actual_raw = [owner.get("bbkt_reference"), owner.get("minutes_legacy_raw")]
    has_exact_raw = any(value == raw for value in actual_raw) if raw_present else True
    has_other_raw = any(_present(value) for value in actual_raw)
    if not raw_present and has_other_raw:
        return "SOURCE_EMPTY_TARGET_RAW_PRESENT_REVIEW"
    if raw_present and not has_exact_raw:
        return ("SOURCE_RAW_MISSING" if not has_other_raw
                else "SOURCE_RAW_DIFFERENT")
    if not parsed:
        if children or _present(owner.get("minutes_recorded_on")):
            return "SOURCE_UNPARSED_TARGET_DATE_REVIEW"
        return "SOURCE_UNPARSED_RAW_PRESERVED" if raw_present else "SOURCE_EMPTY_TARGET_EMPTY"
    if len(children) != len(parsed):
        return "CHILD_COUNT_MISMATCH"
    for child, expected in zip(children, parsed):
        for key in ("ordinal", "recorded_on", "legacy_raw", "source_format", "precision"):
            left = child.get(key)
            right = expected[key]
            if key == "recorded_on":
                left, right = str(left), right.isoformat()
            if left != right:
                return "CHILD_CONTENT_OR_ORDER_MISMATCH"
        if not _equal_optional(child.get("recorded_time"), expected["recorded_time"]):
            return "CHILD_TIME_MISMATCH"
    if len(parsed) == 1:
        if str(owner.get("minutes_recorded_on") or "")[:10] != parsed[0]["recorded_on"].isoformat():
            return "SCALAR_SINGLETON_MISMATCH"
    elif _present(owner.get("minutes_recorded_on")):
        return "SCALAR_MULTIDATE_AMBIGUOUS_REVIEW"
    return "EXACT_SOURCE_PRESERVED"


def audit_cohort(source: dict[int, str | None], owners: list[dict],
                 children: list[dict], *, source_site_fks: dict[int, str] | None = None) -> dict:
    """Whole source cohort; absent canonical owners are inventoried, not hidden."""
    grouped: dict[int, list[dict]] = defaultdict(list)
    owner_ids: set[Any] = set()
    for owner in owners:
        ident = owner["legacy_id"]
        if ident not in source:
            continue
        grouped[ident].append(owner)
        if owner.get("outcome_id") is not None:
            owner_ids.add(owner["outcome_id"])
    child_map: dict[Any, list[dict]] = defaultdict(list)
    for row in children:
        if row["outcome_id"] not in owner_ids:
            raise ValueError("BLOCKED=V61_ORPHAN_CHILD")
        child_map[row["outcome_id"]].append(row)
    for group in child_map.values():
        group.sort(key=lambda x: (x["ordinal"] is None, x["ordinal"] or 0))
    classes: Counter[str] = Counter()
    parse_classes: Counter[str] = Counter()
    missing_by_source_class: Counter[str] = Counter()
    missing_by_site_fk: Counter[str] = Counter()
    total_children = 0
    for ident, raw in source.items():
        parsed = parse_source_minutes(raw)
        parse_class = classify_source_value(raw)
        parse_classes[parse_class] += 1
        matches = grouped.get(ident, [])
        if not matches:
            classes["CANONICAL_CASE_MISSING"] += 1
            missing_by_source_class[parse_class] += 1
            if source_site_fks is not None:
                missing_by_site_fk[source_site_fks[ident]] += 1
        elif len(matches) != 1:
            classes["CANONICAL_CASE_DUPLICATE"] += 1
        elif matches[0].get("outcome_id") is None:
            classes["CANONICAL_OUTCOME_MISSING"] += 1
        else:
            cs = child_map[matches[0]["outcome_id"]]
            total_children += len(cs)
            classes[classify_owner(raw, matches[0], cs)] += 1
    assert sum(classes.values()) == len(source)
    return {
        "status": "V61_READ_ONLY_SOURCE_CANONICAL_INVENTORY",
        "source_rows": 1543,
        "source_identified_cases": len(source),
        "parse_classes": dict(sorted(parse_classes.items())),
        "canonical_missing_by_source_class": dict(sorted(missing_by_source_class.items())),
        "canonical_missing_by_source_site_fk": dict(sorted(missing_by_site_fk.items())),
        "canonical_classes": dict(sorted(classes.items())),
        "observed_child_rows": total_children,
        "case_ids_exported": 0,
        "raw_source_exported": False,
        "signed_documents_verified": False,
        "human_reviews_completed": 0,
        "historical_writes_authorized": 0,
        "database_writes": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    args = parser.parse_args()
    path = args.snapshot.resolve()
    if path.name != "legacy_snapshot.json" or path.parent.name != "phase3c":
        raise ValueError("BLOCKED=V61_SNAPSHOT_PATH")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.snapshot_sha256:
        raise ValueError("BLOCKED=V61_SNAPSHOT_SHA")
    snapshot = json.loads(raw)
    source = source_minutes(snapshot)
    site_fks = site_fk_provenance(snapshot)
    if set(site_fks) != set(source):
        raise ValueError("BLOCKED=V63_SOURCE_FK_ID_COHORT")
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool
    url = database_url_from_runtime_file("/etc/gxp/runtime.env")
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 8})
    try:
        with engine.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            con.exec_driver_sql("SET LOCAL statement_timeout = '30000ms'")
            if con.exec_driver_sql("SHOW transaction_read_only").scalar_one() != "on":
                raise ValueError("BLOCKED=V61_READ_ONLY")
            if con.exec_driver_sql("SELECT current_database()").scalar_one() != REHEARSAL_DB:
                raise ValueError("BLOCKED=V61_DATABASE")
            if con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() != REQUIRED_REVISION:
                raise ValueError("BLOCKED=V61_ALEMBIC")
            owners = [dict(r) for r in con.execute(text("""
                SELECT c.legacy_inspection_id AS legacy_id,
                       o.id AS outcome_id, o.bbkt_reference,
                       o.minutes_legacy_raw, o.minutes_recorded_on
                FROM "case" c
                LEFT JOIN inspection_outcome o ON o.case_id = c.id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY c.legacy_inspection_id, c.id
                LIMIT 20001
            """)).mappings()]
            if len(owners) >= 20001:
                raise ValueError("BLOCKED=V61_OWNER_LIMIT")
            children = [dict(r) for r in con.execute(text("""
                SELECT o.id AS outcome_id, m.ordinal, m.recorded_on,
                       m.recorded_time, m.legacy_raw, m.source_format, m.precision
                FROM inspection_minutes_record m
                JOIN inspection_outcome o ON o.id = m.inspection_outcome_id
                JOIN "case" c ON c.id = o.case_id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY o.id, m.ordinal
                LIMIT 20001
            """)).mappings()]
            if len(children) >= 20001:
                raise ValueError("BLOCKED=V61_CHILD_LIMIT")
            output = audit_cohort(source, owners, children, source_site_fks=site_fks)
            output["source_site_fk_classes"] = dict(sorted(Counter(site_fks.values()).items()))
            con.rollback()
    finally:
        engine.dispose()
    print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        reason = str(exc)
        if isinstance(exc, ValueError) and reason.startswith("BLOCKED=V61_"):
            print(reason)
        else:
            print("BLOCKED=V61_AUDIT_FAILED")
        raise SystemExit(2)
