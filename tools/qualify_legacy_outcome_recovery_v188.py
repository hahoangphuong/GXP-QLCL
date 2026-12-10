"""V188: fail-closed source-attested Outcome recovery preflight, no writes.

Never execute V186/Batch4 here. No production connections. Pin both historical
source SHA and V185 manifest and re-run V187 full live integrity proof.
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

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.audit_legacy_post_recovery_v187 import (
    SOURCE_SHA, MANIFEST_SHA, REQUEST, SQL, AUDIT, audit,
    pinned, shape, gate as v187_gate
)
from tools.qualify_db_ktra_live_v175 import db_url
from tools.qualify_db_ktra_grade_owner_v173 import norm
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

SCHEMA = "gxp-v188-outcome-evidence-preflight/no-write/v1"
CANDIDATE_COUNTS = {
    ("OUTCOME_DASH_REVIEW", "DAT"): 348,
    ("OUTCOME_DASH_REVIEW", "GRADE"): 28,
    ("OUTCOME_DASH_REVIEW", "KH_DAT"): 26,
    ("OUTCOME_NULL_REVIEW", "DAT"): 27,
    ("OUTCOME_NULL_REVIEW", "GRADE"): 198,
    ("OUTCOME_NULL_REVIEW", "KH_DAT"): 6,
}
HOLD_COUNTS = {
    ("OUTCOME_DASH_REVIEW", "CONDITIONAL"): 1,
    ("OUTCOME_NULL_REVIEW", "REMEDIATION"): 5,
    ("OUTCOME_CONFLICT_REVIEW", "GRADE"): 528,
    ("OUTCOME_CONFLICT_REVIEW", "KH_DAT"): 19,
    ("OUTCOME_CONFLICT_REVIEW", "OTHER"): 1,
    ("OUTCOME_CONFLICT_REVIEW", "REMEDIATION"): 7,
}
EXPECTED_ROWS = 633

def require(ok, code):
    if not ok:
        raise RuntimeError("BLOCKED=V188_" + code)

def classify(v187_report, source):
    require(isinstance(v187_report,dict) and
            v187_report.get("schema")=="gxp-v187-post-v186/read-only/v1",
            "V187_SCHEMA")
    require(type(v187_report.get("assessment_verified")) is int
            and v187_report.get("assessment_verified")==764
            and type(v187_report.get("audit_verified")) is int
            and v187_report.get("audit_verified")==764
            and type(v187_report.get("database_writes")) is int
            and v187_report.get("database_writes")==0
            and v187_report.get("v186_request_id")==REQUEST,
            "V187_INTEGRITY")
    require(isinstance(source,dict) and isinstance(source.get("db.ktra"),list),
            "SOURCE_SCHEMA")
    ids={}
    for src in source["db.ktra"]:
        require(isinstance(src,dict),"SOURCE_ROW")
        raw=str(src.get("ID") or "").strip()
        if raw.isdecimal():
            key=int(raw)
            require(key not in ids,"SOURCE_DUP")
            ids[key]=src
    require(len(ids)==1533,"SOURCE_COUNT")
    safe=[]
    hold=[]
    safe_counts=Counter()
    hold_counts=Counter()
    rows=v187_report.get("private_outcome_rows")
    require(isinstance(rows,list) and len(rows)==1194,"OUTCOME_ROWS")
    seen=set()
    for r in rows:
        require(isinstance(r,dict),"OUTCOME_ROW")
        require(all(x in r for x in ("legacy_id","source_grade","source_shape",
                    "category","current_outcome","case_id","outcome_id",
                    "outcome_version")),"OUTCOME_FIELDS")
        require(isinstance(r["case_id"],str) and bool(r["case_id"])
                and isinstance(r["outcome_id"],str) and bool(r["outcome_id"])
                and type(r["outcome_version"]) is int
                and r["outcome_version"]>=1,"OUTCOME_OWNER")
        k=r["legacy_id"]
        require(type(k) is int and k in ids and k not in seen,"ROW_ID")
        seen.add(k)
        src=ids[k]
        require("Đ. giá" in src,"SOURCE_GRADE_FIELD")
        raw=src["Đ. giá"]
        require(isinstance(raw,(str,int)) and type(raw) is not bool,
                "SOURCE_GRADE_TYPE")
        require(r["source_grade"]==raw and r["source_shape"]==shape(raw),
                "SOURCE_VALUE")
        require(norm(raw) is not None,"SOURCE_EMPTY")
        category=r["category"]
        require(isinstance(category,str) and isinstance(r["source_shape"],str),
                "OUTCOME_CATEGORY_TYPE")
        key=(category,r["source_shape"])
        require(category in ("OUTCOME_DASH_REVIEW","OUTCOME_NULL_REVIEW",
                "OUTCOME_CONFLICT_REVIEW"),"CATEGORY")
        if key in CANDIDATE_COUNTS:
            require((r["current_outcome"] is None)
                    if category=="OUTCOME_NULL_REVIEW"
                    else (r["current_outcome"]=="-"),"OLD_PLACEHOLDER")
            # Textual outcomes are valid text and not grades; do not coerce.
            value=(normalize_legacy_inspection_grade(raw)
                   if r["source_shape"]=="GRADE" else raw)
            require(value is not None and norm(value) is not None,"VALUE")
            if r["source_shape"]=="GRADE":
                require(value in "ABCD" and len(value)==1,"GRADE_VALUE")
            else:
                require(value==raw,"TEXT_PRESERVATION")
            safe_counts[key]+=1
            safe.append({
                "legacy_id":k, "case_id":r["case_id"],
                "outcome_id":r["outcome_id"],
                "outcome_version":r["outcome_version"],
                "old_value":r["current_outcome"],
                "source_literal":raw, "new_value":value,
                "source_category":r["source_shape"],
                "source_value_sha256":sha256(json.dumps(raw,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
            })
        elif key in HOLD_COUNTS:
            hold_counts[key]+=1
            hold.append({"legacy_id":k,"category":category,
                         "shape":r["source_shape"],
                         "reason":"EXISTING_CONFLICT" if category=="OUTCOME_CONFLICT_REVIEW"
                         else "CONDITIONAL_OR_REMEDIATION"})
        else:
            raise RuntimeError("BLOCKED=V188_UNKNOWN_SOURCE_SHAPE")
    require(dict(safe_counts)==CANDIDATE_COUNTS,"CANDIDATE_COUNTS")
    require(dict(hold_counts)==HOLD_COUNTS,"HOLD_COUNTS")
    require(len(safe)==EXPECTED_ROWS and len(hold)==561,"ROW_COUNTS")
    require(len({x["outcome_id"] for x in safe})==EXPECTED_ROWS,"DUPLICATE_OWNER")
    return {
        "schema":SCHEMA,"v186_request_id":REQUEST,
        "source_sha256":SOURCE_SHA,"v185_manifest_sha256":MANIFEST_SHA,
        "v187_verified_assessment":764,"v187_verified_audit":764,
        "eligible_by_evidence":len(safe),
        "held_for_review":len(hold),
        "candidate_distribution":[{"old":c,"shape":s,"count":n}
             for (c,s),n in sorted(safe_counts.items())],
        "hold_distribution":[{"category":c,"shape":s,"count":n}
             for (c,s),n in sorted(hold_counts.items())],
        "source_provenance_at_original_import_confirmed":False,
        "candidate_rows":sorted(safe,key=lambda x:x["legacy_id"]),
        "hold_rows":sorted(hold,key=lambda x:x["legacy_id"]),
        "database_writes":0,
        "write_authorized":False,
        "restore_drill_qualified":False
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",required=True,type=Path)
    p.add_argument("--v185-manifest",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    source=pinned(args.snapshot,SOURCE_SHA)
    manifest=pinned(args.v185_manifest,MANIFEST_SHA)
    engine=create_engine(db_url(Path("/etc/gxp/runtime.env")),
                         poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                v187_gate(conn.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READONLY")
                v187_gate(conn.exec_driver_sql("SELECT current_database()").scalar_one()=="gxp_legacy_rehearsal","DB")
                v187_gate(conn.exec_driver_sql("SELECT current_user").scalar_one()=="gxp_app","ROLE")
                v187_gate(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()=="20261125_0034","REVISION")
                conn.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                live=[dict(x) for x in conn.execute(text(SQL)).mappings()]
                events=[dict(x) for x in conn.execute(text(AUDIT),{"req":REQUEST}).mappings()]
                proof=audit(source,manifest,live,events)
                report=classify(proof,source)
            finally: conn.rollback()
    finally: engine.dispose()
    parent=args.output.parent
    require(parent.is_dir() and not parent.is_symlink()
            and stat.S_IMODE(parent.stat().st_mode)&0o077==0,"OUTPUT_DIR")
    require(not args.output.exists() and not args.output.is_symlink(),"OUTPUT_EXISTS")
    fd=os.open(args.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V188_EVIDENCE_PREFLIGHT=PASS")
    print("ASSESSMENT_AND_AUDIT_VERIFIED=764")
    print("OUTCOME_CANDIDATES=633 OUTCOME_HELD=561")
    print("SAFE_DISTRIBUTION="+json.dumps(report["candidate_distribution"],ensure_ascii=False))
    print("HOLD_DISTRIBUTION="+json.dumps(report["hold_distribution"],ensure_ascii=False))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_AUTHORIZED=FALSE")
if __name__=="__main__": main()
