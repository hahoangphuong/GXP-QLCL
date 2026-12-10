"""V154 read-only evidence limits for 369 source grades in FinalEvaluation.

The original 09-Sep-2026 phase2_import.py commits do not assign
final_evaluation. Row timestamps and row_version are owner-wide metadata,
NEVER proof of field mutation or historical source/version.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from tools.audit_legacy_case_parity_readonly import (
    database_url_from_runtime_file, REQUIRED_REVISION, REHEARSAL_DB
)
from tools.audit_v153_grade_cross_owner_readonly import analyze as v153_analyze, value

SOURCE_SHA="3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f"
PACK_SHA="69cc2a1c3c0c2b205ff04d709d1586f5fe49b527e645a3ec21066aa6b91e50ce"
V153_SHA="ca4804d34c05f283c0782009bf1e274cfbf5d9ea55e6221cba476ffa108e321f"
CREATE_DAY=date(2026,9,9)
SQL="""SELECT c.legacy_inspection_id,c.id::text AS case_id,s.legacy_site_id,
o.id::text AS outcome_id,o.outcome_result,o.final_evaluation,
o.created_at,o.updated_at,o.row_version,
aa.id::text AS assessment_id,aa.assessment_result
FROM "case" c JOIN site s ON s.id=c.site_id
LEFT JOIN inspection_outcome o ON o.case_id=c.id
LEFT JOIN case_assessment aa ON aa.case_id=c.id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id LIMIT 20001"""

def require(ok,reason):
    if not ok: raise ValueError("BLOCKED=V154_"+reason)

def timestamp(value):
    require(isinstance(value,datetime) and value.tzinfo is not None
            and value.utcoffset() is not None,"TIMESTAMP_TYPE")
    return value.astimezone(timezone.utc)

def timing(created,updated,row_version):
    c,u=timestamp(created),timestamp(updated)
    require(u>=c,"TIMESTAMP_REGRESSION")
    require(type(row_version) is int and row_version>0,"ROW_VERSION")
    day="BEFORE_IMPORT_DAY" if c.date()<CREATE_DAY else (
        "ON_IMPORT_DAY" if c.date()==CREATE_DAY else "AFTER_IMPORT_DAY")
    modification="TIMESTAMPS_EQUAL" if c==u else (
        "UPDATED_ON_IMPORT_DAY" if u.date()==CREATE_DAY else
        "UPDATED_AFTER_IMPORT_DAY")
    version="VERSION_ONE" if row_version==1 else (
        "VERSION_TWO" if row_version==2 else "VERSION_THREE_OR_MORE")
    return (day,modification,version)

def build(source,pack,verified_v153,rows):
    recomputed=v153_analyze(source,pack,rows)
    require(recomputed==verified_v153,"V153_REPLAY_DRIFT")
    src={x["legacy_inspection_id"]:x for x in source["records"]}
    require(len(src)==1533,"SOURCE_IDENTITY")
    packets={x["legacy_inspection_id"]:x for x in pack["packets"]}
    require(len(packets)==764,"PACKET_COUNT")
    classification=Counter()
    metadata=Counter()
    metadata_by_group=Counter()
    group_counts=Counter()
    for row in rows:
        ident=row["legacy_inspection_id"]
        grade=value(src[ident].get("outcome_result"))
        primary=value(row["outcome_result"])
        final=value(row["final_evaluation"])
        if grade is None or grade!=final:
            continue
        if primary is None:
            group="SOURCE_GRADE_FINAL_MATCH_PRIMARY_EMPTY"
        elif primary!=grade:
            group="SOURCE_GRADE_FINAL_MATCH_PRIMARY_DIFFERENT"
        else:
            group="SOURCE_GRADE_FINAL_MATCH_PRIMARY_MATCH"
        group_counts[group]+=1
        if group=="SOURCE_GRADE_FINAL_MATCH_PRIMARY_EMPTY":
            require(ident not in packets,"369_PACKET_OVERLAP")
            require(row["assessment_id"] is not None,"369_ASSESSMENT_OWNER")
        if group=="SOURCE_GRADE_FINAL_MATCH_PRIMARY_DIFFERENT":
            require(ident in packets and packets[ident]["cross_owner_observation"]==
                    "OUTCOME_CURRENT_VALUE_PROTECTED","EXCEPTION_OWNER_SCOPE")
        t=timing(row["created_at"],row["updated_at"],row["row_version"])
        label="|".join(t)
        metadata[label]+=1
        metadata_by_group[group+"|"+label]+=1
    require(group_counts=={
        "SOURCE_GRADE_FINAL_MATCH_PRIMARY_EMPTY":369,
        "SOURCE_GRADE_FINAL_MATCH_PRIMARY_DIFFERENT":1,
        "SOURCE_GRADE_FINAL_MATCH_PRIMARY_MATCH":86,
    },"GRADE_COHORT_DRIFT")
    require(sum(metadata.values())==456 and sum(metadata_by_group.values())==456,
            "METADATA_BALANCE")
    return {
        "schema":"gxp-v154-final-evaluation-origin-limits/v1",
        "input_v153_sha256":V153_SHA,
        "matched_cases":1496,
        "grade_final_equal_cases":456,
        "case_groups":dict(sorted(group_counts.items())),
        "owner_metadata_aggregate":dict(sorted(metadata.items())),
        "owner_metadata_by_group":dict(sorted(metadata_by_group.items())),
        "historical_importer_code_inspected":[
            "61410361e44d","4160bbfcacb2","66bf1dfab0fe"],
        "historical_importer_direct_final_evaluation_assignment_observed":False,
        "later_final_evaluation_writer_identified":False,
        "row_update_proves_final_evaluation_edit":False,
        "row_version_proves_field_change":False,
        "source_at_original_import_authenticated":False,
        "original_import_execution_identity_proven":False,
        "immutable_field_change_history_proven":False,
        "primary_document_verified":False,
        "field_adjudications_verified":0,
        "historical_writes_authorized":False,
        "database_writes":0,
        "status":"OWNER_WIDE_METADATA_ONLY_NO_FIELD_LEVEL_PROVENANCE",
    }

def run(source,pack,v153):
    url=database_url_from_runtime_file("/etc/gxp/runtime.env")
    engine=create_engine(url,poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            require(conn.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READ_ONLY")
            require(conn.exec_driver_sql("SELECT current_database()").scalar_one()==REHEARSAL_DB,"DB_TARGET")
            require(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()==REQUIRED_REVISION,"ALEMBIC")
            conn.exec_driver_sql("SET LOCAL statement_timeout='120s'")
            conn.exec_driver_sql("SET LOCAL lock_timeout='5s'")
            rows=[dict(r) for r in conn.execute(text(SQL)).mappings()]
            require(len(rows)<20001,"QUERY_LIMIT")
            out=build(source,pack,v153,rows)
            conn.rollback()
            return out
    finally:
        engine.dispose()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--pack-v151",type=Path,required=True)
    p.add_argument("--aggregate-v153",type=Path,required=True)
    p.add_argument("--private-output",type=Path,required=True)
    a=p.parse_args()
    try:
        def checked(path,sha,reason):
            raw=path.read_bytes()
            require(sha256(raw).hexdigest()==sha,reason)
            return json.loads(raw)
        source=checked(a.source,SOURCE_SHA,"SOURCE_SHA")
        pack=checked(a.pack_v151,PACK_SHA,"PACK_SHA")
        v153=checked(a.aggregate_v153,V153_SHA,"V153_SHA")
        result=run(source,pack,v153)
        dest=a.private_output
        require(dest.parent.is_dir() and not dest.parent.is_symlink() and
                dest.parent.stat().st_mode&0o077==0 and
                not dest.exists() and not dest.is_symlink(),"PRIVATE_OUTPUT")
        with dest.open("x",encoding="utf-8") as f:
            json.dump(result,f,sort_keys=True,indent=2)
        dest.chmod(0o600)
        print(json.dumps(result,sort_keys=True,indent=2))
        print("PRIVATE_V154_SHA256="+sha256(dest.read_bytes()).hexdigest())
        return 0
    except Exception as e:
        msg=str(e)
        print(msg if msg.startswith("BLOCKED=V154_") or
              msg.startswith("BLOCKED=V153_") else
              "BLOCKED=V154_READ_ONLY_FAILED:"+type(e).__name__,file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
