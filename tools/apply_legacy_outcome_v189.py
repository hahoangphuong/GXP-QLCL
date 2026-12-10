"""V189: SHA-pinned, transactional and reversible rehearsal Outcome restoration.

Invocation only with an exact V188 qualified private packet and V185 source.
No production database, no unapproved existing-value replacement, no Batch 4.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.qualify_db_ktra_live_v175 import db_url
from tools.audit_legacy_post_recovery_v187 import (
    SOURCE_SHA, MANIFEST_SHA, REQUEST, AUDIT, audit, pinned
)
from tools.qualify_legacy_outcome_recovery_v188 import classify, SCHEMA

V188_SHA = "4b5cd92a9dbad2757ac7f4192c9d994328cc0d71b9d7e31917532e850a7729b9"
V188_REPORT = "v188a-outcome-preflight-20261210T101955Z-1799574.json"
ALLOWED_DATABASE = "gxp_legacy_rehearsal"
REVISION = "20261125_0034"

LOCKED_SQL = """
SELECT c.legacy_inspection_id, c.id::text case_id, s.legacy_site_id,
a.id::text assessment_id, a.row_version assessment_version, a.assessment_result,
o.id::text outcome_id, o.row_version outcome_version, o.outcome_result,
o.final_evaluation
FROM "case" c
JOIN site s ON s.id=c.site_id
JOIN case_assessment a ON a.case_id=c.id
JOIN inspection_outcome o ON o.case_id=c.id
WHERE c.legacy_inspection_id IS NOT NULL
ORDER BY c.legacy_inspection_id LIMIT 20001
FOR UPDATE OF c,s,a,o
"""
POST_SQL = LOCKED_SQL.replace("FOR UPDATE OF c,s,a,o", "")
UPDATE_SQL = """
UPDATE inspection_outcome
SET outcome_result=:new_value, row_version=row_version+1, updated_at=now()
WHERE id=CAST(:outcome_id AS uuid)
AND case_id=CAST(:case_id AS uuid)
AND row_version=:old_version
AND (
    (:old_value IS NULL AND outcome_result IS NULL)
    OR (:old_value='-' AND outcome_result='-')
)
RETURNING id::text
"""
AUDIT_SQL = """
INSERT INTO audit_event (id,actor_type,actor_user_id,action,entity_type,entity_id,
request_id,reason,changed_fields_json,old_values_json,new_values_json,
payload_redacted,created_at,updated_at)
VALUES (CAST(:id AS uuid), CAST('MIGRATION' AS audit_actor_type),NULL,
:action,:entity_type,:entity_id,:request_id,:reason,:fields,:old,:new,:redacted,
now(),now())
"""

def gate(ok, code):
    if not ok:
        raise RuntimeError("BLOCKED=V189_" + code)

def check_packet(packet):
    gate(isinstance(packet,dict) and packet.get("schema")==SCHEMA,"SCHEMA")
    gate(packet.get("source_sha256")==SOURCE_SHA
         and packet.get("v185_manifest_sha256")==MANIFEST_SHA
         and packet.get("v186_request_id")==REQUEST,"SOURCE_PROVENANCE")
    gate(packet.get("v187_verified_assessment")==764
         and packet.get("v187_verified_audit")==764
         and packet.get("database_writes")==0
         and packet.get("write_authorized") is False
         and packet.get("restore_drill_qualified") is False,
         "PACKET_GATES")
    gate(packet.get("eligible_by_evidence")==633
         and packet.get("held_for_review")==561,"COUNTS")
    rows=packet.get("candidate_rows")
    holds=packet.get("hold_rows")
    gate(isinstance(rows,list) and len(rows)==633
         and isinstance(holds,list) and len(holds)==561,"ROW_COUNT")
    seen=set()
    for row in rows:
        gate(isinstance(row,dict),"ROW_SHAPE")
        gate(all(key in row for key in
             ("legacy_id","case_id","outcome_id","outcome_version",
              "old_value","new_value","source_literal","source_category")),
             "ROW_FIELDS")
        gate(type(row["legacy_id"]) is int and row["legacy_id"] not in seen,
             "ROW_ID")
        seen.add(row["legacy_id"])
        gate(type(row["outcome_version"]) is int and row["outcome_version"]>=1,
             "ROW_VERSION")
        gate(row["old_value"] is None or row["old_value"]=="-","ROW_OLD")
        gate(isinstance(row["new_value"],str) and bool(row["new_value"]),
             "ROW_NEW")
        if row["source_category"]=="GRADE":
            gate(row["new_value"] in ("A","B","C","D"),"GRADE")
        else:
            gate(row["source_category"] in ("DAT","KH_DAT")
                 and row["new_value"]==row["source_literal"],"TEXT")
    return rows

def check_post(before, after, packet):
    gate(len(before)==len(after)==1496,"POST_COUNT")
    old={r["legacy_inspection_id"]:r for r in before}
    new={r["legacy_inspection_id"]:r for r in after}
    gate(len(old)==len(new)==1496 and set(old)==set(new),"POST_KEYS")
    candidates={r["legacy_id"]:r for r in packet["candidate_rows"]}
    for key, b in old.items():
        a=new[key]
        for field in ("case_id","legacy_site_id","assessment_id",
                      "assessment_version","assessment_result","outcome_id",
                      "final_evaluation"):
            gate(a[field]==b[field],"PROTECTED_"+field.upper())
        if key in candidates:
            z=candidates[key]
            gate(a["outcome_result"]==z["new_value"]
                 and a["outcome_version"]==b["outcome_version"]+1,
                 "POST_UPDATED")
        else:
            gate(a["outcome_result"]==b["outcome_result"]
                 and a["outcome_version"]==b["outcome_version"],
                 "POST_UNMODIFIED")
    return True

def run(snapshot, v185, v188, database, mode):
    gate(mode in ("rollback","commit"),"MODE")
    gate(database==ALLOWED_DATABASE or database.startswith("gxp_v189_drill_"),
         "DATABASE_ALLOWLIST")
    check_packet(v188)
    engine=create_engine(db_url(Path("/etc/gxp/runtime.env")).set(database=database),
       poolclass=NullPool,connect_args={"connect_timeout":8})
    try:
        with engine.connect() as con:
            con.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            try:
                gate(con.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="off",
                     "READ_WRITE")
                gate(con.exec_driver_sql("SELECT current_database()").scalar_one()==database,
                     "DATABASE")
                gate(con.exec_driver_sql("SELECT current_user").scalar_one()=="gxp_app",
                     "ROLE")
                gate(con.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                     ==REVISION,"REVISION")
                con.exec_driver_sql("SET LOCAL statement_timeout='180s'")
                con.exec_driver_sql("SET LOCAL lock_timeout='8s'")
                con.exec_driver_sql("SELECT pg_advisory_xact_lock(189,633)")
                before=[dict(r) for r in con.execute(text(LOCKED_SQL)).mappings()]
                events=[dict(r) for r in con.execute(text(AUDIT),{"req":REQUEST}).mappings()]
                proof=audit(snapshot,v185,before,events)
                derived=classify(proof,snapshot)
                gate(derived==v188,"EVIDENCE_DRIFT")
                items=check_packet(v188)
                lookup={x["legacy_inspection_id"]:x for x in before}
                gate(len(lookup)==1496,"OWNER_DUPLICATE")
                request_id="v189-"+uuid4().hex
                for z in items:
                    b=lookup[z["legacy_id"]]
                    gate(b["case_id"]==z["case_id"]
                         and b["outcome_id"]==z["outcome_id"]
                         and b["outcome_version"]==z["outcome_version"]
                         and b["outcome_result"]==z["old_value"],
                         "ROW_DRIFT")
                    updated=con.execute(text(UPDATE_SQL),{
                        "new_value":z["new_value"],"outcome_id":z["outcome_id"],
                        "case_id":z["case_id"],"old_version":z["outcome_version"],
                        "old_value":z["old_value"]}).scalar_one_or_none()
                    gate(updated==z["outcome_id"],"UPDATE_RACE")
                    con.execute(text(AUDIT_SQL),{
                        "id":str(uuid4()),"action":"legacy.outcome_restore",
                        "entity_type":"InspectionOutcome",
                        "entity_id":z["outcome_id"],"request_id":request_id,
                        "reason":"V188 SHA-pinned source and protected post-V186 owner recovery",
                        "fields":json.dumps(["outcome_result"]),
                        "old":json.dumps({"outcome_result":z["old_value"]},ensure_ascii=False),
                        "new":json.dumps({"outcome_result":z["new_value"]},ensure_ascii=False),
                        "redacted":json.dumps({"legacy_id":z["legacy_id"],
                                              "v188_manifest_sha256":V188_SHA})
                    })
                after=[dict(r) for r in con.execute(text(POST_SQL)).mappings()]
                check_post(before,after,v188)
                audit_count=con.execute(text(
                    "SELECT count(*) FROM audit_event WHERE request_id=:req "
                    "AND action='legacy.outcome_restore'"),{"req":request_id}).scalar_one()
                gate(audit_count==633,"AUDIT_COUNT")
                if mode=="rollback":
                    con.rollback()
                    print("V189_ROLLBACK_DRILL=PASS UPDATED=633 AUDIT=633 ROLLED_BACK=TRUE")
                    return
                con.commit()
                with engine.connect() as verifier:
                    verifier.exec_driver_sql(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    try:
                        persisted=[dict(r) for r in verifier.execute(text(POST_SQL)).mappings()]
                        check_post(before,persisted,v188)
                        count=verifier.execute(text(
                            "SELECT count(*) FROM audit_event WHERE request_id=:req "
                            "AND action='legacy.outcome_restore'"),
                            {"req":request_id}).scalar_one()
                        gate(count==633,"PERSISTED_AUDIT")
                    finally: verifier.rollback()
                print("V189_COMMIT=PASS UPDATED=633 AUDIT=633 REQUEST_ID="+request_id)
            except Exception:
                con.rollback()
                raise
    finally:
        engine.dispose()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--v185",type=Path,required=True)
    p.add_argument("--v188",type=Path,required=True)
    p.add_argument("--database",required=True)
    p.add_argument("--mode",choices=["rollback","commit"],required=True)
    args=p.parse_args()
    source=pinned(args.snapshot,SOURCE_SHA)
    old=pinned(args.v185,MANIFEST_SHA)
    packet=pinned(args.v188,V188_SHA)
    run(source,old,packet,args.database,args.mode)

if __name__=="__main__": main()
