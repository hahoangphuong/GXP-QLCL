"""V199 — owner-neutral semantic risk triage for all 555 frozen Outcome conflicts.

Only a standalone A/B/C/D token is a strict grade. Historic normalization
preserves non-grade text and does NOT make it safe for automated overwrite.
All rows retain HOLD. This module has no DB connector or mutation capability.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from tools.audit_legacy_post_recovery_v187 import pinned
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

V198_SHA="6936eb411ad94329b3815ee69d3b35376d1786aae8d30a1ac78089b44660736e"
SCHEMA="gxp-v199-outcome-semantic-risk-triage/read-only/v1"

def gate(ok,code):
    if not ok:
        raise RuntimeError("BLOCKED=V199_"+code)

def evidence_bucket(raw):
    gate(isinstance(raw,str),"SOURCE_GRADE_TYPE")
    token=raw.strip()
    gate(bool(token),"SOURCE_GRADE_EMPTY")
    # These are only evidence categories, never owner authorizations.
    grade=normalize_legacy_inspection_grade(raw)
    if token.upper() in {"A","B","C","D","1","2","3","4"}:
        gate(grade in {"A","B","C","D"},"STRICT_CANONICAL")
        return "STANDALONE_GRADE",grade
    if token.casefold() == "kh. đạt":
        return "NON_GRADE_KH_DAT",raw
    if token.casefold() in {"khắc phục","báo cáo khắc phục"}:
        return "NON_GRADE_REMEDIATION",raw
    return "NON_GRADE_UNSTRUCTURED",raw

def classify(v198):
    gate(isinstance(v198,dict)
         and v198.get("schema")=="gxp-v198-semantic-evidence-matrix/read-only/v1"
         and v198.get("v197_sha256")
              =="6548c3d4a220466235cd11dbe62d74e84059504ea360b722d8aff6a2aceb701e"
         and v198.get("protected_cohort")==555
         and v198.get("separate_complex_held")==6
         and v198.get("write_approved_count")==0
         and v198.get("database_writes")==0
         and v198.get("semantic_adjudication_required") is True
         and v198.get("runtime_import_execution_receipt_found") is False,
         "V198_CONTRACT")
    rows=v198.get("protected_rows")
    gate(isinstance(rows,list) and len(rows)==555,"V198_ROWS")
    seen=set();groups=Counter();versions=Counter();bucket_version=Counter()
    restricted=[];private=[]
    for r in rows:
        gate(isinstance(r,dict) and type(r.get("legacy_id")) is int,
             "ROW_ID")
        key=r["legacy_id"]
        gate(key not in seen,"DUPLICATE_ROW")
        seen.add(key)
        grade=r.get("legacy_grade_raw")
        bucket,grade_value=evidence_bucket(grade)
        normalized=normalize_legacy_inspection_grade(grade)
        gate(normalized==r.get("legacy_grade_normalized"),
             "NORMALIZATION_DRIFT")
        ver=r.get("outcome_version")
        gate(type(ver) is int and ver in (2,3),"ROW_VERSION")
        gate(r.get("semantic_owner_approved") is False
             and r.get("update_approved") is False
             and r.get("historical_import_execution_proven") is False
             and r.get("historical_code_bug_matches") is True,
             "WRITE_FENCE")
        gate(isinstance(r.get("outcome_id"),str)
             and isinstance(r.get("case_id"),str),"OWNER_ID")
        expected=("HOLD_EXTRA_ROW_VERSION_PROVENANCE" if ver==3
                  else "HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE")
        gate(r.get("decision")==expected,"HOLD_REASON")
        groups[bucket]+=1
        versions[ver]+=1
        bucket_version[(bucket,ver)]+=1
        evidence={
          "legacy_id":key,"case_id":r["case_id"],
          "outcome_id":r["outcome_id"],
          "outcome_version":ver,
          "current_outcome":r["current_outcome"],
          "source_grade_raw":grade,
          "source_grade_normalized":normalized,
          "source_assessment_raw":r["legacy_assessment_raw"],
          "source_final_raw":r["legacy_final_raw"],
          "bucket":bucket,
          "historical_import_executed_proven":False,
          "semantic_mapping_adjudicated":False,
          "update_approved":False,
          "hold_reason":expected,
          "additional_version_provenance_required":ver==3
        }
        private.append(evidence)
        if bucket!="STANDALONE_GRADE" or ver==3:
            restricted.append(evidence)
    gate(len(seen)==555 and versions=={2:553,3:2},"POPULATION")
    gate(groups=={
        "STANDALONE_GRADE":528,
        "NON_GRADE_KH_DAT":19,
        "NON_GRADE_REMEDIATION":7,
        "NON_GRADE_UNSTRUCTURED":1},"BUCKET_COUNTS")
    gate(sum(groups.values())==555 and len(restricted)<=29,
         "RESTRICTED_COUNTS")
    return {
      "schema":SCHEMA,"v198_sha256":V198_SHA,
      "source_grade_buckets":[{"bucket":name,"count":count}
                              for name,count in sorted(groups.items())],
      "grade_version_cross_tab":[{"bucket":name,"row_version":ver,"count":n}
         for (name,ver),n in sorted(bucket_version.items())],
      "strict_grade_morphology_only":528,
      "non_grade_needs_business_review":27,
      "extra_version_3_cases":2,
      "version_3_intersection_with_non_grade":
            sum(n for (name,ver),n in bucket_version.items()
                if ver==3 and name!="STANDALONE_GRADE"),
      "all_conflicts_held":555,
      "additional_complex_held":6,
      "owner_rule_not_adjudicated":True,
      "import_execution_not_proven":True,
      "write_authorizations":0,"database_writes":0,
      "private_priority_review":sorted(restricted,key=lambda x:x["legacy_id"]),
      "private_all_rows":sorted(private,key=lambda x:x["legacy_id"])
    }

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v198",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    src=pinned(args.v198,V198_SHA)
    result=classify(src)
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0
         and not args.output.exists() and not args.output.is_symlink(),
         "PRIVATE_OUTPUT")
    fd=os.open(args.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V199_SEMANTIC_RISK_TRIAGE=PASS")
    print("GRADE_BUCKETS="+json.dumps(result["source_grade_buckets"],sort_keys=True))
    print("VERSION_CROSS_TAB="+json.dumps(result["grade_version_cross_tab"],sort_keys=True))
    print("PRIORITY_REVIEW_ROWS="+str(len(result["private_priority_review"])))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":
    main()
