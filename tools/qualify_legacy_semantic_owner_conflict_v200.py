"""V200: source-to-owner semantic collision review (offline; no writes).

Pins original V185 assessment preflight, V199 protected Outcome risk packet,
and Git historical DESIGN_ONLY contract. Does not decide which contract wins.
No database connection, update code or implicit owner remapping.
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

from tools.audit_legacy_post_recovery_v187 import SOURCE_SHA,MANIFEST_SHA,pinned

V199_SHA="fbe20f0aab02cf5b7112fbfaf6c05482623f26bbbb87595551a3afcce80cd25d"
CONTRACT_COMMIT="98365f356117f14f18b3746160fc1d13ecce16fd"
CONTRACT_PATH="artifacts/legacy_audit/db_ktra_domain_contract_v1.json"
SCHEMA="gxp-v200-owner-semantic-contract-conflict/read-only/v1"

def gate(ok,code):
    if not ok:
        raise RuntimeError("BLOCKED=V200_"+code)

def read_design_contract(repo):
    gate(repo.is_dir() and (repo/".git").exists(),"REPO")
    p=subprocess.run(["git","-c","safe.directory="+str(repo),"-C",
          str(repo),"show",CONTRACT_COMMIT+":"+CONTRACT_PATH],
          capture_output=True,text=True,check=False,timeout=90)
    gate(p.returncode==0,"DESIGN_CONTRACT_GIT")
    raw=p.stdout.encode("utf-8")
    contract=json.loads(raw)
    gate(contract.get("status")=="DESIGN_ONLY"
       and contract.get("artifact_type")=="db_ktra_domain_contract",
       "DESIGN_STATUS")
    facts=contract.get("facts")
    gate(isinstance(facts,list),"DESIGN_FACTS")
    results=[f for f in facts if f.get("legacy_source")=="db.ktra.Kết quả"]
    gate(len(results)==1
       and results[0].get("canonical_owner")=="InspectionOutcome.outcome_result",
       "DESIGN_OUTCOME_OWNER")
    assessments=[f for f in facts if f.get("canonical_owner")==
                 "CaseAssessment.assessment_result"]
    gate(len(assessments)==1
       and assessments[0].get("legacy_source")!= "db.ktra.Kết quả",
       "DESIGN_ASSESSMENT_OWNER")
    gate(any("Current importer maps db.ktra.Kết quả" in x
          for x in contract.get("known_contamination",[])),
         "DESIGN_CONTAMINATION")
    return {"status":"DESIGN_ONLY",
            "design_ket_qua_owner":"InspectionOutcome.outcome_result",
            "design_assessment_source":assessments[0]["legacy_source"],
            "contract_git_commit":CONTRACT_COMMIT,
            "contract_sha256_utf8":sha256(raw).hexdigest(),
            "not_runtime_proof":True}

def compare(snapshot,v185,v199,design):
    gate(v185.get("schema")=="v185-assessment-recovery-preflight-v1"
      and v185.get("source_sha256")==SOURCE_SHA
      and v185.get("apply_qualified") is False
      and v185.get("database_writes")==0
      and v185.get("counts",{}).get("ASSESSMENT_NULL")==764,
      "V185_CONTRACT")
    gate(v199.get("schema")=="gxp-v199-outcome-semantic-risk-triage/read-only/v1"
      and v199.get("v198_sha256")==
            "6936eb411ad94329b3815ee69d3b35376d1786aae8d30a1ac78089b44660736e"
      and v199.get("strict_grade_morphology_only")==528
      and v199.get("non_grade_needs_business_review")==27
      and v199.get("all_conflicts_held")==555
      and v199.get("additional_complex_held")==6
      and v199.get("write_authorizations")==0
      and v199.get("database_writes")==0,"V199_CONTRACT")
    gate(design.get("status")=="DESIGN_ONLY"
      and design.get("design_ket_qua_owner")==
                "InspectionOutcome.outcome_result"
      and design.get("not_runtime_proof") is True,"DESIGN_GATE")
    source={}
    for r in snapshot["db.ktra"]:
        if not isinstance(r,dict): continue
        token=str(r.get("ID") or "").strip()
        if not token.isdecimal():continue
        key=int(token)
        gate(key not in source,"SOURCE_DUPLICATE")
        source[key]=r
    gate(len(source)==1533,"SOURCE_COUNT")
    assessment=v185.get("candidates")
    held=v199.get("private_all_rows")
    gate(isinstance(assessment,list) and len(assessment)==764
      and isinstance(held,list) and len(held)==555,"ROW_COUNTS")
    a_ids=set(); a_rows=[]
    for r in assessment:
        key=r.get("legacy_id")
        gate(type(key) is int and key not in a_ids and key in source,
             "ASSESSMENT_ID")
        a_ids.add(key)
        gate(r.get("source_value")==str(source[key].get("Kết quả") or "").strip(),
             "ASSESSMENT_SOURCE_DRIFT")
        gate(isinstance(r.get("assessment_id"),str)
          and isinstance(r.get("case_id"),str),"ASSESSMENT_OWNER")
        a_rows.append({"legacy_id":key,
              "assessment_id":r["assessment_id"],"case_id":r["case_id"],
              "source_ket_qua":r["source_value"],
              "current_recovery_provenance":"V186_AUDIT_VERIFIED_V187",
              "source_owner_disputed":True,
              "revert_approved":False,"write_approved":False})
    h_ids=set()
    for r in held:
        key=r.get("legacy_id")
        gate(type(key) is int and key not in h_ids and key in source,
             "OUTCOME_ID")
        h_ids.add(key)
        gate(r.get("update_approved") is False
          and r.get("source_assessment_raw")==source[key].get("Kết quả")
          and r.get("source_grade_raw")==source[key].get("Đ. giá"),
          "OUTCOME_SOURCE_DRIFT")
    gate(len(a_ids)==764 and len(h_ids)==555,"OWNER_COUNT")
    overlap=a_ids & h_ids
    gate(len(overlap)==555,
         "OVERLAP_EXPECTATION")
    # V185 Kết quả cohort should contain all conflict rows. The semantic
    # owner dispute affects ALL 764, not just those 555 also in Outcome.
    rows_by_id={r["legacy_id"]:r for r in a_rows}
    groups=Counter()
    for key in a_ids:
        groups["ASSESSMENT_AND_PROTECTED_OUTCOME" if key in overlap
               else "ASSESSMENT_ONLY"]+=1
    gate(groups=={"ASSESSMENT_AND_PROTECTED_OUTCOME":555,
                  "ASSESSMENT_ONLY":209},"ASSESSMENT_GROUPS")
    return {
      "schema":SCHEMA,"source_sha256":SOURCE_SHA,
      "v185_sha256":MANIFEST_SHA,"v199_sha256":V199_SHA,
      "historic_design_evidence":design,
      "current_applied_mapping":{"db.ktra.Kết quả":
                "CaseAssessment.assessment_result",
          "db.ktra.Đ. giá":"InspectionOutcome.outcome_result"},
      "semantic_mapping_conflict":True,
      "design_is_not_execution_receipt":True,
      "v186_assessment_rows":764,
      "assessment_also_in_protected_outcome":555,
      "assessment_without_protected_outcome":209,
      "outcome_conflicts":555,"outcome_complex_held":6,
      "owner_adjudication_needed_for_assessment":764,
      "no_overwrite_or_revert_authorized":True,
      "decision_state":"HOLD_FOR_HUMAN_SEMANTIC_ADJUDICATION",
      "private_assessment_rows":sorted(a_rows,key=lambda r:r["legacy_id"]),
      "write_authorizations":0,"database_writes":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ("snapshot","v185","v199","repo","output"):
        p.add_argument("--"+x,required=True,type=Path)
    a=p.parse_args()
    src=pinned(a.snapshot,SOURCE_SHA)
    v185=pinned(a.v185,MANIFEST_SHA)
    v199=pinned(a.v199,V199_SHA)
    design=read_design_contract(a.repo)
    result=compare(src,v185,v199,design)
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
       and stat.S_IMODE(folder.stat().st_mode)&0o077==0
       and not a.output.exists() and not a.output.is_symlink(),"PRIVATE_REPORT")
    fd=os.open(a.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V200_OWNER_SEMANTIC_CONFLICT=PASS")
    print("ASSESSMENT_APPLIED=764")
    print("ASSESSMENT_OVERLAP_OUTCOME_CONFLICT=555")
    print("ASSESSMENT_ONLY=209")
    print("DESIGN_ONLY_IS_NOT_RUNTIME_PROOF=TRUE")
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":
    main()
