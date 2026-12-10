"""V190: immutable evidence-based post-V189 audit and 561 protected row triage.

Never writes to a database. Records all sensitive per-row detail only in a private
mode-0600 file, not in GitHub/terminal. Do not replay pre-V189 qualification.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.audit_legacy_post_recovery_v187 import (
    SOURCE_SHA, MANIFEST_SHA, REQUEST as V186_REQUEST, SQL,
    AUDIT as V186_AUDIT, pinned, digest, gate as v187_gate
)
from tools.qualify_db_ktra_live_v175 import db_url
from tools.qualify_db_ktra_grade_owner_v173 import norm
from tools.qualify_legacy_outcome_recovery_v188 import classify, SCHEMA

V187_SHA = "4be901b2107af12353f39b27affb5c456f52dbf9e578acd428131d1526dd89ec"
V188_SHA = "4b5cd92a9dbad2757ac7f4192c9d994328cc0d71b9d7e31917532e850a7729b9"
V189_REQUEST = "v189-0f6c8318f7e8404fb1585abdea74c5ee"

def gate(ok, code):
    if not ok:
        raise RuntimeError("BLOCKED=V190_"+code)

def inspect(source, v185, v187, v188, live, a186, a189):
    gate(isinstance(v185,dict) and len(v185.get("candidates",[]))==764,"V185")
    gate(isinstance(v187,dict) and v187.get("schema")=="gxp-v187-post-v186/read-only/v1"
         and v187.get("assessment_verified")==764
         and v187.get("audit_verified")==764
         and v187.get("database_writes")==0,"V187")
    gate(isinstance(v188,dict) and v188.get("schema")==SCHEMA
         and v188.get("eligible_by_evidence")==633
         and v188.get("held_for_review")==561
         and v188.get("database_writes")==0
         and v188.get("write_authorized") is False,"V188")
    gate(v188.get("v186_request_id")==V186_REQUEST
         and v188.get("source_sha256")==SOURCE_SHA
         and v188.get("v185_manifest_sha256")==MANIFEST_SHA,"CHAIN")
    gate(v187.get("v186_request_id")==V186_REQUEST,"V187_CHAIN")
    source_by_id={}
    for r in source["db.ktra"]:
        value=str(r.get("ID") or "").strip()
        if value.isdecimal():
            k=int(value)
            gate(k not in source_by_id,"SOURCE_DUP")
            source_by_id[k]=r
    gate(len(source_by_id)==1533,"SOURCE_COUNT")
    baseline=v187.get("private_outcome_rows")
    gate(isinstance(baseline,list) and len(baseline)==1194,"BASELINE")
    previous={r["legacy_id"]:r for r in baseline}
    gate(len(previous)==1194,"BASELINE_DUP")
    candidates=v188.get("candidate_rows")
    holds=v188.get("hold_rows")
    gate(isinstance(candidates,list) and len(candidates)==633
         and isinstance(holds,list) and len(holds)==561,"PACKETS")
    cand={r["legacy_id"]:r for r in candidates}
    protected={r["legacy_id"]:r for r in holds}
    gate(len(cand)==633 and len(protected)==561
         and not (set(cand)&set(protected))
         and set(cand)|set(protected)==set(previous),"PACKET_COVERAGE")
    gate(len(live)==1496,"LIVE_COUNT")
    by_id={}
    for r in live:
        k=r["legacy_inspection_id"]
        gate(k in source_by_id and k not in by_id,"LIVE_ID")
        by_id[k]=r
    gate(len(by_id)==1496 and set(cand)|set(protected)<=set(by_id),"LIVE_COVERAGE")
    old_ass={r["legacy_id"]:r for r in v185["candidates"]}
    gate(len(old_ass)==764,"ASSESSMENT_PACKET")
    preserved=Counter()
    pending=Counter()
    review_rows=[]
    for k,r in by_id.items():
        src=source_by_id[k]
        gate(str(r["legacy_site_id"])==str(src["ID CƠ SỞ"]),"SITE")
        src_a=norm(src["Kết quả"])
        src_g=norm(src["Đ. giá"])
        src_f=norm(src["ĐÁNH GIÁ CUỐI"])
        gate(norm(r["final_evaluation"])==src_f,"FINAL")
        if src_a is not None:
            z=old_ass.get(k)
            gate(z is not None,"ASSESSMENT_SOURCE")
            gate(r["case_id"]==z["case_id"] and r["assessment_id"]==z["assessment_id"]
                 and r["outcome_id"]==z["outcome_id"],"ASSESSMENT_OWNER")
            gate(r["assessment_result"]==z["source_value"]==src_a
                 and r["assessment_version"]==z["assessment_version"]+1,
                 "ASSESSMENT_RESTORED")
            gate(digest(r["final_evaluation"])==z["final_sha256"],
                 "ASSESSMENT_FINAL_HASH")
            preserved["ASSESSMENT_RESTORED"]+=1
        else:
            gate(k not in old_ass and norm(r["assessment_result"]) is None,
                 "ASSESSMENT_CONTROL")
            preserved["ASSESSMENT_CONTROL"]+=1
        if k in cand:
            z=cand[k]; old=previous[k]
            gate(r["case_id"]==z["case_id"] and r["outcome_id"]==z["outcome_id"]
                 and old["case_id"]==z["case_id"]
                 and old["outcome_id"]==z["outcome_id"],"CANDIDATE_OWNER")
            gate(old["outcome_version"]==z["outcome_version"]
                 and old["current_outcome"]==z["old_value"],"OLD_CANDIDATE")
            gate(r["outcome_version"]==z["outcome_version"]+1
                 and r["outcome_result"]==z["new_value"],"RESTORED_OUTCOME")
            gate(z["source_literal"]==src["Đ. giá"],"CANDIDATE_SOURCE")
            preserved["OUTCOME_RESTORED"]+=1
        elif k in protected:
            z=protected[k]; old=previous[k]
            gate(z["category"]==old["category"] and z["shape"]==old["source_shape"],
                 "HOLD_CLASS")
            gate(r["outcome_id"]==old["outcome_id"]
                 and r["case_id"]==old["case_id"]
                 and r["outcome_version"]==old["outcome_version"]
                 and r["outcome_result"]==old["current_outcome"],"HOLD_UNCHANGED")
            preserved["OUTCOME_HELD"]+=1
            pending[(z["category"],z["shape"])]+=1
            review_rows.append({"legacy_id":k,"case_id":r["case_id"],
                "outcome_id":r["outcome_id"],"outcome_version":r["outcome_version"],
                "source_grade":src["Đ. giá"],"source_assessment":src["Kết quả"],
                "current_outcome":r["outcome_result"],"source_final":src["ĐÁNH GIÁ CUỐI"],
                "review_category":z["category"],"review_shape":z["shape"],
                "reason":z["reason"]})
        else:
            gate(src_g is None or norm(r["outcome_result"])==src_g,
                 "SOURCE_ALREADY_MATCH")
            preserved["OUTCOME_ALREADY_MATCH"]+=1
    gate(dict(preserved)=={
        "ASSESSMENT_RESTORED":764,"ASSESSMENT_CONTROL":732,
        "OUTCOME_RESTORED":633,"OUTCOME_HELD":561,
        "OUTCOME_ALREADY_MATCH":302},"TOTAL_COUNTS")
    gate(len(a186)==764 and len(a189)==633,"AUDIT_COUNTS")
    audit_ass={r["entity_id"]:r for r in a186}
    audit_out={r["entity_id"]:r for r in a189}
    gate(len(audit_ass)==764 and len(audit_out)==633,"AUDIT_DUPLICATE")
    for z in old_ass.values():
        r=audit_ass.get(z["assessment_id"])
        gate(r is not None and r["request_id"]==V186_REQUEST
             and r["action"]=="legacy.assessment_restore"
             and r["entity_type"]=="CaseAssessment"
             and json.loads(r["changed_fields_json"])==["assessment_result"]
             and json.loads(r["old_values_json"])=={"assessment_result":None}
             and json.loads(r["new_values_json"])=={"assessment_result":z["source_value"]},
             "V186_AUDIT_EVENT")
    for z in candidates:
        r=audit_out.get(z["outcome_id"])
        gate(r is not None and r["request_id"]==V189_REQUEST
             and r["action"]=="legacy.outcome_restore"
             and r["entity_type"]=="InspectionOutcome"
             and json.loads(r["changed_fields_json"])==["outcome_result"]
             and json.loads(r["old_values_json"])=={"outcome_result":z["old_value"]}
             and json.loads(r["new_values_json"])=={"outcome_result":z["new_value"]},
             "V189_AUDIT_EVENT")
    return {"schema":"gxp-v190-post-v189/read-only/v1",
        "request_v186":V186_REQUEST,"request_v189":V189_REQUEST,
        "source_sha256":SOURCE_SHA,"v187_sha256":V187_SHA,
        "v188_sha256":V188_SHA,
        "counts":dict(sorted(preserved.items())),
        "hold_distribution":[{"category":k[0],"shape":k[1],"count":v}
            for k,v in sorted(pending.items())],
        "held_rows":sorted(review_rows,key=lambda r:r["legacy_id"]),
        "database_writes":0,"manual_review_required":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--v185",type=Path,required=True)
    p.add_argument("--v187",type=Path,required=True)
    p.add_argument("--v188",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    source=pinned(args.snapshot,SOURCE_SHA)
    v185=pinned(args.v185,MANIFEST_SHA)
    v187=pinned(args.v187,V187_SHA)
    v188=pinned(args.v188,V188_SHA)
    eng=create_engine(db_url(Path("/etc/gxp/runtime.env")),
        poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with eng.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READONLY")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()
                     =="gxp_legacy_rehearsal","DATABASE")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()=="gxp_app","ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                     =="20261125_0034","REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                live=[dict(r) for r in con.execute(text(SQL)).mappings()]
                a186=[dict(r) for r in con.execute(text(V186_AUDIT),
                      {"req":V186_REQUEST}).mappings()]
                a189=[dict(r) for r in con.execute(text(V186_AUDIT),
                      {"req":V189_REQUEST}).mappings()]
                result=inspect(source,v185,v187,v188,live,a186,a189)
            finally:
                con.rollback()
    finally:
        eng.dispose()
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0,"OUTPUT_DIR")
    gate(not args.output.exists() and not args.output.is_symlink(),"OUTPUT_EXISTS")
    fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V190_POST_V189_INTEGRITY=PASS")
    print("COUNTS="+json.dumps(result["counts"],ensure_ascii=False,sort_keys=True))
    print("PROTECTED_REVIEW="+json.dumps(result["hold_distribution"],ensure_ascii=False))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 ACTIVE_RELEASE_UNCHANGED=NOT_CHECKED")
if __name__=="__main__":
    main()
