"""V201: non-executable alternative field-owner adjudication dossiers.

Compare currently applied V186 semantic mapping with historical DESIGN_ONLY
contract; do not infer authority, change records, or construct UPDATE SQL.
"""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from tools.audit_legacy_post_recovery_v187 import pinned

V200_SHA="7be0c67e2304b4d097970f05a5852998f880c8a9284eabc0cdad091c8842f8d6"
V199_SHA="fbe20f0aab02cf5b7112fbfaf6c05482623f26bbbb87595551a3afcce80cd25d"
SCHEMA="gxp-v201-owner-adjudication-options/offline-no-write/v1"

def require(ok, code):
    if not ok:
        raise RuntimeError("BLOCKED=V201_"+code)

def make_options(v200,v199):
    require(isinstance(v200,dict) and v200.get("schema")==
      "gxp-v200-owner-semantic-contract-conflict/read-only/v1"
      and v200.get("v199_sha256")==V199_SHA
      and v200.get("v186_assessment_rows")==764
      and v200.get("assessment_also_in_protected_outcome")==555
      and v200.get("assessment_without_protected_outcome")==209
      and v200.get("owner_adjudication_needed_for_assessment")==764
      and v200.get("semantic_mapping_conflict") is True
      and v200.get("no_overwrite_or_revert_authorized") is True
      and v200.get("write_authorizations")==0
      and v200.get("database_writes")==0,"V200_CONTRACT")
    require(isinstance(v199,dict) and v199.get("schema")==
      "gxp-v199-outcome-semantic-risk-triage/read-only/v1"
      and v199.get("strict_grade_morphology_only")==528
      and v199.get("non_grade_needs_business_review")==27
      and v199.get("all_conflicts_held")==555
      and v199.get("additional_complex_held")==6
      and v199.get("extra_version_3_cases")==2
      and v199.get("write_authorizations")==0
      and v199.get("database_writes")==0,"V199_CONTRACT")
    design=v200.get("historic_design_evidence")
    require(isinstance(design,dict) and design.get("status")=="DESIGN_ONLY"
      and design.get("design_ket_qua_owner")==
         "InspectionOutcome.outcome_result"
      and design.get("not_runtime_proof") is True,"DESIGN_ONLY")
    assessment=v200.get("private_assessment_rows")
    outcome=v199.get("private_all_rows")
    require(isinstance(assessment,list) and len(assessment)==764
       and isinstance(outcome,list) and len(outcome)==555,"POPULATION")
    a={};o={}
    for row in assessment:
        key=row.get("legacy_id")
        require(type(key) is int and key not in a
           and row.get("write_approved") is False
           and row.get("revert_approved") is False
           and row.get("source_owner_disputed") is True,
           "ASSESSMENT_HOLD")
        a[key]=row
    for row in outcome:
        key=row.get("legacy_id")
        require(type(key) is int and key not in o
           and row.get("update_approved") is False
           and row.get("semantic_mapping_adjudicated") is False
           and row.get("historical_import_executed_proven") is False,
           "OUTCOME_HOLD")
        o[key]=row
    overlap=set(a)&set(o)
    require(len(a)==764 and len(o)==555 and len(overlap)==555,
       "COHORT_OVERLAP")
    for key in overlap:
        require(a[key]["case_id"]==o[key]["case_id"]
          and a[key]["source_ket_qua"]==o[key]["source_assessment_raw"],
          "SOURCE_JOIN")
    require(v199.get("version_3_intersection_with_non_grade")==1,
       "VERSION_EXCEPTION_INTERSECTION")
    cases=[]
    for key in sorted(set(a)|set(o)):
        aa=a.get(key);oo=o.get(key)
        cases.append({
           "legacy_id":key,
           "case_id":aa["case_id"] if aa else oo["case_id"],
           "has_v186_assessment":bool(aa),
           "has_protected_outcome":bool(oo),
           "assessment_value":aa["source_ket_qua"] if aa else None,
           "outcome_observed_value":oo["current_outcome"] if oo else None,
           "source_grade_raw":oo["source_grade_raw"] if oo else None,
           "source_final_raw":oo["source_final_raw"] if oo else None,
           "outcome_grade_bucket":oo["bucket"] if oo else None,
           "outcome_row_version":oo["outcome_version"] if oo else None,
           "assessment_owner_approved":False,
           "outcome_owner_approved":False,
           "final_evaluation_write_allowed":False,
           "write_approved":False
        })
    require(len(cases)==764,"TOTAL_UNIQUE_CASES")
    options=[
      {"option":"A_CURRENT_V186_MAPPING",
       "ket_qua_owner":"CaseAssessment.assessment_result",
       "de_gia_owner":"InspectionOutcome.outcome_result",
       "design_conflict_unresolved":True,
       "requires_approval":True,"approved":False,
       "assessment_records_to_review":764,
       "outcome_records_to_review":561,
       "historical_import_receipt_needed":True,
       "sql_updates":0},
      {"option":"B_HISTORIC_DESIGN_ONLY_MAPPING",
       "ket_qua_owner":"InspectionOutcome.outcome_result",
       "de_gia_owner":"UNRESOLVED_REQUIRES_EXPLICIT_OWNER",
       "assessment_source":"UNRESOLVED_SEPARATE_DOSSIER_SOURCE",
       "requires_approval":True,"approved":False,
       "assessment_records_to_review":764,
       "outcome_records_to_review":561,
       "historical_import_receipt_needed":True,
       "sql_updates":0}
    ]
    return {"schema":SCHEMA,"v200_sha256":V200_SHA,
       "v199_sha256":V199_SHA,
       "source_evidence_conflict_status":"NOT_ADJUDICATED",
       "design_only_is_not_authoritative":True,
       "unique_cases_in_collision_review":764,
       "v186_assessment_restored":764,
       "v186_overlap_with_outcome_conflicts":555,
       "v186_assessment_only":209,
       "protected_outcome_conflicts":555,
       "protected_outcome_complex":6,
       "source_grade_morphology_abcd":528,
       "source_grade_other_text":27,
       "additional_row_version_3_exceptions":2,
       "mapping_options":options,
       "decision_questions":[
         "What does db.ktra.Kết quả represent: dossier assessment or initial inspection outcome?",
         "What does db.ktra.Đ. giá represent and which typed canonical field owns A/B/C and non-grade text?",
         "Which independently attested legacy source represents CaseAssessment.assessment_result?",
         "Should db.ktra.ĐÁNH GIÁ CUỐI remain solely an independent final/CAPA conclusion?",
         "Which business authority and documentary reference approves the chosen mapping?",
         "Are historical import execution receipts or individual audit events available for the 555 conflicts and two row_version=3 exceptions?"
       ],
       "private_case_matrix":cases,
       "write_authorizations":0,"database_writes":0,
       "rollback_authorizations":0,
       "no_database_write_capability":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("v200","v199","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    report=make_options(pinned(a.v200,V200_SHA),pinned(a.v199,V199_SHA))
    folder=a.output.parent
    require(folder.is_dir() and not folder.is_symlink()
       and stat.S_IMODE(folder.stat().st_mode)&0o077==0
       and not a.output.exists() and not a.output.is_symlink(),
       "PRIVATE_REPORT_DIR")
    fd=os.open(a.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2,sort_keys=True)
        f.flush();os.fsync(f.fileno())
    print("V201_OWNER_ADJUDICATION_OPTIONS=PASS")
    print("UNIQUE_CASES=764")
    print("ASSESSMENT_AND_OUTCOME_OVERLAP=555 ASSESSMENT_ONLY=209")
    print("SEMANTIC_OPTIONS=2 BOTH_UNAPPROVED")
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0 ROLLBACK_APPROVALS=0")

if __name__=="__main__":
    main()
