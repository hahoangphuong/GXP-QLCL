"""V192: independent post-V191 copy-signature cohort and source-evidence analysis.

READ ONLY. Source-at-import and Batch4 provenance remain unproven.
Creates a private 0600 packet; never authorizes a historic overwrite.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.audit_legacy_post_recovery_v187 import (
    SOURCE_SHA, MANIFEST_SHA, SQL, AUDIT, pinned,
    REQUEST as V186_REQUEST
)
from tools.audit_legacy_post_outcome_v190 import (
    V187_SHA, V188_SHA, V189_REQUEST, inspect as inspect_v190
)
from tools.triage_legacy_outcome_evidence_v191 import evidence as recheck_v191
from tools.qualify_db_ktra_live_v175 import db_url
from tools.qualify_db_ktra_grade_owner_v173 import norm
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

V190_SHA="e557f05ffeb776e2fbe253d1ee5b9fb9894d4677243d916117c9af1504a5e6c5"
V191_SHA="e6f2e0627c143efa1c9e761fd9205e2084c6d051fb1bb9d2ba836821596dcc26"
SCHEMA="gxp-v192-owner-copy-evidence/read-only/v1"

def gate(ok,code):
    if not ok: raise RuntimeError("BLOCKED=V192_"+code)

def classify(source, report):
    gate(isinstance(report,dict) and report.get("schema")
         =="gxp-v191-protected-outcome-evidence/read-only/v1"
         and report.get("database_writes")==0
         and report.get("records_reviewed")==561
         and report.get("outcome_recovery_authorized")==0,"V191_CONTRACT")
    rows=report.get("rows")
    gate(isinstance(rows,list) and len(rows)==561,"ROWS")
    src_index={}
    for s in source["db.ktra"]:
        if not isinstance(s,dict): continue
        k=str(s.get("ID") or "").strip()
        if k.isdecimal():
            n=int(k)
            gate(n not in src_index,"SOURCE_DUP")
            src_index[n]=s
    gate(len(src_index)==1533,"SOURCE_COUNT")
    signature=Counter(); groups=Counter(); decisions=Counter()
    conflicts=[]; protected=[]; seen=set()
    for r in rows:
        gate(isinstance(r,dict) and type(r.get("legacy_id")) is int
             and r["legacy_id"] in src_index
             and r["legacy_id"] not in seen,"ROW_ID")
        k=r["legacy_id"]; seen.add(k)
        src=src_index[k]
        gate(r.get("source_grade")==src["Đ. giá"]
             and r.get("source_assessment")==src["Kết quả"]
             and r.get("source_final")==src["ĐÁNH GIÁ CUỐI"],"SOURCE_FIELDS")
        gate(r.get("source_grade")==src["Đ. giá"],"GRADE_SOURCE")
        gate(r.get("field_event_count")==0
             and r.get("audit_attests_current") is False
             and r.get("source_value_seen_in_audit") is False
             and r.get("recovery_authorized") is False,"AUDIT_BOUNDARY")
        gate(isinstance(r.get("case_id"),str)
             and isinstance(r.get("outcome_id"),str)
             and type(r.get("outcome_version")) is int
             and r["outcome_version"]>=1,"OWNER_SHAPE")
        cat=r.get("category"); shape=r.get("shape")
        if cat=="OUTCOME_CONFLICT_REVIEW":
            gate(r.get("matches_assessment_copy_signature") is True,
                 "COPY_SIGNATURE")
            gate(r.get("current_outcome")==r.get("current_assessment")
                 and norm(r.get("current_outcome")) is not None,
                 "CURRENT_ASSESSMENT")
            gate(norm(r["source_grade"])!=norm(r["current_outcome"]),
                 "SOURCE_DIFFERENCE")
            gate(shape in ("GRADE","KH_DAT","REMEDIATION","OTHER"),"CONFLICT_SHAPE")
            normalized=normalize_legacy_inspection_grade(src["Đ. giá"])
            gate(normalized is not None,"GRADE_NOT_EMPTY")
            signature[shape]+=1
            groups[(shape,"CURRENT_EQUALS_ASSESSMENT_NO_FIELD_AUDIT")]+=1
            conflicts.append({
                "legacy_id":k,"case_id":r["case_id"],
                "outcome_id":r["outcome_id"],
                "outcome_version":r["outcome_version"],
                "legacy_grade":src["Đ. giá"],
                "legacy_grade_normalized":normalized,
                "legacy_assessment":src["Kết quả"],
                "current_assessment":r["current_assessment"],
                "current_outcome":r["current_outcome"],
                "source_final":src["ĐÁNH GIÁ CUỐI"],
                "source_category":shape,
                "source_at_original_import_proven":False,
                "field_history_proves_conflict":False,
                "overwrite_authorized":False
            })
            decisions["CONFLICT_NO_APPLY"]+=1
        else:
            gate(cat in ("OUTCOME_NULL_REVIEW","OUTCOME_DASH_REVIEW"),
                 "PROTECTED_CLASS")
            gate(r.get("matches_assessment_copy_signature") is False,
                 "PROTECTED_NOT_COPY")
            gate(shape in ("REMEDIATION","CONDITIONAL"),"COMPLEX_CLASS")
            protected.append({
                "legacy_id":k,"case_id":r["case_id"],
                "outcome_id":r["outcome_id"],"outcome_version":r["outcome_version"],
                "current_outcome":r["current_outcome"],
                "legacy_grade":src["Đ. giá"],"category":cat,"shape":shape,
                "overwrite_authorized":False
            })
            decisions["COMPLEX_TEXT_NO_APPLY"]+=1
    gate(len(conflicts)==555 and len(protected)==6,"COHORT_SIZES")
    gate(dict(signature)=={"GRADE":528,"KH_DAT":19,
                           "REMEDIATION":7,"OTHER":1},"SOURCE_SHAPES")
    gate(len(seen)==561,"FULL_COVERAGE")
    return {
        "schema":SCHEMA,
        "source_sha256":SOURCE_SHA,"v191_sha256":V191_SHA,
        "v186_request_id":V186_REQUEST,"v189_request_id":V189_REQUEST,
        "source_at_original_import_proven":False,
        "current_equals_assessment_is_proof_of_copy":False,
        "fields_approved_for_write":0,
        "records_reviewed":561,"conflicts_with_copy_signature":555,
        "complex_text_held":6,
        "copy_signature_counts":dict(sorted(signature.items())),
        "decisions":dict(sorted(decisions.items())),
        "conflict_rows":sorted(conflicts,key=lambda x:x["legacy_id"]),
        "complex_held_rows":sorted(protected,key=lambda x:x["legacy_id"]),
        "database_writes":0
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("snapshot","v185","v187","v188","v190","v191","output"):
        p.add_argument("--"+n,required=True,type=Path)
    args=p.parse_args()
    source=pinned(args.snapshot,SOURCE_SHA)
    v185=pinned(args.v185,MANIFEST_SHA)
    v187=pinned(args.v187,V187_SHA)
    v188=pinned(args.v188,V188_SHA)
    v190=pinned(args.v190,V190_SHA)
    v191=pinned(args.v191,V191_SHA)

    # No fresh historical audit field evidence was discovered in V191.
    # Still require live post-V189 ownership/recovery stability before output.
    eng=create_engine(db_url(Path("/etc/gxp/runtime.env")),
         poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with eng.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on",
                     "READ_ONLY")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()
                     =="gxp_legacy_rehearsal","DB")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()
                     =="gxp_app","ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                     =="20261125_0034","REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                live=[dict(x) for x in con.execute(text(SQL)).mappings()]
                a186=[dict(x) for x in con.execute(text(AUDIT),
                      {"req":V186_REQUEST}).mappings()]
                a189=[dict(x) for x in con.execute(text(AUDIT),
                      {"req":V189_REQUEST}).mappings()]
                # Re-run the complete post-V189 1,397-field integrity proof.
                fresh_v190=inspect_v190(
                    source,v185,v187,v188,live,a186,a189)
                gate(fresh_v190==v190,"V190_LIVE_DRIFT")
                # Cross-verify the frozen protected cohort independently.
                by_id={r["legacy_inspection_id"]:r for r in live}
                gate(len(live)==1496 and len(by_id)==1496,"LIVE_COUNT")
                for r in v191["rows"]:
                    current=by_id.get(r["legacy_id"])
                    gate(current is not None
                         and current["case_id"]==r["case_id"]
                         and current["outcome_id"]==r["outcome_id"]
                         and current["outcome_version"]==r["outcome_version"]
                         and current["outcome_result"]==r["current_outcome"]
                         and current["assessment_result"]==r["current_assessment"],
                         "LIVE_HOLD_DRIFT")
                gate(len(a186)==764 and len(a189)==633,"HISTORICAL_AUDIT_DRIFT")
            finally:
                con.rollback()
    finally:
        eng.dispose()

    result=classify(source,v191)
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0,"OUTPUT_DIR")
    gate(not args.output.exists() and not args.output.is_symlink(),"OUTPUT_EXISTS")
    fd=os.open(args.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V192_COPY_SIGNATURE_TRIAGE=PASS")
    print("CONFLICTS_COPY_SIGNATURE=555 COMPLEX_TEXT_HELD=6")
    print("COPY_SIGNATURE_SHAPES="+json.dumps(result["copy_signature_counts"],sort_keys=True))
    print("DECISIONS="+json.dumps(result["decisions"],sort_keys=True))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":
    main()
