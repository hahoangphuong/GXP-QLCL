"""V195: verify historical importer code evolution and inspect audit-event activity.

Historical Git artifacts and coarse AuditEvent activity are evidence for
investigation, not proof of what importer command updated any specific row.
Source and private reports are SHA pinned; transaction is READ ONLY.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.qualify_db_ktra_live_v175 import db_url

SCHEMA="gxp-v195-importer-chronology/no-write/v1"
V194_SHA="c8d4dc8bf1f7a87f82fb240d6d7029bc0592c9a9ba76d7e35779c37857bccd95"
HISTORIC_DESIGN="98365f356117f14f18b3746160fc1d13ecce16fd"
IMPORTER="backend/app/domain/phase2_import.py"
PERIOD_START="2026-09-08T00:00:00+00:00"
PERIOD_END="2026-09-17T00:00:00+00:00"

ACTIVITY_SQL="""
SELECT date(created_at AT TIME ZONE 'UTC')::text AS day,
       actor_type::text AS actor_type, action, entity_type,
       count(*)::bigint AS count
FROM audit_event
WHERE created_at >= CAST(:start AS timestamptz)
  AND created_at < CAST(:end AS timestamptz)
GROUP BY 1,2,3,4
ORDER BY 1,2,3,4
LIMIT 1001
"""

def gate(yes,code):
    if not yes:
        raise RuntimeError("BLOCKED=V195_"+code)

def git(repo,*args,allow_missing=False):
    p=subprocess.run(
        ["git","-c","safe.directory="+str(repo),"-C",str(repo),*args],
        capture_output=True,text=True,timeout=100,check=False)
    if p.returncode and allow_missing:
        return None
    gate(p.returncode==0,"GIT_"+args[0].replace("-","_").upper())
    return p.stdout

def importer_observation(code):
    if code is None:
        return {"present":False,"alias_state":"UNAVAILABLE",
                "writer_state":"UNAVAILABLE"}
    gate(isinstance(code,str),"SOURCE_TYPE")
    root=ast.parse(code)
    aliases=None
    for node in ast.walk(root):
        if isinstance(node,(ast.Assign,ast.AnnAssign)):
            names=[t.id for t in node.targets if isinstance(t,ast.Name)] if isinstance(node,ast.Assign) else ([node.target.id] if isinstance(node.target,ast.Name) else [])
            if "FIELD_ALIASES" in names:
                aliases=ast.literal_eval(node.value)
                break
    gate(aliases is None or isinstance(aliases,dict),"ALIAS_SHAPE")
    a=aliases.get("assessment_result") if aliases is not None else None
    o=aliases.get("outcome_result") if aliases is not None else None
    if a is not None:
        gate(isinstance(a,(set,list,tuple)),"ASSESSMENT_ALIASES")
    if o is not None:
        gate(isinstance(o,(set,list,tuple)),"OUTCOME_ALIASES")
    a=set(a or ());o=set(o or ())
    if "Kết quả" in a and "Đ. giá" in o and "Đ. giá" not in a and "Kết quả" not in o:
        state="ASSESSMENT_KET_QUA_OUTCOME_D_GIA"
    elif "Kết quả" in o and "Đ. giá" in a and "Kết quả" not in a and "Đ. giá" not in o:
        state="REVERSED"
    elif a or o:
        state="UNRESOLVED_OR_PARTIAL"
    else:
        state="NO_ALIAS_EVIDENCE"

    # Explicit importer writers, NOT field ownership merely from comments.
    assess='assessment_result=row.get("assessment_result") or None' in code or (
           '"assessment_result": row.get("assessment_result") or None' in code)
    outcome='outcome_result=normalize_legacy_inspection_grade(row.get("outcome_result")) or None' in code or (
            '"outcome_result": normalize_legacy_inspection_grade(row.get("outcome_result")) or None' in code)
    if assess and outcome:
        writer="SEPARATE_ASSESSMENT_AND_OUTCOME_WRITERS"
    elif assess or outcome:
        writer="ONLY_PARTIAL_WRITER_EVIDENCE"
    else:
        writer="NO_WRITER_EVIDENCE"
    return {"present":True,"alias_state":state,"writer_state":writer,
            "assessment_alias_contains_ket_qua":"Kết quả" in a,
            "outcome_alias_contains_d_gia":"Đ. giá" in o,
            "outcome_alias_contains_ket_qua":"Kết quả" in o,
            "assessment_alias_contains_d_gia":"Đ. giá" in a,
            "assessment_writer_present":assess,"outcome_writer_present":outcome,
            "source_sha256":sha256(code.encode("utf-8")).hexdigest()}

def check_v194(record):
    gate(isinstance(record,dict)
         and record.get("schema")=="gxp-v194-semantic-provenance/read-only/v1"
         and record.get("database_writes")==0
         and record.get("owner_write_approvals")==0
         and record.get("historical_database_write_provenance_verified") is False,
         "V194")
    handoff=record.get("semantic_handoff")
    gate(isinstance(handoff,dict)
         and handoff.get("semantic_design_conflict") is True
         and handoff.get("historical_design_status")=="DESIGN_ONLY",
         "SEMANTIC_CONFLICT")
    t=record.get("temporal_evidence")
    gate(isinstance(t,dict)
         and t.get("versions")=={"2":553,"3":2}
         and len(t.get("exception_records",[]))==2,"EXCEPTIONS")
    commits=record.get("importer_commits_in_window")
    gate(isinstance(commits,list) and len(commits)==3,"HISTORICAL_COMMITS")
    hashes=[]
    for c in commits:
        gate(isinstance(c,dict),"COMMIT_SHAPE")
        value=c.get("sha")
        gate(isinstance(value,str) and len(value)==40
             and all(ch in "0123456789abcdef" for ch in value),"COMMIT_SHA")
        hashes.append(value)
    gate(len(set(hashes))==3,"COMMIT_DUP")
    return commits

def analyze_timeline(report,repo):
    commits=check_v194(report)
    sha_list={c["sha"] for c in commits}
    git_hist=git(repo,"log","--all","--format=%H%x09%cI%x09%s",
                 "--since=2026-09-08","--until=2026-09-16","--",IMPORTER)
    history={}
    for line in git_hist.splitlines():
        parts=line.split("\t",2)
        gate(len(parts)==3,"GIT_ROW")
        history[parts[0]]={"sha":parts[0],
                           "committer_at":parts[1],"subject":parts[2]}
    gate(set(history)==sha_list,"GIT_TIMELINE_DRIFT")
    assessments=[]
    for commit in sorted(history.values(),key=lambda x:x["committer_at"]):
        sha=commit["sha"]
        code=git(repo,"show",sha+":"+IMPORTER,allow_missing=True)
        gate(code is not None,"COMMIT_SOURCE_MISSING")
        previous=git(repo,"show",sha+"^:"+IMPORTER,allow_missing=True)
        assessments.append({
           **commit,"source_at_commit":importer_observation(code),
           "source_at_first_parent":importer_observation(previous),
           "evidence_of_database_execution":False})
    # These are Git code states, never evidence of the process deployed on VM.
    snapshots=[]
    for label,at in (
      ("OUTCOME_CREATED_2026_09_09","2026-09-09T23:59:59+00:00"),
      ("OUTCOME_UPDATED_2026_09_13","2026-09-13T23:59:59+00:00")):
        commit=git(repo,"log","--all","-1","--format=%H",
                   "--before="+at,"--",IMPORTER).strip()
        gate(len(commit)==40,"TIMELINE_COMMIT")
        code=git(repo,"show",commit+":"+IMPORTER,allow_missing=True)
        snapshots.append({"event":label,"git_history_commit":commit,
          "source":importer_observation(code),
          "not_execution_receipt":True})
    return {"three_importer_commits":assessments,
            "code_snapshots_as_of_dates":snapshots,
            "history_may_contain_parallel_branches":True,
            "source_control_history_is_not_database_execution_proof":True}

def summarize_activity(records):
    gate(isinstance(records,list) and len(records)<1001,"AUDIT_ACTIVITY_LIMIT")
    total=0
    kinds=Counter()
    for r in records:
        gate(isinstance(r,dict) and type(r.get("count")) is int
             and r["count"]>0,"ACTIVITY_COUNT")
        total+=r["count"]
        kinds[r["day"]]+=r["count"]
    return {"event_count":total,"day_totals":dict(sorted(kinds.items())),
            "activity_proves_specific_outcome_update":False,
            "cohort_groups":records}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--v194",type=Path,required=True)
    p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    gate(args.v194.is_file() and not args.v194.is_symlink()
         and sha256(args.v194.read_bytes()).hexdigest()==V194_SHA,"V194_SHA")
    v194=json.loads(args.v194.read_bytes())
    gate(args.repo.is_dir() and (args.repo/".git").exists(),"GIT_REPO")
    chronology=analyze_timeline(v194,args.repo)
    engine=create_engine(db_url(Path("/etc/gxp/runtime.env")),
          poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as con:
            con.exec_driver_sql(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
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
                groups=[dict(x) for x in con.execute(text(ACTIVITY_SQL),
                   {"start":PERIOD_START,"end":PERIOD_END}).mappings()]
                activity=summarize_activity(groups)
            finally: con.rollback()
    finally: engine.dispose()
    report={"schema":SCHEMA,"v194_sha256":V194_SHA,
            "database":"gxp_legacy_rehearsal",
            "chronology":chronology,"audit_activity":activity,
            "import_receipt_proven":False,
            "authoritative_semantic_mapping_adjudicated":False,
            "protected_outcomes":561,"write_authorizations":0,
            "database_writes":0}
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0
         and not args.output.exists() and not args.output.is_symlink(),
         "PRIVATE_OUTPUT")
    fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    summaries=[{"event":r["event"],"commit":r["git_history_commit"],
                "alias":r["source"]["alias_state"],
                "writer":r["source"]["writer_state"]}
                for r in chronology["code_snapshots_as_of_dates"]]
    print("V195_IMPORTER_CHRONOLOGY=PASS")
    print("IMPORTER_COMMIT_COUNT=3")
    print("CODE_AT_EVENT_DATES="+json.dumps(summaries,ensure_ascii=False))
    print("AUDIT_ACTIVITY_DAY_TOTALS="+json.dumps(
          activity["day_totals"],sort_keys=True))
    print("AUDIT_EVENT_TOTAL="+str(activity["event_count"]))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("IMPORT_RECEIPT_PROVEN=FALSE DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":
    main()
