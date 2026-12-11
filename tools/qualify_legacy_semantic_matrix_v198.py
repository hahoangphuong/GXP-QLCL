"""V198: source-faithful semantic and version-3 evidence matrix.

This is an independent reconciliation of the V197 hold manifest against
the pinned db.ktra snapshot. It classifies grade morphology and isolates
version-3 exceptions for private owner review; it never authorizes writes.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from tools.audit_legacy_post_recovery_v187 import SOURCE_SHA, pinned
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

V197_SHA="6548c3d4a220466235cd11dbe62d74e84059504ea360b722d8aff6a2aceb701e"
SCHEMA="gxp-v198-semantic-evidence-matrix/read-only/v1"

def gate(value,code):
    if not value:
        raise RuntimeError("BLOCKED=V198_"+code)

def index_ktra(snapshot):
    gate(isinstance(snapshot,dict) and isinstance(snapshot.get("db.ktra"),list),
         "SOURCE_STRUCTURE")
    out={}
    for row in snapshot["db.ktra"]:
        if not isinstance(row,dict): continue
        token=str(row.get("ID") or "").strip()
        if not token.isdecimal(): continue
        key=int(token)
        gate(key not in out,"SOURCE_DUP")
        out[key]=row
    gate(len(out)==1533,"SOURCE_COUNT")
    return out

def build(source,v197):
    gate(isinstance(v197,dict)
         and v197.get("schema")=="gxp-v197-restoration-decision-manifest/read-only/v1"
         and v197.get("v196_sha256")=="6280e56d1f404a4b9faa8814e392438efddc1848c0501d8bceb9d59d99edb57f"
         and v197.get("write_authorizations")==0
         and v197.get("database_writes")==0
         and v197.get("total_review")==561
         and v197.get("row_version_2_held")==553
         and v197.get("row_version_3_held")==2
         and v197.get("held_complex_text")==6
         and v197.get("semantic_mapping_adjudicated") is False,
         "V197_CONTRACT")
    rows=v197.get("rows")
    gate(isinstance(rows,list) and len(rows)==555,"V197_ROWS")
    idx=index_ktra(source)
    statuses=Counter();grades=Counter();changed=Counter()
    full=[]; seen=set(); exceptions=[]
    for r in rows:
        gate(isinstance(r,dict) and type(r.get("legacy_id")) is int,
             "CASE_ID_SHAPE")
        key=r["legacy_id"]
        gate(key not in seen and key in idx,"SOURCE_OWNER")
        seen.add(key)
        s=idx[key]
        gate(s.get("Kết quả")==r["legacy_assessment"]
             and s.get("Đ. giá")==r["legacy_grade"],
             "SOURCE_FIELD_DRIFT")
        gate(r["observed_outcome"] is not None
             and r.get("approved_for_update") is False
             and r.get("historical_import_executed_proven") is False
             and r.get("semantic_owner_adjudicated") is False,
             "WRITE_PROVENANCE")
        version=r["observed_outcome_version"]
        gate(type(version) is int and version in (2,3),"VERSION")
        reason=r["decision"]
        expected=("HOLD_EXTRA_ROW_VERSION_PROVENANCE" if version==3
                  else "HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE")
        gate(reason==expected,"HOLD_REASON")
        target=normalize_legacy_inspection_grade(s.get("Đ. giá"))
        gate(target is not None and target!="","SOURCE_GRADE")
        statuses[(version,reason)]+=1
        grades[target]+=1
        if r["observed_outcome"]!=target:
            changed["EXPLICIT_VALUE_DIFFERENCE"]+=1
        else:
            changed["SOURCE_EQUALS_CURRENT_RAW"]+=1
        entry={
           "legacy_id":key,"case_id":r["case_id"],
           "outcome_id":r["outcome_id"],
           "outcome_version":version,"current_outcome":r["observed_outcome"],
           "legacy_assessment_raw":s["Kết quả"],
           "legacy_grade_raw":s["Đ. giá"],
           "legacy_final_raw":s.get("ĐÁNH GIÁ CUỐI"),
           "legacy_grade_normalized":target,
           "observed_outcome_updated_at":r["outcome_updated_at"],
           "historical_code_bug_matches":True,
           "historical_import_execution_proven":False,
           "semantic_owner_approved":False,"update_approved":False,
           "decision":reason}
        full.append(entry)
        if version==3:
            exceptions.append(entry)
    gate(len(seen)==555 and len(exceptions)==2
         and statuses=={(2,"HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE"):553,
                        (3,"HOLD_EXTRA_ROW_VERSION_PROVENANCE"):2},
         "COHORT_INTEGRITY")
    gate(sum(grades.values())==555 and sum(changed.values())==555,
         "SOURCE_CLASS_COUNTS")
    return {"schema":SCHEMA,"source_sha256":SOURCE_SHA,
        "v197_sha256":V197_SHA,
        "protected_cohort":555,"separate_complex_held":6,
        "source_grade_groups":[{"normalized_grade":k,"count":v}
                              for k,v in sorted(grades.items())],
        "observed_difference_groups":dict(sorted(changed.items())),
        "version_groups":[{"version":key[0],"decision":key[1],"count":v}
                          for key,v in sorted(statuses.items())],
        "version_3_private_cases":exceptions,
        "protected_rows":sorted(full,key=lambda x:x["legacy_id"]),
        "semantic_adjudication_required":True,
        "runtime_import_execution_receipt_found":False,
        "write_approved_count":0,"database_writes":0}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot",required=True,type=Path)
    parser.add_argument("--v197",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    a=parser.parse_args()
    src=pinned(a.snapshot,SOURCE_SHA)
    previous=pinned(a.v197,V197_SHA)
    matrix=build(src,previous)
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0
         and not a.output.exists() and not a.output.is_symlink(),
         "PRIVATE_OUTPUT")
    fd=os.open(a.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(matrix,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V198_SEMANTIC_EVIDENCE_MATRIX=PASS")
    print("GRADE_GROUPS="+json.dumps(matrix["source_grade_groups"],ensure_ascii=False))
    print("DIFFERENCE_GROUPS="+json.dumps(matrix["observed_difference_groups"]))
    print("VERSION_3_EXCEPTION_COUNT=2")
    print("PROTECTED_OUTCOMES=561")
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":
    main()
