"""V197 — frozen decision manifest for 555 historically misrouted Outcomes.

No update/commit capability. All cases explicitly held until semantic owner
adjudication. Two version-3 cases isolated as additional provenance exceptions.
Private report is mode 0600; stdout contains only aggregated counts.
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
from tools.audit_legacy_post_recovery_v187 import SOURCE_SHA, MANIFEST_SHA, SQL, AUDIT, pinned, REQUEST as V186
from tools.audit_legacy_post_outcome_v190 import V187_SHA,V188_SHA,V189_REQUEST,inspect as verify_live
from tools.qualify_db_ktra_live_v175 import db_url

SCHEMA="gxp-v197-restoration-decision-manifest/read-only/v1"
V190_SHA="e557f05ffeb776e2fbe253d1ee5b9fb9894d4677243d916117c9af1504a5e6c5"
V193_SHA="583b680471620d21d0eaab8389e3e71eef9d2e06a2a61ce2a79c3d8fe36d7bf9"
V196_SHA="6280e56d1f404a4b9faa8814e392438efddc1848c0501d8bceb9d59d99edb57f"

def gate(ok,code):
    if not ok:
        raise RuntimeError("BLOCKED=V197_"+code)

def decide(v193,v196):
    gate(isinstance(v193,dict)
      and v193.get("schema")=="gxp-v193-owner-origin-forensics/read-only/v1"
      and v193.get("validated_conflict_records")==555
      and v193.get("fields_authorized_for_replacement")==0
      and v193.get("database_writes")==0,"V193_CONTRACT")
    gate(isinstance(v196,dict)
      and v196.get("schema")=="gxp-v196-historical-owner-copy-rootcause/no-write/v1"
      and v196.get("historical_code_can_explain_all_555") is True
      and v196.get("executed_historical_code_on_database_proven") is False
      and v196.get("mapping_semantics_adjudicated") is False
      and v196.get("write_authorizations")==0
      and v196.get("database_writes")==0,"V196_CONTRACT")
    legacy=v193.get("private_records")
    cohort=v196.get("cohort")
    gate(isinstance(legacy,list) and len(legacy)==555
      and isinstance(cohort,dict)
      and cohort.get("copy_signature_count")==555
      and cohort.get("held_complex_count")==6,"POPULATION")
    copies=cohort.get("private_copy_rows")
    gate(isinstance(copies,list) and len(copies)==555,"COPY_ROWS")
    by_id={}
    for row in legacy:
        gate(isinstance(row,dict) and type(row.get("legacy_id")) is int,"LEGACY_SHAPE")
        k=row["legacy_id"]
        gate(k not in by_id,"LEGACY_DUPLICATE")
        by_id[k]=row
    gate(len(by_id)==555,"LEGACY_UNIQUE")
    evidence=Counter(); rows=[]; seen=set()
    for row in copies:
        gate(isinstance(row,dict) and type(row.get("legacy_id")) is int,"COPY_SHAPE")
        k=row["legacy_id"]
        gate(k not in seen and k in by_id,"COPY_ID")
        seen.add(k)
        original=by_id[k]
        gate(row["case_id"]==original["case_id"]
          and row["outcome_id"]==original["outcome_id"]
          and row["outcome_version"]==original["outcome_version"]
          and row["current_outcome"]==original["current_outcome"]
          and row["legacy_grade"]==original["source_grade"],"OWNER_PROVENANCE")
        gate(original["outcome_created_at"][:10]=="2026-09-09"
          and original["outcome_updated_at"][:10]=="2026-09-13"
          and original["assessment_updated_at"][:10]=="2026-12-10","TIMELINE")
        gate(row.get("historical_wrong_owner_writer_matches") is True
          and row.get("import_run_attested") is False
          and row.get("overwrite_authorized") is False
          and original.get("write_authorized") is False,"APPROVAL_FENCE")
        version=row["outcome_version"]
        gate(type(version) is int and version in (2,3),"VERSION")
        reason=("HOLD_EXTRA_ROW_VERSION_PROVENANCE" if version==3
                else "HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE")
        evidence[(reason,version)]+=1
        rows.append({
            "legacy_id":k,"case_id":row["case_id"],"outcome_id":row["outcome_id"],
            "observed_outcome_version":version,
            "observed_outcome":row["current_outcome"],
            "legacy_assessment":row["legacy_assessment"],
            "legacy_grade":row["legacy_grade"],
            "outcome_created_at":original["outcome_created_at"],
            "outcome_updated_at":original["outcome_updated_at"],
            "additional_version_anomaly":version==3,
            "decision":reason,
            "historical_import_executed_proven":False,
            "semantic_owner_adjudicated":False,
            "approved_for_update":False
        })
    gate(len(rows)==555 and len(seen)==555,"COVERAGE")
    gate(evidence=={("HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE",2):553,
                    ("HOLD_EXTRA_ROW_VERSION_PROVENANCE",3):2},
         "VERSION_COHORTS")
    return {
      "schema":SCHEMA,"v193_sha256":V193_SHA,"v196_sha256":V196_SHA,
      "total_review":561,"common_copy_signature":555,
      "held_complex_text":6,"row_version_2_held":553,"row_version_3_held":2,
      "semantic_mapping_adjudicated":False,
      "actual_september_import_execution_proven":False,
      "old_database_value_can_be_replaced":False,
      "write_authorizations":0,
      "decision_groups":[{"decision":k[0],"row_version":k[1],"count":v}
                         for k,v in sorted(evidence.items())],
      "rows":sorted(rows,key=lambda x:x["legacy_id"]),
      "complex_text_cases_are_not_restoration_candidates":True,
      "database_writes":0
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("snapshot","v185","v187","v188","v190","v193","v196","output"):
        p.add_argument("--"+n,required=True,type=Path)
    a=p.parse_args()
    source=pinned(a.snapshot,SOURCE_SHA)
    v185=pinned(a.v185,MANIFEST_SHA)
    v187=pinned(a.v187,V187_SHA)
    v188=pinned(a.v188,V188_SHA)
    v190=pinned(a.v190,V190_SHA)
    v193=pinned(a.v193,V193_SHA)
    v196=pinned(a.v196,V196_SHA)
    result=decide(v193,v196)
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
                live=[dict(x) for x in con.execute(text(SQL)).mappings()]
                a186=[dict(x) for x in con.execute(text(AUDIT),{"req":V186}).mappings()]
                a189=[dict(x) for x in con.execute(text(AUDIT),{"req":V189_REQUEST}).mappings()]
                gate(verify_live(source,v185,v187,v188,live,a186,a189)==v190,
                     "POST_V189_INTEGRITY")
                by_id={x["legacy_inspection_id"]:x for x in live}
                gate(len(live)==1496 and len(by_id)==1496,"LIVE_COUNT")
                for row in result["rows"]:
                    actual=by_id.get(row["legacy_id"])
                    gate(actual is not None
                         and actual["case_id"]==row["case_id"]
                         and actual["outcome_id"]==row["outcome_id"]
                         and actual["outcome_version"]==row["observed_outcome_version"]
                         and actual["outcome_result"]==row["observed_outcome"],
                         "LIVE_OWNER_DRIFT")
            finally: con.rollback()
    finally: eng.dispose()
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0
         and not a.output.exists() and not a.output.is_symlink(),"PRIVATE_OUTPUT")
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V197_HOLD_MANIFEST=PASS")
    print("DECISION_GROUPS="+json.dumps(result["decision_groups"],sort_keys=True))
    print("POST_V189_INTEGRITY=PASS")
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":
    main()
