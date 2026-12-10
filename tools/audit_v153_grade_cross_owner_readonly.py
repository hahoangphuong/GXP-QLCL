"""V153 read-only rehearsal comparison of legacy Đ. giá with Outcome/FinalEvaluation.

Source equality is a current observation, never a write instruction or proof
of original importer execution. No per-case data is printed or persisted.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from tools.audit_legacy_case_parity_readonly import (
    database_url_from_runtime_file, REQUIRED_REVISION, REHEARSAL_DB,
)

SOURCE_SHA="3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f"
PACK_SHA="69cc2a1c3c0c2b205ff04d709d1586f5fe49b527e645a3ec21066aa6b91e50ce"
WORKBOOK_SHA="c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d"
SQL="""SELECT c.legacy_inspection_id,c.id::text AS case_id,s.legacy_site_id,
o.id::text AS outcome_id,o.outcome_result,o.final_evaluation,
aa.id::text AS assessment_id,aa.assessment_result
FROM "case" c JOIN site s ON s.id=c.site_id
LEFT JOIN inspection_outcome o ON o.case_id=c.id
LEFT JOIN case_assessment aa ON aa.case_id=c.id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id LIMIT 20001"""

def guard(ok,code):
    if not ok: raise ValueError("BLOCKED=V153_"+code)

def value(v):
    if v is None: return None
    s=str(v).strip()
    return s if s not in ("","-","???","\\") else None

def comparison(src,owner):
    a,b=value(src),value(owner)
    if a is None: return "SOURCE_EMPTY_OWNER_EMPTY" if b is None else "SOURCE_EMPTY_OWNER_PRESENT"
    if b is None: return "SOURCE_PRESENT_OWNER_EMPTY"
    return "SOURCE_EQUALS_OWNER" if a==b else "SOURCE_DIFFERS_OWNER"

def check_inputs(source,review):
    guard(type(source) is dict and source.get("schema_version")==
          "gxp-db-ktra-source-owner-projection/v143" and
          source.get("source_workbook_sha256")==WORKBOOK_SHA and
          source.get("source_population")==1533, "SOURCE_SCHEMA")
    guard(type(review) is dict and review.get("schema")==
          "gxp-v151-private-assessment-evidence-review/v1" and
          review.get("assessment_packets")==764 and review.get("evidence_verified")==0
          and review.get("approved_fields")==0 and
          review.get("historical_writes_authorized") is False and
          review.get("database_writes")==0 and
          review.get("source_projection_sha256")==SOURCE_SHA, "REVIEW_CONTRACT")
    sources={}
    for s in source["records"]:
        k=s.get("legacy_inspection_id")
        guard(type(k) is int and k>0 and k not in sources,"SOURCE_ID")
        sources[k]=s
    guard(len(sources)==1533,"SOURCE_COUNT")
    packets={}
    seen_cases=set()
    for p in review["packets"]:
        k=p.get("legacy_inspection_id")
        guard(k in sources and k not in packets and
              isinstance(p.get("case_id"),str) and p["case_id"] not in seen_cases
              and p.get("target_owner")=="case_assessment"
              and p.get("historical_candidate_holder")=="inspection_outcome"
              and p.get("field_to_review")=="assessment_result"
              and p.get("assessment_source_comparison")==
                    "SOURCE_PRESENT_CANONICAL_MISSING"
              and p.get("write_authorized") is False
              and p.get("approval_reference") is None
              and p.get("proposed_replacement_value") is None
              and p.get("source_row")==sources[k].get("excel_row_number"),
              "PACKET_IDENTITY")
        packets[k]=p
        seen_cases.add(p["case_id"])
    guard(len(packets)==764 and
          dict(Counter(p["cohort"] for p in packets.values()))==
          {"P390":390,"OTHER":374},"PACKET_COUNT")
    guard(sum(p.get("cross_owner_observation")=="OUTCOME_CURRENT_VALUE_PROTECTED"
              for p in packets.values())==674,"PROTECTED_COUNT")
    return sources,packets

def analyze(source,review,db_rows):
    sources,packets=check_inputs(source,review)
    db={}
    for row in db_rows:
        k=row.get("legacy_inspection_id")
        guard(type(k) is int and k not in db,"DB_ID")
        db[k]=row
    guard(len(db)==1496 and set(db)<=set(sources),"DB_COUNT")
    counts=Counter()
    protected=Counter()
    packet_cross=Counter()
    grade_final=Counter()
    for k,dbrow in db.items():
        src=sources[k]
        guard(dbrow.get("case_id") is not None and
              dbrow.get("legacy_site_id") is not None and
              str(dbrow["legacy_site_id"])==str(src.get("legacy_site_id")),
              "CASE_SITE")
        guard(dbrow.get("outcome_id") and dbrow.get("assessment_id"),"OWNER_CARDINALITY")
        if k in packets:
            guard(dbrow["case_id"]==packets[k]["case_id"],"CASE_DRIFT")
            guard(value(src.get("assessment_result")) is not None and
                  value(dbrow.get("assessment_result")) is None and
                  value(src.get("assessment_result"))==value(dbrow.get("outcome_result")),
                  "V152_INVARIANT_DRIFT")
        grade=src.get("outcome_result")
        primary=comparison(grade,dbrow.get("outcome_result"))
        final=comparison(grade,dbrow.get("final_evaluation"))
        cohort="PROTECTED_674" if k in packets and packets[k].get("cross_owner_observation")==\
                 "OUTCOME_CURRENT_VALUE_PROTECTED" else (
               "ASSESSMENT_OTHER_90" if k in packets else "OTHER_732")
        counts[primary]+=1
        grade_final[final]+=1
        counts["JOINT|"+primary+"|"+final]+=1
        packet_cross[cohort+"|"+primary+"|"+final]+=1
        if cohort=="PROTECTED_674":
            guard(primary=="SOURCE_DIFFERS_OWNER" or
                  primary=="SOURCE_EMPTY_OWNER_PRESENT","PROTECTED_SCOPE_DRIFT")
            protected[final]+=1
    guard(sum(counts[k] for k in (
        "SOURCE_EMPTY_OWNER_EMPTY","SOURCE_EMPTY_OWNER_PRESENT",
        "SOURCE_PRESENT_OWNER_EMPTY","SOURCE_EQUALS_OWNER",
        "SOURCE_DIFFERS_OWNER"))==1496,"GRADE_PRIMARY_BALANCE")
    guard(sum(grade_final.values())==1496 and
          sum(v for k,v in packet_cross.items() if k.startswith("PROTECTED_674|"))==674 and
          sum(v for k,v in packet_cross.items() if k.startswith("ASSESSMENT_OTHER_90|"))==90 and
          sum(v for k,v in packet_cross.items() if k.startswith("OTHER_732|"))==732,
          "DISJOINT_BALANCE")
    return {"schema":"gxp-v153-rehearsal-grade-cross-owner-evidence/v1",
        "source_ids":1533,"matched_case_count":1496,"assessment_packets":764,
        "protected_outcome_cases":674,
        "grade_primary":{k:v for k,v in sorted(counts.items()) if not k.startswith("JOINT|")},
        "grade_final":dict(sorted(grade_final.items())),
        "joint_grade_primary_final":{k:v for k,v in sorted(counts.items()) if k.startswith("JOINT|")},
        "packet_cohort_joint":dict(sorted(packet_cross.items())),
        "protected_grade_final":dict(sorted(protected.items())),
        "source_grade_in_final_is_not_authoritative":True,
        "historical_import_execution_sha_verified":False,
        "post_import_field_history_verified":False,
        "field_adjudications_verified":0,
        "automatic_repairs_eligible":0,"historical_writes_authorized":False,
        "database_writes":0}

def run(source,pack):
    url=database_url_from_runtime_file("/etc/gxp/runtime.env")
    engine=create_engine(url,poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            guard(conn.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READ_ONLY")
            guard(conn.exec_driver_sql("SELECT current_database()").scalar_one()==REHEARSAL_DB,"DB_NAME")
            guard(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()==REQUIRED_REVISION,"ALEMBIC")
            conn.exec_driver_sql("SET LOCAL statement_timeout='120s'")
            conn.exec_driver_sql("SET LOCAL lock_timeout='5s'")
            rows=[dict(r) for r in conn.execute(text(SQL)).mappings()]
            guard(len(rows)<20001,"QUERY_LIMIT")
            result=analyze(source,pack,rows)
            conn.rollback()
            return result
    finally: engine.dispose()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-projection",type=Path,required=True)
    p.add_argument("--private-v151-packets",type=Path,required=True)
    p.add_argument("--private-output",type=Path,required=True)
    a=p.parse_args()
    try:
        raw=a.source_projection.read_bytes()
        rawpack=a.private_v151_packets.read_bytes()
        guard(sha256(raw).hexdigest()==SOURCE_SHA,"SOURCE_SHA")
        guard(sha256(rawpack).hexdigest()==PACK_SHA,"PACK_SHA")
        source,pack=json.loads(raw),json.loads(rawpack)
        check_inputs(source,pack)
        output=run(source,pack)
        target=a.private_output
        guard(target.parent.is_dir() and not target.parent.is_symlink() and
              target.parent.stat().st_mode&0o077==0 and
              not target.exists() and not target.is_symlink(),"PRIVATE_OUTPUT")
        with target.open("x",encoding="utf-8") as stream:
            json.dump(output,stream,ensure_ascii=False,sort_keys=True,indent=2)
        target.chmod(0o600)
        print(json.dumps(output,ensure_ascii=False,sort_keys=True,indent=2))
        print("V153_AGGREGATE_SHA256="+sha256(target.read_bytes()).hexdigest())
        return 0
    except Exception as exc:
        err=str(exc)
        print(err if err.startswith("BLOCKED=V153_") else
              "BLOCKED=V153_FAILED:"+type(exc).__name__,file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
