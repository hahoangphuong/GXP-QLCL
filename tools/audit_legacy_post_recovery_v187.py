"""V187: post-V186 audit and remaining Outcome triage. Read-only; private output."""
from __future__ import annotations
import argparse, json, os, stat
from pathlib import Path
from collections import Counter
from hashlib import sha256
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from tools.qualify_db_ktra_live_v175 import db_url
from tools.qualify_db_ktra_grade_owner_v173 import norm

SOURCE_SHA="b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"
MANIFEST_SHA="b448ca0097e2a1dd7ce2017f614769836a3a2a4978140d1f10baf6e45e0f9114"
REQUEST="v186-0ecc526d2e86429690882009d085c086"
COUNTS={"ASSESSMENT_CONTROL":732,"ASSESSMENT_RECOVERED":764,"OUTCOME_CONFLICT_REVIEW":555,"OUTCOME_DASH_REVIEW":403,"OUTCOME_NULL_REVIEW":236,"OUTCOME_PRESERVE":302}
SQL="""SELECT c.legacy_inspection_id, c.id::text case_id,s.legacy_site_id,
 a.id::text assessment_id,a.row_version assessment_version,a.assessment_result,
 o.id::text outcome_id,o.row_version outcome_version,o.outcome_result,o.final_evaluation
 FROM "case" c JOIN site s ON s.id=c.site_id
 JOIN case_assessment a ON a.case_id=c.id
 JOIN inspection_outcome o ON o.case_id=c.id
 WHERE c.legacy_inspection_id IS NOT NULL
 ORDER BY c.legacy_inspection_id LIMIT 20001"""
AUDIT="""SELECT entity_id,entity_type,action,request_id,changed_fields_json,
 old_values_json,new_values_json FROM audit_event WHERE request_id=:req"""

def gate(ok, code):
    if not ok: raise RuntimeError("BLOCKED=V187_"+code)

def pinned(path, digest):
    gate(path.is_file() and not path.is_symlink(),"FILE")
    raw=path.read_bytes()
    gate(sha256(raw).hexdigest()==digest,"SHA")
    return json.loads(raw)

def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def shape(v):
    s=str(v).strip()
    if s.upper() in ("A","B","C","D") or s in ("1","2","3","4"): return "GRADE"
    if s=="Đạt": return "DAT"
    if s in ("Kh. Đạt","Kh. đạt"): return "KH_DAT"
    if s=="Kh. Đạt (Chờ báo cáo khắc phục)": return "CONDITIONAL"
    if "khắc phục" in s.lower(): return "REMEDIATION"
    return "OTHER"

def audit(snapshot, manifest, live, events):
    source={}
    for r in snapshot["db.ktra"]:
        k=str(r.get("ID") or "").strip()
        if k.isdecimal():
            key=int(k)
            gate(key not in source,"SOURCE_DUPLICATE")
            source[key]=r
    gate(len(source)==1533,"SOURCE_COUNT")
    gate(manifest.get("schema")=="v185-assessment-recovery-preflight-v1"
        and manifest.get("source_sha256")==SOURCE_SHA
        and manifest.get("source_commit")=="d20b3b3754e5566e3cacfa55824a8d21454fb50a"
        and manifest.get("database")=="gxp_legacy_rehearsal"
        and manifest.get("revision")=="20261125_0034"
        and manifest.get("database_writes")==0
        and manifest.get("apply_qualified") is False, "MANIFEST")
    m=manifest["candidates"]
    gate(len(m)==764 and manifest["counts"]=={
        "ASSESSMENT_CONTROL":732,"ASSESSMENT_NULL":764,
        "OUTCOME_CONFLICT_REVIEW":555,"OUTCOME_DASH_REVIEW":403,
        "OUTCOME_NULL_REVIEW":236,"OUTCOME_PRESERVE":302}, "MANIFEST_COUNTS")
    by_id={x["legacy_id"]:x for x in m}
    by_assessment={x["assessment_id"]:x for x in m}
    gate(len(by_id)==764 and len(by_assessment)==764,"MANIFEST_DUPLICATE")
    gate(len(live)==1496,"LIVE_COUNT")
    seen=set(); c=Counter(); detail=[]
    for r in live:
        key=r["legacy_inspection_id"]
        gate(key in source and key not in seen,"CASE_ID")
        seen.add(key); src=source[key]
        gate(str(r["legacy_site_id"])==str(src["ID CƠ SỞ"]),"SITE")
        a=norm(src["Kết quả"]); g=norm(src["Đ. giá"]); f=norm(src["ĐÁNH GIÁ CUỐI"])
        cur=norm(r["outcome_result"])
        gate(norm(r["final_evaluation"])==f,"FINAL_SOURCE")
        if a is not None:
            gate(key in by_id,"ASSESSMENT_MISSING_MANIFEST")
            z=by_id[key]
            gate(r["case_id"]==z["case_id"]
                and r["assessment_id"]==z["assessment_id"]
                and r["outcome_id"]==z["outcome_id"],"OWNERS")
            gate(r["assessment_result"]==z["source_value"]==a
                and r["assessment_version"]==z["assessment_version"]+1,"RECOVERED")
            gate(r["outcome_version"]==z["outcome_version"]
                and digest(r["outcome_result"])==z["outcome_sha256"]
                and digest(r["final_evaluation"])==z["final_sha256"],"PROTECTED")
            gate(cur==a,"HISTORICAL_OWNER")
            c["ASSESSMENT_RECOVERED"]+=1
        else:
            gate(key not in by_id and r["assessment_result"] in (None,"-"),"ASSESSMENT_CONTROL")
            c["ASSESSMENT_CONTROL"]+=1
        if g is None or cur==g:
            c["OUTCOME_PRESERVE"]+=1
            continue
        if r["outcome_result"] is None and a is None: kind="OUTCOME_NULL_REVIEW"
        elif r["outcome_result"]=="-" and a is None: kind="OUTCOME_DASH_REVIEW"
        elif a is not None and cur==a: kind="OUTCOME_CONFLICT_REVIEW"
        else: raise RuntimeError("BLOCKED=V187_OUTCOME_UNCLASSIFIED")
        c[kind]+=1
        detail.append({"legacy_id":key,"case_id":r["case_id"],
            "outcome_id":r["outcome_id"],"outcome_version":r["outcome_version"],
            "source_grade":src["Đ. giá"],"current_outcome":r["outcome_result"],
            "category":kind,"source_shape":shape(src["Đ. giá"])})
    gate(dict(c)==COUNTS and len(seen)==1496 and len(detail)==1194,"COHORT")
    gate(len(events)==764,"AUDIT_COUNT")
    audited=set()
    for e in events:
        k=e["entity_id"]
        gate(k in by_assessment and k not in audited,"AUDIT_OWNER")
        audited.add(k); z=by_assessment[k]
        gate(e["request_id"]==REQUEST and e["action"]=="legacy.assessment_restore"
            and e["entity_type"]=="CaseAssessment","AUDIT_META")
        gate(json.loads(e["changed_fields_json"])==["assessment_result"]
            and json.loads(e["old_values_json"])=={"assessment_result":None}
            and json.loads(e["new_values_json"])=={"assessment_result":z["source_value"]},"AUDIT_VALUES")
    gate(audited==set(by_assessment),"AUDIT_COVERAGE")
    breakdown=Counter((r["category"],r["source_shape"]) for r in detail)
    return {"schema":"gxp-v187-post-v186/read-only/v1","database":"gxp_legacy_rehearsal",
      "v186_request_id":REQUEST,"counts":dict(sorted(c.items())),
      "outcome_shapes":[{"cohort":k[0],"shape":k[1],"count":v} for k,v in sorted(breakdown.items())],
      "private_outcome_rows":detail,"assessment_verified":764,"audit_verified":764,
      "database_writes":0,"outcome_apply_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    source=pinned(args.snapshot,SOURCE_SHA);manifest=pinned(args.manifest,MANIFEST_SHA)
    eng=create_engine(db_url(Path("/etc/gxp/runtime.env")),poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with eng.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READONLY")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()=="gxp_legacy_rehearsal","DB")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()=="gxp_app","ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()=="20261125_0034","REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                live=[dict(x) for x in con.execute(text(SQL)).mappings()]
                events=[dict(x) for x in con.execute(text(AUDIT),{"req":REQUEST}).mappings()]
                report=audit(source,manifest,live,events)
            finally: con.rollback()
    finally: eng.dispose()
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
        and stat.S_IMODE(folder.stat().st_mode)&0o077==0,"PRIVATE_DIR")
    gate(not args.output.exists() and not args.output.is_symlink(),"OUTPUT")
    fd=os.open(args.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V187_POST_RECOVERY=PASS")
    print("ASSESSMENT_VERIFIED=764 AUDIT_VERIFIED=764")
    print("COUNTS="+json.dumps(report["counts"],sort_keys=True))
    print("OUTCOME_SHAPES="+json.dumps(report["outcome_shapes"],ensure_ascii=False,sort_keys=True))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 OUTCOME_APPLY_AUTHORIZED=FALSE")
if __name__=="__main__": main()
