"""V205 read-only reconciliation of directly inspected VBA evidence and frozen db.ktra.

This validates source row/header/owner identities only. JSON dict key ordering
is diagnostic, never treated as original workbook physical column proof.
The original workbook version and historical importer execution stay unproven.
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

V201_SHA="dff17bce70c229ed746ded0680365fca8a8ebaa1b4b02a23687bd32bbd05787e"
VBA_ZIP_SHA="6227fb0a6b3d74fa0f4cc655b94b021a40d65a508c2f2eefc62f1724c7b89ff7"
VBA_MAIN_SHA="f6d8138658cfcdd3999abbb1d6b08b552efd607df78fda8a10257291386c36b4"
VBA_RECORD_SHA="9c656a194839c5847789f4c12fcae67d392ed64f7053e241426865e527089b1d"
SOURCE_FIELDS=("Kết quả","Đ. giá","ĐÁNH GIÁ CUỐI")
SCHEMA="gxp-v205-vba-source-three-field-join/read-only/v1"

def gate(ok,code):
    if not ok:raise RuntimeError("BLOCKED=V205_"+code)

def clean(x):
    if x is None:return None
    text=str(x).strip()
    return None if text in ("","-","???","\\") else text

def source_index(snapshot):
    gate(isinstance(snapshot,dict)
       and isinstance(snapshot.get("db.ktra"),list),"SNAPSHOT_SCHEMA")
    index={}
    patterns=Counter()
    for row in snapshot["db.ktra"]:
        gate(isinstance(row,dict),"ROW_SHAPE")
        for field in SOURCE_FIELDS:
            gate(field in row,"SOURCE_FIELD_MISSING")
        raw=str(row.get("ID") or "").strip()
        if not raw.isdecimal():continue
        key=int(raw)
        gate(key>0 and key not in index,"ROW_ID")
        index[key]=row
        patterns[tuple(clean(row[field]) is not None for field in SOURCE_FIELDS)]+=1
    gate(len(index)==1533,"SOURCE_POPULATION")
    return index,patterns

def qualify(snapshot,v201):
    gate(v201.get("schema")=="gxp-v201-owner-adjudication-options/offline-no-write/v1"
      and v201.get("v200_sha256")==
        "7be0c67e2304b4d097970f05a5852998f880c8a9284eabc0cdad091c8842f8d6"
      and v201.get("v186_assessment_restored")==764
      and v201.get("v186_overlap_with_outcome_conflicts")==555
      and v201.get("v186_assessment_only")==209
      and v201.get("protected_outcome_conflicts")==555
      and v201.get("protected_outcome_complex")==6
      and v201.get("write_authorizations")==0
      and v201.get("database_writes")==0
      and v201.get("rollback_authorizations")==0
      and v201.get("source_evidence_conflict_status")=="NOT_ADJUDICATED",
      "V201_CONTRACT")
    rows=v201.get("private_case_matrix")
    gate(isinstance(rows,list) and len(rows)==764,"V201_ROWS")
    src,patterns=source_index(snapshot)
    checked=Counter();seen=set()
    for rec in rows:
        key=rec.get("legacy_id")
        gate(type(key) is int and key not in seen and key in src,
             "JOIN_ID")
        seen.add(key)
        s=src[key]
        gate(rec.get("assessment_value")==clean(s["Kết quả"]),
             "ASSESSMENT_VALUE_DRIFT")
        gate(rec.get("write_approved") is False
             and rec.get("assessment_owner_approved") is False
             and rec.get("outcome_owner_approved") is False,
             "OWNER_HOLD")
        if rec.get("has_protected_outcome"):
            checked["OVERLAP"]+=1
            gate(rec.get("source_grade_raw")==s["Đ. giá"]
              and rec.get("source_final_raw")==s["ĐÁNH GIÁ CUỐI"],
              "OUTCOME_FIELD_DRIFT")
        else:
            checked["ASSESSMENT_ONLY"]+=1
        gate(bool(rec.get("case_id")),"CASE_ID")
    gate(checked=={"OVERLAP":555,"ASSESSMENT_ONLY":209},
         "JOIN_POPULATION")
    example=src.get(1455)
    gate(example is not None
       and clean(example.get("Kết quả"))=="Đạt"
       and clean(example.get("Đ. giá"))=="A",
       "SOURCE_1455_EXAMPLE")
    # Dictionary insertion order is compared across rows but is not proof of
    # Excel coordinates; report any such observation as *diagnostic only*.
    ordinal={}
    headers=list(example.keys())
    for field in SOURCE_FIELDS:
        ordinal[field]=headers.index(field)+1
    expected={"Kết quả":12,"Đ. giá":17,"ĐÁNH GIÁ CUỐI":28}
    aligns=ordinal==expected
    return {"schema":SCHEMA,"snapshot_sha256":SOURCE_SHA,
       "v201_sha256":V201_SHA,"vba_archive_sha256":VBA_ZIP_SHA,
       "vba_main_sha256":VBA_MAIN_SHA,"vba_record_sha256":VBA_RECORD_SHA,
       "vba_control_bindings_from_existing_evidence":[
         {"field":"Kết quả","control":"edDKKetqua","column":12},
         {"field":"Đ. giá","control":"edKTKetqua","column":17},
         {"field":"ĐÁNH GIÁ CUỐI","control":"edDanhgiaCuoi","column":28}],
       "snapshot_json_key_order_diagnostic":ordinal,
       "snapshot_json_key_order_matches_vba_columns":aligns,
       "json_key_order_is_not_excel_provenance":True,
       "source_valid_id_rows":len(src),
       "source_field_presence_patterns":[
         {"assessment_present":keys[0],"grade_present":keys[1],
          "final_present":keys[2],"count":n}
         for keys,n in sorted(patterns.items())],
       "source_example_1455_three_field_distinction_verified":True,
       "source_example_1455_date_version_difference_unresolved":True,
       "v201_assessment_rows_verified":764,
       "v201_overlapping_held_outcome_rows_verified":555,
       "v201_assessment_only_rows_verified":209,
       "additional_complex_outcomes_held":6,
       "vba_archive_bytes_rechecked_in_this_vm_run":False,
       "workbook_import_version_proven":False,
       "historic_import_execution_proven":False,
       "business_owner_approval":False,
       "write_authorizations":0,"database_writes":0,
       "rollback_authorizations":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--v201",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result=qualify(pinned(a.snapshot,SOURCE_SHA),
        pinned(a.v201,V201_SHA))
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
       and stat.S_IMODE(folder.stat().st_mode)&0o077==0
       and not a.output.exists() and not a.output.is_symlink(),
       "PRIVATE_OUTPUT")
    fd=os.open(a.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V205_SOURCE_THREE_FIELD_JOIN=PASS")
    print("VALID_SOURCE_ROWS=1533")
    print("V201_ASSESSMENT_AND_OUTCOME=555")
    print("V201_ASSESSMENT_ONLY=209")
    print("SOURCE_FIELD_PATTERNS="+json.dumps(result["source_field_presence_patterns"]))
    print("JSON_ORDER_DIAGNOSTIC="+json.dumps(
        result["snapshot_json_key_order_diagnostic"],ensure_ascii=False))
    print("JSON_ORDER_MATCHES_VBA="+str(
        result["snapshot_json_key_order_matches_vba_columns"]).upper())
    print("VBA_BYTES_RECHECKED_ON_VM=FALSE")
    print("SOURCE_VERSION_AT_IMPORT_PROVEN=FALSE")
    print("OWNER_APPROVED=FALSE DATABASE_WRITES=0")
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())

if __name__=="__main__":main()
