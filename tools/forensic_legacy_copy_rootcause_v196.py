"""V196: historic importer wrong-owner writer forensic proof (read-only).

Distinguish (a) AST-backed historical importer code can copy legacy Kết quả
into BOTH CaseAssessment and InspectionOutcome, (b) 555 stored values have
the corresponding source signature, and (c) there is NO independent receipt
that proves which code executed on the rehearsal database on Sep 13.
No field repairs are authorized by this report.
"""
from __future__ import annotations
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
from collections import Counter

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from tools.audit_legacy_post_recovery_v187 import (
    SOURCE_SHA, MANIFEST_SHA, SQL, AUDIT, pinned, REQUEST as V186)
from tools.audit_legacy_post_outcome_v190 import (
    V187_SHA,V188_SHA,V189_REQUEST,inspect as verify_post_v189)
from tools.qualify_db_ktra_live_v175 import db_url
from tools.qualify_db_ktra_grade_owner_v173 import norm

V190_SHA="e557f05ffeb776e2fbe253d1ee5b9fb9894d4677243d916117c9af1504a5e6c5"
V192_SHA="215ae5f9ed3c5d6f6b302235d0bc6e81b8fb1287373612667be53677e56922b9"
V195_SHA="0de7acee509257f01a813b170a2e3c3a64813d98dd27bae9e5fdd917d516ef4b"
OLD_CREATED="589f9cdee38ead86df7453ac7fb6b4227a71a6ea"
OLD_UPDATED="e2bf00b71d2919ac6deeb327b11efd9ba5b2afbc"
IMPORTER_PATH="backend/app/domain/phase2_import.py"
SCHEMA="gxp-v196-historical-owner-copy-rootcause/no-write/v1"

def gate(ok,code):
    if not ok:
        raise RuntimeError("BLOCKED=V196_"+code)

def git(repo,*args):
    p=subprocess.run(
        ["git","-c","safe.directory="+str(repo),"-C",str(repo),*args],
        capture_output=True,text=True,timeout=120,check=False)
    gate(p.returncode==0,"GIT_"+args[0].replace("-","_").upper())
    return p.stdout

def extract_writer(code):
    gate(isinstance(code,str) and bool(code),"SOURCE_CODE")
    tree=ast.parse(code)
    alias=None
    for node in ast.walk(tree):
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and
                t.id=="FIELD_ALIASES" for t in node.targets):
            gate(alias is None,"MULTIPLE_ALIAS_MAPS")
            alias=ast.literal_eval(node.value)
    gate(isinstance(alias,dict),"ALIAS_MAP")
    assess_alias=alias.get("assessment_result")
    outcome_alias=alias.get("outcome_result")
    gate(isinstance(assess_alias,(set,list,tuple)) and
         "Kết quả" in assess_alias,"KET_QUA_ALIAS")
    # AST of the actual kwargs in constructors and expected_fields, not
    # comments or strings; both pathways must be consistent.
    constructor_sources={}
    for node in ast.walk(tree):
        if not isinstance(node,ast.Call):
            continue
        if not isinstance(node.func,ast.Name) or node.func.id not in (
                "CaseAssessment","InspectionOutcome"):
            continue
        name=node.func.id
        for kw in node.keywords:
            if kw.arg==("assessment_result" if name=="CaseAssessment"
                       else "outcome_result"):
                value=kw.value
                if isinstance(value,ast.BoolOp) and isinstance(value.op,ast.Or):
                    value=value.values[0]
                src=None
                if isinstance(value,ast.Call) and isinstance(value.func,ast.Attribute) and (
                    value.func.attr=="get" and isinstance(value.func.value,ast.Name)
                    and value.func.value.id=="row" and value.args and
                    isinstance(value.args[0],ast.Constant) and
                    isinstance(value.args[0].value,str)):
                    src=value.args[0].value
                constructor_sources.setdefault(name,[]).append(src)
    # A historical importer may route existing rows through expected_fields
    # and new rows through the constructor. Both must carry the same owner bug.
    def row_get_key(node):
        if isinstance(node,ast.BoolOp) and isinstance(node.op,ast.Or):
            node=node.values[0]
        if (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)
            and node.func.attr=="get" and isinstance(node.func.value,ast.Name)
            and node.func.value.id=="row" and node.args
            and isinstance(node.args[0],ast.Constant)
            and isinstance(node.args[0].value,str)):
            return node.args[0].value
        return None
    # Only the expected_fields keyword of _ensure_single_child for a
    # particular SQLAlchemy model is authoritative. Other dictionaries
    # (especially FIELD_ALIASES) are not write-path evidence.
    expected_sources={"CaseAssessment":[],"InspectionOutcome":[]}
    for node in ast.walk(tree):
        if not (isinstance(node,ast.Call)
                and isinstance(node.func,ast.Name)
                and node.func.id=="_ensure_single_child"):
            continue
        kws={kw.arg:kw.value for kw in node.keywords if kw.arg is not None}
        model=kws.get("model")
        if not isinstance(model,ast.Name) or model.id not in expected_sources:
            continue
        fields=kws.get("expected_fields")
        gate(isinstance(fields,ast.Dict),"EXPECTED_FIELDS_DICT")
        target=("assessment_result" if model.id=="CaseAssessment"
                else "outcome_result")
        matching=[row_get_key(v) for k,v in zip(fields.keys,fields.values)
                  if isinstance(k,ast.Constant) and k.value==target]
        gate(len(matching)==1,"EXPECTED_FIELD_COUNT")
        expected_sources[model.id].extend(matching)
    gate(expected_sources["CaseAssessment"]==["assessment_result"],
         "ASSESSMENT_EXPECTED_FIELDS")
    gate(expected_sources["InspectionOutcome"]==["assessment_result"],
         "OUTCOME_EXPECTED_FIELDS")
    gate(outcome_alias is None,"NO_HISTORICAL_OUTCOME_ALIAS")
    gate(constructor_sources.get("CaseAssessment")==["assessment_result"],
         "CASE_ASSESSMENT_WRITER")
    gate(constructor_sources.get("InspectionOutcome")==["assessment_result"],
         "INSPECTION_OUTCOME_WRITER")
    return {
      "legacy_assessment_alias_contains_ket_qua":True,
      "legacy_outcome_alias_present":outcome_alias is not None,
      "case_assessment_writer_field":"assessment_result",
      "inspection_outcome_writer_field":"assessment_result",
      "shared_field_to_both_models":True,
      "both_existing_and_new_paths_verified":True,
      "source_sha256":sha256(code.encode("utf-8")).hexdigest(),
      "historical_code_is_not_execution_receipt":True
    }

def check_v195(v195):
    gate(isinstance(v195,dict) and v195.get("schema")
        =="gxp-v195-importer-chronology/no-write/v1"
        and v195.get("database_writes")==0
        and v195.get("write_authorizations")==0
        and v195.get("import_receipt_proven") is False,"V195_CONTRACT")
    chron=v195.get("chronology")
    gate(isinstance(chron,dict),"CHRONOLOGY")
    times=chron.get("code_snapshots_as_of_dates")
    gate(isinstance(times,list) and len(times)==2,"DATE_SNAPSHOTS")
    by_event={r.get("event"):r.get("git_history_commit") for r in times}
    gate(by_event=={"OUTCOME_CREATED_2026_09_09":OLD_CREATED,
         "OUTCOME_UPDATED_2026_09_13":OLD_UPDATED},"GIT_DATE_DRIFT")
    return True

def analyze_copy(v192):
    gate(isinstance(v192,dict) and v192.get("schema")
         =="gxp-v192-owner-copy-evidence/read-only/v1"
         and v192.get("database_writes")==0
         and v192.get("fields_approved_for_write")==0
         and v192.get("conflicts_with_copy_signature")==555
         and v192.get("complex_text_held")==6,"V192_CONTRACT")
    rows=v192.get("conflict_rows")
    held=v192.get("complex_held_rows")
    gate(isinstance(rows,list) and len(rows)==555
         and isinstance(held,list) and len(held)==6,"ROW_COUNTS")
    ids=set();distribution=Counter();review=[]
    for r in rows:
        k=r.get("legacy_id")
        gate(type(k) is int and k not in ids,"ID_UNIQUE")
        ids.add(k)
        gate(r.get("source_at_original_import_proven") is False
             and r.get("overwrite_authorized") is False,
             "WRITE_DENIAL")
        gate(norm(r.get("legacy_assessment"))==norm(r.get("current_outcome"))
             and r.get("current_assessment")==r.get("current_outcome"),
             "COPY_SIGNATURE")
        gate(norm(r.get("legacy_grade"))!=norm(r.get("current_outcome")),
             "GRADE_CONFLICT")
        distribution[r["source_category"]]+=1
        review.append({"legacy_id":k,"case_id":r["case_id"],
             "outcome_id":r["outcome_id"],
             "outcome_version":r["outcome_version"],
             "legacy_assessment":r["legacy_assessment"],
             "legacy_grade":r["legacy_grade"],
             "current_outcome":r["current_outcome"],
             "historical_wrong_owner_writer_matches":True,
             "import_run_attested":False,"overwrite_authorized":False})
    gate(dict(distribution)=={
        "GRADE":528,"KH_DAT":19,"REMEDIATION":7,"OTHER":1},
        "GRADE_BREAKDOWN")
    gate(len({x["legacy_id"] for x in held})==6
         and not ({x["legacy_id"] for x in held}&ids),
         "HELD_PROTECTION")
    return {"copy_signature_count":555,"held_complex_count":6,
            "source_shapes":dict(sorted(distribution.items())),
            "private_copy_rows":sorted(review,key=lambda x:x["legacy_id"])}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot","v185","v187","v188","v190","v192","v195","repo","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    gate(a.repo.is_dir() and (a.repo/".git").exists(),"REPO")
    source=pinned(a.snapshot,SOURCE_SHA)
    v185=pinned(a.v185,MANIFEST_SHA)
    v187=pinned(a.v187,V187_SHA)
    v188=pinned(a.v188,V188_SHA)
    v190=pinned(a.v190,V190_SHA)
    v192=pinned(a.v192,V192_SHA)
    v195=pinned(a.v195,V195_SHA)
    check_v195(v195)
    signatures=analyze_copy(v192)
    code=[]
    for commit in (OLD_CREATED,OLD_UPDATED):
        raw=git(a.repo,"show",commit+":"+IMPORTER_PATH)
        code.append({"commit":commit,**extract_writer(raw)})
    gate(len(code)==2 and all(c["shared_field_to_both_models"] for c in code),
         "HISTORICAL_WRITER")
    engine=create_engine(db_url(Path("/etc/gxp/runtime.env")),
       poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READ_ONLY")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()
                     =="gxp_legacy_rehearsal","DB")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()
                     =="gxp_app","ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                     =="20261125_0034","REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='120s'")
                live=[dict(x) for x in con.execute(text(SQL)).mappings()]
                a186=[dict(x) for x in con.execute(text(AUDIT),{"req":V186}).mappings()]
                a189=[dict(x) for x in con.execute(text(AUDIT),
                      {"req":V189_REQUEST}).mappings()]
                gate(verify_post_v189(source,v185,v187,v188,live,a186,a189)==v190,
                     "POST_V189_DRIFT")
                actual={x["legacy_inspection_id"]:x for x in live}
                gate(len(actual)==1496,"LIVE_DUPLICATES")
                for r in signatures["private_copy_rows"]:
                    cur=actual[r["legacy_id"]]
                    gate(cur["case_id"]==r["case_id"] and
                         cur["outcome_id"]==r["outcome_id"] and
                         cur["outcome_result"]==r["current_outcome"] and
                         cur["outcome_version"]==r["outcome_version"] and
                         norm(cur["assessment_result"])==norm(r["legacy_assessment"]),
                         "CURRENT_OWNER_DRIFT")
            finally: con.rollback()
    finally: engine.dispose()
    report={"schema":SCHEMA,"v192_sha256":V192_SHA,"v195_sha256":V195_SHA,
         "source_sha256":SOURCE_SHA,
         "historical_importers":code,
         "cohort":signatures,
         "historical_code_can_explain_all_555":True,
         "executed_historical_code_on_database_proven":False,
         "mapping_semantics_adjudicated":False,
         "write_authorizations":0,
         "database_writes":0}
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0
         and not a.output.exists() and not a.output.is_symlink(),"PRIVATE_DIR")
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V196_HISTORICAL_WRITER_ROOTCAUSE=PASS")
    print("WRITER_SOURCE=legacy Kết quả -> CaseAssessment + InspectionOutcome")
    print("HISTORICAL_CODE_COMMITS=2")
    print("COPY_SIGNATURE=555 HELD_COMPLEX=6")
    print("SOURCE_SHAPES="+json.dumps(signatures["source_shapes"],sort_keys=True))
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("HISTORICAL_IMPORT_EXECUTION_PROVEN=FALSE")
    print("SEMANTIC_MAPPING_ADJUDICATED=FALSE DATABASE_WRITES=0 WRITE_APPROVALS=0")
if __name__=="__main__":
    main()
