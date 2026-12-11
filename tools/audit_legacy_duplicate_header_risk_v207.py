"""V207 — read-only audit of legacy db.ktra repeated-header collision.

The frozen snapshot retains the LAST physical occurrence for five repeated
headings. The workbook evidence is pinned separately and not shipped to Git.
Read-only replay only: neither owner source authority nor DB-write approval.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

from tools.audit_legacy_post_recovery_v187 import SOURCE_SHA, pinned

SCHEMA="gxp-v207-duplicate-header-date-risk/read-only/v1"
WORKBOOK_SHA="c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d"
SOURCE_HASHES={
 "Ngày nộp":"f5f09ea9",
 "Ngày T. định":"1410ce28",
 "Thẩm định HSĐK":"a753e8d6",
 "Cấp CC":"b37d7e9b",
 "Cấp ĐĐK":"cf0a08b6",
 "Ngày thẩm định":"2578daf2",
 "Kết quả":"aa40fdbe",
 "Đ. giá":"37c82a5f",
 "ĐÁNH GIÁ CUỐI":"80fee94a",
 "Mã hồ sơ":"0bdfe9f6",
}
DUPLICATE_PHYSICAL_COLUMNS={
 "Ngày nộp":[8,19,22],
 "Ngày T. định":[20,23],
 "Thẩm định HSĐK":[38,46],
 "Cấp CC":[44,53],
 "Cấp ĐĐK":[45,54],
}
EXPECTED_COUNTS={
 "Ngày nộp":179,"Ngày T. định":172,"Thẩm định HSĐK":1496,
 "Cấp CC":1496,"Cấp ĐĐK":1496,
 "Ngày thẩm định":713,"Kết quả":764,"Đ. giá":1284,
 "ĐÁNH GIÁ CUỐI":1294,"Mã hồ sơ":1012,
}
SOURCE_METRICS={
 "dossier_submission_H":1020,"capa1_submission_S":917,
 "capa2_submission_V":179,"first_only":851,"last_only":10,
 "both_present_different":169,"total_distinct_at_risk":1030,
}
ISO_DATE=re.compile(r"^\d{4}-\d{2}-\d{2}(?: 00:00:00\+00:00)?$")

def gate(ok,code):
    if not ok:raise RuntimeError("BLOCKED=V207_"+code)

def fnv1a(value):
    h=2166136261
    for b in value.encode("utf-8"):
        h=((h^b)*16777619)&0xffffffff
    return f"{h:08x}"

def valid_snapshot(snap):
    gate(isinstance(snap,dict) and isinstance(snap.get("db.ktra"),list),
         "SNAPSHOT_SHAPE")
    src={}
    for row in snap["db.ktra"]:
        gate(isinstance(row,dict),"ROW")
        raw=str(row.get("ID") or "").strip()
        if not raw.isdecimal() or int(raw)<=0:
            continue
        key=int(raw)
        gate(key not in src,"DUPLICATE_ID")
        src[key]=row
    gate(len(src)==1533,"SOURCE_COUNT")
    hashes={};presence={}
    for field in SOURCE_HASHES:
        gate(all(field in r for r in src.values()),"FIELD_MISSING")
        text="\n".join(f"{id}:{str(src[id].get(field) or '')}"
                       for id in sorted(src))
        hashes[field]=fnv1a(text)
        presence[field]=sum(
            str(r.get(field) or "").strip() not in ("","-")
            for r in src.values())
        gate(hashes[field]==SOURCE_HASHES[field],"SOURCE_CONTENT_"+str(list(SOURCE_HASHES).index(field)))
        gate(presence[field]==EXPECTED_COUNTS[field],"SOURCE_PRESENCE")
    row=src[1455]
    gate(str(row["Ngày nộp"])=="" and row["Kết quả"]=="Đạt"
       and row["Đ. giá"]=="A","ID1455_FROZEN")
    return src,hashes,presence

def parse_source_date(v):
    value=str(v or "").strip()
    if value in ("","-"):
        return None
    if not ISO_DATE.fullmatch(value):
        return "UNPARSEABLE"
    try:return datetime.fromisoformat(value[:10]).date().isoformat()
    except ValueError:return "UNPARSEABLE"

def date_or_none(v):
    if v is None:return None
    if hasattr(v,"date"):return v.date().isoformat()
    if hasattr(v,"isoformat"):return v.isoformat()
    return str(v)[:10]

def classify(source,db_rows):
    gate(isinstance(db_rows,list) and len(db_rows)<=2000,"DB_SIZE")
    counts=Counter();detail=[];seen=set()
    for row in db_rows:
        key=row.get("legacy_inspection_id")
        gate(type(key) is int and key not in seen,"CASE_JOIN")
        seen.add(key)
        if key not in source:
            counts["CASE_NO_FROZEN_SOURCE"]+=1
            continue
        frozen=parse_source_date(source[key].get("Ngày nộp"))
        app=date_or_none(row.get("submitted_on"))
        cap2=date_or_none(row.get("capa2_submitted_on"))
        if frozen=="UNPARSEABLE":classification="FROZEN_CAPA2_NOT_DATE"
        elif frozen and app==frozen:classification="APP_MATCHES_FROZEN_CAPA2_NOT_PROOF"
        elif frozen and app is None:classification="FROZEN_CAPA2_APP_MISSING"
        elif frozen and app!=frozen:classification="APP_DIFFERS_FROM_CAPA2"
        elif not frozen and app is None:classification="APP_MISSING_AND_FROZEN_CAPA2_MISSING"
        else:classification="APP_PRESENT_FROZEN_CAPA2_MISSING"
        counts[classification]+=1
        if frozen and cap2==frozen: counts["CAPA2_OWNER_DATE_MATCHES_FROZEN"]+=1
        detail.append({
          "legacy_id":key,"case_id":str(row.get("case_id")),
          "application_id":str(row.get("application_id")) if row.get("application_id") else None,
          "application_row_version":row.get("application_row_version"),
          "frozen_last_header_value":str(source[key].get("Ngày nộp") or ""),
          "frozen_last_header_parsed":frozen,
          "app_submitted_on":app,"capa2_submitted_on":cap2,
          "classification":classification,
          "source_H_dossier_date_in_frozen_snapshot":False,
          "historical_import_causality_proven":False,
          "update_authorized":False})
    gate(len(detail)+counts["CASE_NO_FROZEN_SOURCE"]==len(db_rows),
         "DB_CLASSIFICATION")
    return dict(sorted(counts.items())),detail

SQL="""
SELECT c.legacy_inspection_id, c.id::text AS case_id,
       a.id::text AS application_id,
       a.row_version AS application_row_version,
       a.submitted_on,
       cap2.submitted_on AS capa2_submitted_on
FROM "case" c
LEFT JOIN case_application a ON a.case_id=c.id
LEFT JOIN capa_cycle cap2 ON cap2.case_id=c.id AND cap2.round_no=2
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id
LIMIT 2001
"""

def db_read_only():
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool
    from tools.qualify_db_ktra_live_v175 import db_url
    engine=create_engine(db_url(Path("/etc/gxp/runtime.env")),
        poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="on","READ_ONLY")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()=="gxp_legacy_rehearsal","DB")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()=="gxp_app","ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()=="20261125_0034","REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='60s'")
                result=[dict(x) for x in con.execute(text(SQL)).mappings()]
                gate(len(result)<2001,"ROW_LIMIT")
                return result
            finally:con.rollback()
    finally:engine.dispose()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--live-db",action="store_true")
    a=p.parse_args()
    src,hashes,presence=valid_snapshot(pinned(a.snapshot,SOURCE_SHA))
    counts={};details=[]
    if a.live_db:
        counts,details=classify(src,db_read_only())
    result={
      "schema":SCHEMA,"snapshot_sha256":SOURCE_SHA,
      "supplied_xlsb_sha256":WORKBOOK_SHA,
      "source_workbook_direct_observation":SOURCE_METRICS,
      "repeated_headers":DUPLICATE_PHYSICAL_COLUMNS,
      "frozen_snapshot_hashes_fnv1a32":hashes,
      "frozen_snapshot_presence_counts":presence,
      "frozen_key_is_last_occurrence":True,
      "live_db_queried":a.live_db,"live_rehearsal_summary":counts,
      "private_live_cases":details,
      "frozen_snapshot_includes_true_dossier_H_column":False,
      "live_case_application_incorrect_records_proven":False,
      "historic_import_execution_receipt_proven":False,
      "owner_policy_approved":False,"database_writes":0,
      "write_authorizations":0,"rollback_authorizations":0,
    }
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
        and stat.S_IMODE(folder.stat().st_mode)&0o077==0
        and not a.output.exists() and not a.output.is_symlink(),
        "PRIVATE_OUTPUT")
    fd=os.open(a.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as handle:
        json.dump(result,handle,ensure_ascii=False,sort_keys=True,indent=2)
        handle.flush();os.fsync(handle.fileno())
    print("V207_FROZEN_DUPLICATE_HEADER_AUDIT=PASS")
    print("SOURCE_VALID_IDS=1533 DUPLICATE_HEADER_GROUPS=5")
    print("DOSSIER_H=1020 CAPA1_S=917 CAPA2_V=179")
    print("FROZEN_SUBMISSION_VALUE_RISK_CASES=1030")
    print("LIVE_DB_QUERIED="+str(a.live_db).upper())
    print("LIVE_CATEGORIES="+json.dumps(counts,sort_keys=True))
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 OWNER_APPROVALS=0")

if __name__=="__main__":main()
