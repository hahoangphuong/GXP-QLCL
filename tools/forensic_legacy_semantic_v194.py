"""V194: inspect contradictory September legacy semantic designs and source-code provenance.

Read only: historical Git commits are design/code evidence, never evidence of
actual execution against rehearsal. Emits only aggregate evidence to stdout;
full history, source-derived facts, and two exceptional cases stay in 0600 file.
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

V193_SHA="583b680471620d21d0eaab8389e3e71eef9d2e06a2a61ce2a79c3d8fe36d7bf9"
HISTORICAL_DESIGN_COMMIT="98365f356117f14f18b3746160fc1d13ecce16fd"
HISTORICAL_CONTRACT="artifacts/legacy_audit/db_ktra_domain_contract_v1.json"
IMPORTER_PATH="backend/app/domain/phase2_import.py"
SCHEMA="gxp-v194-semantic-provenance/read-only/v1"

def gate(ok,code):
    if not ok:
        raise RuntimeError("BLOCKED=V194_"+code)

def git(repo,*args):
    p=subprocess.run(
        ["git","-c","safe.directory="+str(repo),"-C",str(repo),*args],
        capture_output=True,text=True,timeout=120,check=False)
    gate(p.returncode==0,"GIT_"+(args[0].upper().replace("-","_")))
    return p.stdout

def prove_semantic_handoff(historical,current):
    gate(isinstance(historical,dict) and historical.get("status")=="DESIGN_ONLY",
         "HISTORICAL_DESIGN_STATUS")
    facts=historical.get("facts")
    gate(isinstance(facts,list),"HISTORICAL_FACTS")
    older=[f for f in facts if isinstance(f,dict)
           and f.get("legacy_source")=="db.ktra.Kết quả"]
    gate(len(older)==1,"HISTORICAL_KET_QUA")
    old=older[0]
    gate(old.get("canonical_owner")=="InspectionOutcome.outcome_result",
         "HISTORICAL_OWNER")
    gate('"assessment_result": row.get("assessment_result") or None' in current
         and 'outcome_result=normalize_legacy_inspection_grade(row.get("outcome_result")) or None'
              in current
         and '"assessment_result": {"' in current
         and '"outcome_result": {"Đ. giá"}' in current,
         "CURRENT_IMPORTER_CONTRACT")
    return {
       "historical_source":"db.ktra.Kết quả",
       "historical_design_status":"DESIGN_ONLY",
       "historical_design_owner":old["canonical_owner"],
       "current_source_for_assessment":"db.ktra.Kết quả",
       "current_source_for_outcome":"db.ktra.Đ. giá",
       "semantic_design_conflict":True,
       "design_contract_does_not_attest_runtime":True,
       "current_source_does_not_prove_historical_execution":True
    }

def assess_v193(report):
    gate(isinstance(report,dict) and report.get("schema")
        =="gxp-v193-owner-origin-forensics/read-only/v1"
        and report.get("database_writes")==0
        and report.get("fields_authorized_for_replacement")==0
        and report.get("validated_conflict_records")==555,
        "V193_CONTRACT")
    records=report.get("private_records")
    gate(isinstance(records,list) and len(records)==555,"V193_RECORDS")
    seen=set(); version=Counter(); dates=Counter(); unusual=[]
    for r in records:
        k=r["legacy_id"]
        gate(type(k) is int and k not in seen,"RECORD_ID")
        seen.add(k)
        v=r["outcome_version"]
        gate(type(v) is int and v>=1,"OUTCOME_VERSION")
        version[v]+=1
        gate(r["outcome_created_at"][:10]=="2026-09-09"
             and r["outcome_updated_at"][:10]=="2026-09-13"
             and r["assessment_updated_at"][:10]=="2026-12-10",
             "ORIGIN_TIMELINE")
        dates[(r["outcome_created_at"][:10],r["outcome_updated_at"][:10])]+=1
        if v!=2:
            unusual.append({"legacy_id":k,"case_id":r["case_id"],
              "outcome_id":r["outcome_id"],
              "outcome_version":v,"outcome_updated_at":r["outcome_updated_at"],
              "source_grade":r["source_grade"],
              "current_outcome":r["current_outcome"]})
    gate(version=={2:553,3:2} and len(unusual)==2,"VERSION_DISTRIBUTION")
    return {"versions":dict(sorted(version.items())),
       "creation_update_groups":[{"created":a,"updated":b,"count":n}
             for (a,b),n in sorted(dates.items())],
       "exception_count":2,"exception_records":unusual}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--v193",required=True,type=Path)
    p.add_argument("--importer",required=True,type=Path)
    p.add_argument("--repo",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    gate(a.repo.is_dir() and (a.repo/".git").exists(),"REPOSITORY")
    gate(a.v193.is_file() and not a.v193.is_symlink()
         and sha256(a.v193.read_bytes()).hexdigest()==V193_SHA,"V193_SHA")
    oldreport=json.loads(a.v193.read_bytes())
    cohort=assess_v193(oldreport)
    gate(a.importer.is_file() and not a.importer.is_symlink(),"IMPORTER")
    current=a.importer.read_text(encoding="utf-8")
    design=json.loads(git(a.repo,"show",
                         HISTORICAL_DESIGN_COMMIT+":"+HISTORICAL_CONTRACT))
    semantic=prove_semantic_handoff(design,current)

    history=git(a.repo,"log","--all","--format=%H%x09%aI%x09%s",
               "--since=2026-09-08","--until=2026-09-16","--",IMPORTER_PATH)
    commits=[]
    for line in history.splitlines():
        parts=line.split("\t",2)
        gate(len(parts)==3,"HISTORY_LINE")
        commits.append({"sha":parts[0],"author_date":parts[1],"subject":parts[2]})
    # These are Git records, not receipts for running import commands.
    shallow=git(a.repo,"rev-parse","--is-shallow-repository").strip()
    gate(shallow in ("true","false"),"SHALLOW_REPO")
    report={"schema":SCHEMA,"v193_sha256":V193_SHA,
      "historical_design_commit":HISTORICAL_DESIGN_COMMIT,
      "historical_design_source_sha256":sha256(json.dumps(
          design,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
      "current_importer_sha256":sha256(current.encode()).hexdigest(),
      "semantic_handoff":semantic,"temporal_evidence":cohort,
      "importer_commits_in_window":commits,
      "git_history_shallow":shallow=="true",
      "original_import_command_receipt_found":False,
      "historical_database_write_provenance_verified":False,
      "owner_write_approvals":0,"database_writes":0}
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0
         and not a.output.exists() and not a.output.is_symlink(),"PRIVATE_OUTPUT")
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V194_SEMANTIC_ORIGIN_REVIEW=PASS")
    print("SEMANTIC_DESIGN_CONFLICT=TRUE HISTORICAL_DESIGN_ONLY=TRUE")
    print("V193_OUTCOME_VERSION_DISTRIBUTION="+json.dumps(cohort["versions"],sort_keys=True))
    print("OUTCOME_VERSION_EXCEPTIONS="+str(cohort["exception_count"]))
    print("HISTORICAL_IMPORTER_COMMITS_IN_WINDOW="+str(len(commits)))
    print("GIT_HISTORY_SHALLOW="+shallow.upper())
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0 IMPORT_RECEIPT_PROVEN=FALSE")

if __name__=="__main__":
    main()
