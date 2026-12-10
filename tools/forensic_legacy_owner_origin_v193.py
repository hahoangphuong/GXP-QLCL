"""V193: forensic origin review for protected legacy Outcome copy signatures.

Read-only PostgreSQL timestamp/version cohort + repository historical import
mapping chronology; nothing here proves that a Git commit actually imported
specific database rows. All case-level detail remains private (0600).
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from tools.audit_legacy_post_recovery_v187 import SOURCE_SHA, MANIFEST_SHA, SQL, AUDIT, pinned
from tools.audit_legacy_post_outcome_v190 import V187_SHA,V188_SHA,V189_REQUEST,inspect as post_audit
from tools.qualify_db_ktra_live_v175 import db_url
from tools.audit_legacy_post_recovery_v187 import REQUEST as V186_REQUEST

V190_SHA="e557f05ffeb776e2fbe253d1ee5b9fb9894d4677243d916117c9af1504a5e6c5"
V192_SHA="215ae5f9ed3c5d6f6b302235d0bc6e81b8fb1287373612667be53677e56922b9"
SCHEMA="gxp-v193-owner-origin-forensics/read-only/v1"

STAMP_SQL="""
SELECT c.legacy_inspection_id, c.id::text case_id,
       a.id::text assessment_id, a.row_version assessment_version,
       a.created_at assessment_created_at, a.updated_at assessment_updated_at,
       o.id::text outcome_id, o.row_version outcome_version,
       o.created_at outcome_created_at, o.updated_at outcome_updated_at
FROM "case" c
JOIN case_assessment a ON a.case_id=c.id
JOIN inspection_outcome o ON o.case_id=c.id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id LIMIT 20001
"""

def gate(value,code):
    if not value: raise RuntimeError("BLOCKED=V193_"+code)

def day(v):
    return v.date().isoformat() if v is not None else "NULL"

def timeline(rows, protected):
    gate(isinstance(rows,list) and len(rows)==1496,"TIMESTAMP_POPULATION")
    by={}
    for x in rows:
        key=x["legacy_inspection_id"]
        gate(key not in by,"TIMESTAMP_DUPLICATE")
        by[key]=x
    gate(len(by)==1496,"TIMESTAMP_KEYS")
    gate(isinstance(protected,list) and len(protected)==555,"PROTECTED_POPULATION")
    metrics=Counter(); report=[]
    for p in protected:
        key=p["legacy_id"]; x=by.get(key)
        gate(x is not None,"MISSING_TIMESTAMP_OWNER")
        gate(x["case_id"]==p["case_id"]
             and x["outcome_id"]==p["outcome_id"]
             and x["outcome_version"]==p["outcome_version"],
             "TIMESTAMP_OWNER_DRIFT")
        ac=x["assessment_created_at"]; au=x["assessment_updated_at"]
        oc=x["outcome_created_at"]; ou=x["outcome_updated_at"]
        gate(all(v is not None for v in (ac,au,oc,ou)),"TIMESTAMPS_MISSING")
        metrics[("OUTCOME_CREATED_DAY",day(oc))]+=1
        metrics[("OUTCOME_UPDATED_DAY",day(ou))]+=1
        metrics[("ASSESSMENT_UPDATED_DAY",day(au))]+=1
        metrics[("OUTCOME_VERSION",str(x["outcome_version"]))]+=1
        metrics[("ASSESSMENT_VERSION",str(x["assessment_version"]))]+=1
        metrics[("OUTCOME_UPDATED_SAME_DAY_AS_ASSESSMENT",
                 str(day(ou)==day(au)).lower())]+=1
        report.append({"legacy_id":key,"case_id":x["case_id"],
          "assessment_id":x["assessment_id"],"outcome_id":x["outcome_id"],
          "assessment_version":x["assessment_version"],
          "outcome_version":x["outcome_version"],
          "assessment_created_at":ac.isoformat(),
          "assessment_updated_at":au.isoformat(),
          "outcome_created_at":oc.isoformat(),
          "outcome_updated_at":ou.isoformat(),
          "source_grade":p["legacy_grade"],
          "current_outcome":p["current_outcome"],
          "write_authorized":False})
    gate(len(report)==555,"COVERAGE")
    summary=[{"dimension":k[0],"value":k[1],"count":n}
             for k,n in sorted(metrics.items())]
    return summary,sorted(report,key=lambda r:r["legacy_id"])

def git_history(repo):
    # These are source-code commits, NOT attested database import executions.
    path="backend/app/domain/phase2_import.py"
    args=["git","-c","safe.directory="+str(repo),"-C",str(repo),"log","--all",
          "--since=2026-08-01","--until=2026-11-01",
          "--format=%H%x09%aI%x09%s","--",path]
    p=subprocess.run(args,capture_output=True,text=True,timeout=90,check=False)
    gate(p.returncode==0,"GIT_HISTORY")
    commits=[]
    for line in p.stdout.splitlines()[:250]:
        parts=line.split("\t",2)
        gate(len(parts)==3,"GIT_ROW")
        hash_,when,title=parts
        gate(len(hash_)==40 and all(c in "0123456789abcdef" for c in hash_),
             "GIT_HASH")
        commits.append({"commit":hash_,"author_date":when,"subject":title})
    shallow=subprocess.run(
        ["git","-c","safe.directory="+str(repo),"-C",str(repo),
         "rev-parse","--is-shallow-repository"],
        capture_output=True,text=True,timeout=30,check=False)
    gate(shallow.returncode==0 and shallow.stdout.strip() in ("true","false"),
         "GIT_REPOSITORY_STATE")
    # Source-code commit history cannot attest database migration execution.
    return {"is_shallow_repository":shallow.stdout.strip()=="true",
            "path":path,"window":"2026-08-01..2026-10-31",
            "commits":commits,"historical_import_execution_attested":False,
            "source_code_sha_pins_not_database_write_receipts":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot","v185","v187","v188","v190","v192","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--repo",required=True,type=Path)
    args=p.parse_args()
    gate(args.repo.is_dir() and (args.repo/".git").exists(),"REPO")
    source=pinned(args.snapshot,SOURCE_SHA)
    v185=pinned(args.v185,MANIFEST_SHA)
    v187=pinned(args.v187,V187_SHA)
    v188=pinned(args.v188,V188_SHA)
    v190=pinned(args.v190,V190_SHA)
    v192=pinned(args.v192,V192_SHA)
    gate(v192.get("schema")=="gxp-v192-owner-copy-evidence/read-only/v1"
         and v192.get("database_writes")==0
         and v192.get("fields_approved_for_write")==0
         and v192.get("conflicts_with_copy_signature")==555
         and v192.get("complex_text_held")==6,"V192_CONTRACT")
    engine=create_engine(db_url(Path("/etc/gxp/runtime.env")),
         poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READONLY")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()=="gxp_legacy_rehearsal","DB")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()=="gxp_app","ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()=="20261125_0034","REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                live=[dict(r) for r in con.execute(text(SQL)).mappings()]
                a186=[dict(r) for r in con.execute(text(AUDIT),{"req":V186_REQUEST}).mappings()]
                a189=[dict(r) for r in con.execute(text(AUDIT),{"req":V189_REQUEST}).mappings()]
                gate(post_audit(source,v185,v187,v188,live,a186,a189)==v190,
                     "POST_V189_INTEGRITY")
                stamp=[dict(r) for r in con.execute(text(STAMP_SQL)).mappings()]
                summary,records=timeline(stamp,v192["conflict_rows"])
            finally: con.rollback()
    finally: engine.dispose()
    history=git_history(args.repo)
    report={"schema":SCHEMA,"source_sha256":SOURCE_SHA,
      "v192_sha256":V192_SHA,
      "database":"gxp_legacy_rehearsal","revision":"20261125_0034",
      "validated_conflict_records":555,
      "copy_signature_not_import_proof":True,
      "original_source_at_import_attested":False,
      "historical_write_execution_attested":False,
      "fields_authorized_for_replacement":0,
      "temporal_cohorts":summary,"private_records":records,
      "repository_code_history":history,"database_writes":0}
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0,"OUTPUT_DIR")
    gate(not args.output.exists() and not args.output.is_symlink(),"OUTPUT_EXISTS")
    fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V193_OWNER_ORIGIN_FORENSICS=PASS")
    print("CONFLICTS=555 CODE_HISTORY_COMMITS="+str(len(history["commits"])))
    print("TEMPORAL_COHORTS="+json.dumps(summary,ensure_ascii=False))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("ORIGINAL_IMPORT_PROVEN=FALSE DATABASE_WRITES=0 WRITE_APPROVALS=0")
if __name__=="__main__":
    main()
