"""V143: read-only source-owner parity against pinned raw XLSB coordinate projection.

No inference from CAPA submission to dossier dates; no data writes, migration
permission or legal-document authenticity claims.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from tools.audit_legacy_case_parity_readonly import (
    REQUIRED_REVISION, REHEARSAL_DB, database_url_from_runtime_file,
)
from backend.app.domain.inspection_periods import (
    InspectionPeriodSourceState, parse_legacy_inspection_periods,
)

SOURCE_SHA = "3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f"
WORKBOOK_SHA = "c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d"
SOURCE_SCHEMA = "gxp-db-ktra-source-owner-projection/v143"
EXPECTED_SOURCE_IDS = 1533
FIELDS = {
    "submitted_on": "case_application",
    "dossier_code": "case_application",
    "assessed_on": "case_assessment",
    "assessment_result": "case_assessment",
    "outcome_result": "inspection_outcome",
}

def require(ok: bool, label: str) -> None:
    if not ok:
        raise ValueError("BLOCKED=V143_" + label)

def stamp(value):
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    text_value = str(value).strip()
    return None if text_value in ("", "-", "???", "\\") else text_value

def source_calendar_date(value):
    """Only unambiguous, explicit dates are comparable to canonical DATE.

    A repeated VBA date in one cell, unresolved abbreviation or Excel serial
    in a textual column is not permission to choose one date.
    """
    if value is None:
        return None, False
    if not isinstance(value,str):
        return None, True
    candidate=value.strip()
    if candidate in ("","-","???","\\"):
        return None, False
    try:
        parsed=date.fromisoformat(candidate)
    except ValueError:
        return None, True
    return parsed.isoformat(), False


def calendar_date_category(source_value, actual_value):
    expected, unresolved=source_calendar_date(source_value)
    if unresolved:
        return "SOURCE_DATE_UNRESOLVED_REVIEW"
    observed=stamp(actual_value)
    if expected is None:
        return "EMPTY_BOTH" if observed is None else "SOURCE_EMPTY_CANONICAL_PRESENT_REVIEW"
    if observed is None:
        return "SOURCE_PRESENT_CANONICAL_MISSING"
    return "EXACT" if expected==observed else "DIFFERENT_REVIEW"


def category(source_value, actual_value):
    expected, observed = stamp(source_value), stamp(actual_value)
    if expected is None:
        return "EMPTY_BOTH" if observed is None else "SOURCE_EMPTY_CANONICAL_PRESENT_REVIEW"
    if observed is None:
        return "SOURCE_PRESENT_CANONICAL_MISSING"
    return "EXACT" if expected == observed else "DIFFERENT_REVIEW"

def inspection_category(raw, owner):
    # pyxlsb exposes 477 actual inspection date cells as Excel day serials.
    # Preserve the raw V143 provenance file, normalize only for source parsing.
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if not (raw == int(raw) and 1 <= raw <= 2958465):
            return "SOURCE_UNRESOLVED"
        raw = (date(1899, 12, 30) + timedelta(days=int(raw))).isoformat()
    parsed = parse_legacy_inspection_periods(raw)
    if parsed.state != InspectionPeriodSourceState.KNOWN:
        return "SOURCE_UNRESOLVED"
    if len(parsed.segments) != 1:
        if (stamp(owner.get("inspected_on")) is None
                and stamp(owner.get("inspected_to_on")) is None):
            return "MULTIVISIT_SCALARS_EMPTY"
        return "MULTIVISIT_SCALARS_PRESENT_REVIEW"
    visit = parsed.segments[0]
    observed_start = stamp(owner.get("inspected_on"))
    observed_end = stamp(owner.get("inspected_to_on"))
    if observed_start == visit.started_on.isoformat() and observed_end == visit.ended_on.isoformat():
        return "EXACT_SINGLE_PERIOD"
    if observed_start == visit.ended_on.isoformat() and observed_end is None:
        return "SOURCE_END_AS_SCALAR_START_REVIEW"
    return "SOURCE_SINGLE_PERIOD_DIFFERS_REVIEW"

def segment_category(raw, children):
    if children is None:
        return "CHILDREN_NOT_READ"
    if not children:
        return "CHILDREN_MISSING"
    if isinstance(raw, (int,float)) and not isinstance(raw,bool):
        if raw!=int(raw) or not 1<=raw<=2958465:
            return "SOURCE_UNRESOLVED"
        raw=(date(1899,12,30)+timedelta(days=int(raw))).isoformat()
    parsed=parse_legacy_inspection_periods(raw)
    if parsed.state!=InspectionPeriodSourceState.KNOWN:
        return "SOURCE_UNRESOLVED"
    if len(parsed.segments)!=len(children):
        return "CHILD_COUNT_DIFFERENT"
    for expected, actual in zip(parsed.segments,children):
        if (type(actual.get("ordinal")) is not int
            or actual["ordinal"]!=expected.ordinal
            or stamp(actual.get("started_on"))!=expected.started_on.isoformat()
            or stamp(actual.get("ended_on"))!=expected.ended_on.isoformat()):
            return "CHILD_CONTENT_DIFFERENT"
    return "ORDERED_CHILDREN_EXACT"


def compare_source_owner(source_records, db_rows, *, segment_rows=None):
    source={}
    for record in source_records:
        ident=record.get("legacy_inspection_id")
        require(type(ident) is int and ident > 0 and ident not in source,
                "SOURCE_IDENTITY")
        source[ident]=record
    require(len(source)==EXPECTED_SOURCE_IDS,"SOURCE_POPULATION")
    canonical={}
    for row in db_rows:
        ident=row.get("legacy_inspection_id")
        require(type(ident) is int and ident > 0 and ident not in canonical,
                "CANONICAL_OWNER_CARDINALITY")
        canonical[ident]=row
    require(set(canonical) <= set(source),"UNEXPECTED_CANONICAL_ID")
    children_by_owner=None
    if segment_rows is not None:
        children_by_owner={}
        for child in segment_rows:
            owner=child.get("inspection_outcome_id")
            require(owner is not None,"CHILD_OWNER_MISSING")
            children_by_owner.setdefault(str(owner),[]).append(child)
        for children in children_by_owner.values():
            ordinals=[child.get("ordinal") for child in children]
            require(all(type(i) is int and i>0 for i in ordinals)
                    and ordinals==sorted(ordinals)
                    and len(ordinals)==len(set(ordinals)),
                    "CHILD_ORDER_INVALID")
    counts=Counter()
    source_date_quality=Counter()
    for record in source_records:
        for field in ("submitted_on","assessed_on"):
            _,unresolved=source_calendar_date(record.get(field))
            if unresolved:
                source_date_quality[field]+=1
    details=[]
    for ident, expected in sorted(source.items()):
        observed=canonical.get(ident)
        if observed is None:
            counts["OWNER:CASE_MISSING"]+=1
            details.append({"legacy_inspection_id":ident,"status":"CASE_MISSING",
                            "migration_authorized":False})
            continue
        require(observed.get("case_id") is not None,"CANONICAL_CASE_ID")
        source_site=expected.get("legacy_site_id")
        target_site=observed.get("legacy_site_id")
        site_same=(source_site is not None and target_site is not None
                   and str(source_site)==str(target_site))
        if not site_same:
            counts["OWNER:SITE_MISMATCH"]+=1
            details.append({"legacy_inspection_id":ident,"status":"SITE_MISMATCH",
                            "migration_authorized":False})
            continue
        counts["OWNER:JOIN_MATCH"]+=1
        row_detail={"legacy_inspection_id":ident,"status":"JOIN_MATCH",
                    "source_row":expected.get("excel_row_number"),
                    "case_id":str(observed["case_id"]),
                    "migration_authorized":False,"comparisons":{}}
        for field,owner in FIELDS.items():
            if observed.get(owner+"_id") is None:
                classification="OWNER_MISSING"
            else:
                classification=(calendar_date_category(expected.get(field),observed.get(field))
                                if field in {"submitted_on","assessed_on"}
                                else category(expected.get(field),observed.get(field)))
            counts[field+":"+classification]+=1
            row_detail["comparisons"][field]=classification
        if observed.get("inspection_outcome_id") is None:
            period="OWNER_MISSING"
        else:
            period=inspection_category(expected.get("source_inspection_period"),
                                       observed)
        counts["inspection_period:"+period]+=1
        row_detail["comparisons"]["inspection_period"]=period
        if observed.get("inspection_outcome_id") is None:
            child_result="OWNER_MISSING"
        else:
            owner=str(observed["inspection_outcome_id"])
            children=None if children_by_owner is None else children_by_owner.get(owner,[])
            child_result=segment_category(expected.get("source_inspection_period"),children)
        counts["inspection_children:"+child_result]+=1
        row_detail["comparisons"]["inspection_children"]=child_result
        row_detail["visit_parity_confirmed"]=(
            period in {"EXACT_SINGLE_PERIOD", "MULTIVISIT_SCALARS_EMPTY"}
            and child_result=="ORDERED_CHILDREN_EXACT")
        details.append(row_detail)
    require(sum(n for k,n in counts.items() if k.startswith("OWNER:"))
            == EXPECTED_SOURCE_IDS,"OWNER_ACCOUNTING")
    summary={"schema":"gxp-source-owner-reconciliation/v143",
             "source_workbook_sha256":WORKBOOK_SHA,
             "source_projection_sha256":SOURCE_SHA,
             "source_ids":EXPECTED_SOURCE_IDS,
             "canonical_cases":len(canonical),
             "persisted_segments_read":None if segment_rows is None else len(segment_rows),
             "classifications":dict(sorted(counts.items())),
             "source_date_unresolved":dict(sorted(source_date_quality.items())),
             "historical_writes_authorized":0,
             "database_mutated":False,
             "source_at_original_import_proven":False,
             "document_authenticity_verified":False}
    return summary,details

def _read_source(path):
    data=path.read_bytes()
    require(sha256(data).hexdigest()==SOURCE_SHA,"SOURCE_SHA")
    payload=json.loads(data)
    require(isinstance(payload,dict)
            and payload.get("schema_version")==SOURCE_SCHEMA
            and payload.get("source_workbook_sha256")==WORKBOOK_SHA
            and payload.get("historical_writes_authorized") is False
            and payload.get("source_population")==EXPECTED_SOURCE_IDS
            and isinstance(payload.get("records"),list),"SOURCE_CONTRACT")
    return payload["records"]

SQL = """
SELECT c.legacy_inspection_id, c.id::text AS case_id,
       s.legacy_site_id,
       a.id::text AS case_application_id,
       a.submitted_on, a.dossier_code,
       aa.id::text AS case_assessment_id,
       aa.assessed_on, aa.assessment_result,
       o.id::text AS inspection_outcome_id,
       o.outcome_result, o.inspected_on, o.inspected_to_on
FROM "case" c
JOIN site s ON s.id=c.site_id
LEFT JOIN case_application a ON a.case_id=c.id
LEFT JOIN case_assessment aa ON aa.case_id=c.id
LEFT JOIN inspection_outcome o ON o.case_id=c.id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id
LIMIT 20001
"""

SEGMENT_SQL = """
SELECT o.id::text AS inspection_outcome_id, seg.ordinal,
       seg.started_on, seg.ended_on
FROM inspection_period_segment seg
JOIN inspection_outcome o ON o.id=seg.inspection_outcome_id
JOIN "case" c ON c.id=o.case_id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY o.id, seg.ordinal
LIMIT 20001
"""

def _fetch_db(runtime_env):
    url=database_url_from_runtime_file(runtime_env)
    engine=create_engine(url,poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            require(connection.exec_driver_sql(
                "SHOW transaction_read_only").scalar_one()=="on",
                "TRANSACTION_NOT_READ_ONLY")
            require(connection.exec_driver_sql(
                "SELECT current_database()").scalar_one()==REHEARSAL_DB,
                "DATABASE_MISMATCH")
            require(connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version").scalar_one()
                ==REQUIRED_REVISION,"REVISION_DRIFT")
            rows=[dict(x) for x in connection.execute(text(SQL)).mappings()]
            require(len(rows)<20001,"QUERY_LIMIT")
            children=[dict(x) for x in connection.execute(text(SEGMENT_SQL)).mappings()]
            require(len(children)<20001,"CHILD_QUERY_LIMIT")
            connection.rollback()
            return rows,children
    finally:
        engine.dispose()

def _private_output(path,summary,details):
    require(path.parent.is_dir() and path.parent.stat().st_mode & 0o077 == 0
            and not path.exists() and not path.is_symlink(),
            "PRIVATE_NEW_FILE_REQUIRED")
    with path.open("x",encoding="utf-8") as handle:
        json.dump({"schema":"gxp-source-owner-private-review/v143",
                   "summary":summary,"records":details,
                   "migration_authorized":False},handle,ensure_ascii=False,indent=2)
    path.chmod(0o600)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-projection",type=Path,required=True)
    parser.add_argument("--runtime-env",choices=["/etc/gxp/runtime.env"],required=True)
    parser.add_argument("--private-output",type=Path)
    args=parser.parse_args()
    try:
        source=_read_source(args.source_projection)
        rows,children=_fetch_db(args.runtime_env)
        report,details=compare_source_owner(source,rows,segment_rows=children)
        if args.private_output is not None:
            _private_output(args.private_output,report,details)
    except Exception as exc:
        value=str(exc)
        print(value if value.startswith("BLOCKED=V143_") else
              "BLOCKED=V143_READ_ONLY_COMPARE_FAILED:"+type(exc).__name__,
              file=sys.stderr)
        return 2
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
