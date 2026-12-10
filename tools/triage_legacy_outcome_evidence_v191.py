"""V191: read-only audit-history and owner-evidence triage of 561 protected Outcomes.

Do not infer import-time provenance from present-day values or historical event
existence. Never apply updates. Output case-level evidence only in private 0600 JSON.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.audit_legacy_post_recovery_v187 import (
    SOURCE_SHA, MANIFEST_SHA, SQL, AUDIT, pinned, REQUEST as V186
)
from tools.audit_legacy_post_outcome_v190 import (
    V187_SHA, V188_SHA, V189_REQUEST, inspect as inspect_v190
)
from tools.qualify_db_ktra_live_v175 import db_url
from tools.qualify_db_ktra_grade_owner_v173 import norm
from backend.app.domain.inspection_grade import normalize_legacy_inspection_grade

V190_SHA = "e557f05ffeb776e2fbe253d1ee5b9fb9894d4677243d916117c9af1504a5e6c5"
SCHEMA = "gxp-v191-protected-outcome-evidence/read-only/v1"
HIST_SQL = """
SELECT id::text AS id, entity_id, entity_type, action, actor_type::text AS actor_type,
       created_at, changed_fields_json, old_values_json, new_values_json, reason
FROM audit_event
WHERE entity_id = ANY(CAST(:ids AS text[]))
  AND entity_type IN ('InspectionOutcome','inspection_outcome')
  AND action != 'legacy.outcome_restore'
ORDER BY entity_id, created_at, id
LIMIT 20001
"""

def gate(condition, code):
    if not condition:
        raise RuntimeError("BLOCKED=V191_"+code)

def audit_field_change(event):
    raw=event.get("changed_fields_json")
    if raw is None:
        return False
    try:
        fields=json.loads(raw)
    except (TypeError, ValueError):
        return False
    return ("outcome_result" in fields) if isinstance(fields,(list,dict)) else False

def json_field(event, field, key):
    raw=event.get(field)
    if raw is None:
        return False, None
    try:
        data=json.loads(raw)
    except (TypeError, ValueError):
        return False, None
    if isinstance(data,dict) and key in data:
        return True,data[key]
    return False,None

def evidence(source,v185,v187,v188,v190,live,events186,events189,history):
    gate(isinstance(v190,dict) and v190.get("schema")=="gxp-v190-post-v189/read-only/v1"
         and v190.get("database_writes")==0
         and v190.get("request_v186")==V186
         and v190.get("request_v189")==V189_REQUEST,"V190")
    fresh=inspect_v190(source,v185,v187,v188,live,events186,events189)
    gate(fresh==v190,"POST_V189_DRIFT")
    holds=fresh["held_rows"]
    gate(len(holds)==561,"HOLD_COUNT")
    live_by_id={r["legacy_inspection_id"]:r for r in live}
    gate(len(live_by_id)==1496,"LIVE_INDEX")
    hold_by_owner={r["outcome_id"]:r for r in holds}
    gate(len(hold_by_owner)==561,"HOLD_OWNER_UNIQUE")
    gate(isinstance(history,list) and len(history)<20001,"HISTORY_LIMIT")
    events=defaultdict(list)
    event_ids=set()
    for h in history:
        gate(isinstance(h,dict) and h.get("entity_id") in hold_by_owner,"HISTORY_OWNER")
        gate(h["id"] not in event_ids,"HISTORY_DUPLICATE")
        event_ids.add(h["id"])
        events[h["entity_id"]].append(h)
    groups=Counter(); facets=Counter(); out=[]
    for row in holds:
        legacy_id=row["legacy_id"]
        current=live_by_id[legacy_id]
        gate(current["outcome_id"]==row["outcome_id"]
             and current["outcome_result"]==row["current_outcome"]
             and current["outcome_version"]==row["outcome_version"],"HOLD_DRIFT")
        source_grade=row["source_grade"]
        grade_norm=normalize_legacy_inspection_grade(source_grade)
        assessment=norm(current["assessment_result"])
        live_value=norm(current["outcome_result"])
        copied=(assessment is not None and assessment==live_value
                and norm(source_grade)!=live_value)
        historical=events.get(row["outcome_id"],[])
        field_events=[e for e in historical if audit_field_change(e)]
        source_in_audit=False
        current_in_audit=False
        changes=[]
        for evt in field_events:
            was,old=json_field(evt,"old_values_json","outcome_result")
            is_new,new=json_field(evt,"new_values_json","outcome_result")
            if is_new and new==current["outcome_result"]:
                current_in_audit=True
            if (is_new and new in (source_grade,grade_norm)) or (
                  was and old in (source_grade,grade_norm)):
                source_in_audit=True
            changes.append({"id":evt["id"],"actor_type":evt["actor_type"],
                "action":evt["action"],"created_at":evt["created_at"].isoformat()
                      if evt["created_at"] is not None else None,
                "old_present":was,"old_value":old,
                "new_present":is_new,"new_value":new})
        if field_events:
            evidence_class="AUDITED_OUTCOME_CHANGE"
        elif historical:
            evidence_class="OTHER_AUDIT_EVENTS_ONLY"
        else:
            evidence_class="NO_OUTCOME_AUDIT_HISTORY"
        group=(row["review_category"],row["review_shape"],evidence_class)
        groups[group]+=1
        facets["CURRENT_EQUALS_ASSESSMENT" if copied else
               "CURRENT_NOT_ASSESSMENT_COPY"]+=1
        facets["CURRENT_HAS_AUDIT_EVENT" if current_in_audit else
               "CURRENT_NOT_ATTESTED_BY_AUDIT"]+=1
        facets["SOURCE_APPEARS_IN_AUDIT" if source_in_audit else
               "SOURCE_NOT_IN_AUDIT"]+=1
        facets["HAS_EXPLICIT_OUTCOME_EVENT" if field_events else
               "NO_EXPLICIT_OUTCOME_EVENT"]+=1
        out.append({"legacy_id":legacy_id,"case_id":row["case_id"],
           "outcome_id":row["outcome_id"],"outcome_version":row["outcome_version"],
           "source_grade":source_grade,"normalized_grade":grade_norm,
           "source_assessment":row["source_assessment"],
           "current_assessment":current["assessment_result"],
           "current_outcome":row["current_outcome"],
           "source_final":row["source_final"],
           "category":row["review_category"],"shape":row["review_shape"],
           "evidence_class":evidence_class,
           "matches_assessment_copy_signature":copied,
           "historical_event_count":len(historical),
           "field_event_count":len(field_events),
           "audit_attests_current":current_in_audit,
           "source_value_seen_in_audit":source_in_audit,
           "field_history":changes,
           "recovery_authorized":False})
    gate(len(out)==561 and sum(groups.values())==561,"COVERAGE")
    return {
      "schema":SCHEMA,"source_sha256":SOURCE_SHA,"v190_report_sha256":V190_SHA,
      "database":"gxp_legacy_rehearsal",
      "revision":"20261125_0034",
      "v186_request_id":V186,"v189_request_id":V189_REQUEST,
      "source_at_original_import_proven":False,
      "source_attestation_is_independent_of_current_owner":False,
      "historical_event_presence_is_not_write_authorization":True,
      "records_reviewed":561,"outcome_recovery_authorized":0,
      "evidence_groups":[{"category":k[0],"shape":k[1],"evidence":k[2],"count":v}
           for k,v in sorted(groups.items())],
      "facets":dict(sorted(facets.items())),
      "rows":sorted(out,key=lambda r:r["legacy_id"]),
      "database_writes":0
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot","v185","v187","v188","v190","output"):
        p.add_argument("--"+name,required=True,type=Path)
    args=p.parse_args()
    source=pinned(args.snapshot,SOURCE_SHA)
    v185=pinned(args.v185,MANIFEST_SHA)
    v187=pinned(args.v187,V187_SHA)
    v188=pinned(args.v188,V188_SHA)
    v190=pinned(args.v190,V190_SHA)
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
                live=[dict(r) for r in con.execute(text(SQL)).mappings()]
                a186=[dict(r) for r in con.execute(text(AUDIT),{"req":V186}).mappings()]
                a189=[dict(r) for r in con.execute(text(AUDIT),
                         {"req":V189_REQUEST}).mappings()]
                # Derive hold identifiers only from the previously SHA-pinned V190.
                ids=[r["outcome_id"] for r in v190["held_rows"]]
                gate(len(ids)==561 and len(set(ids))==561,"HOLD_IDS")
                history=[dict(r) for r in con.execute(text(HIST_SQL),{"ids":ids}).mappings()]
                result=evidence(source,v185,v187,v188,v190,live,a186,a189,history)
            finally:
                con.rollback()
    finally:
        eng.dispose()
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
         and stat.S_IMODE(folder.stat().st_mode)&0o077==0,"PRIVATE_DIR")
    gate(not args.output.exists() and not args.output.is_symlink(),"OUTPUT_EXISTS")
    fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V191_PROTECTED_OUTCOME_EVIDENCE=PASS")
    print("PROTECTED_REVIEW=561")
    print("EVIDENCE_GROUPS="+json.dumps(result["evidence_groups"],ensure_ascii=False))
    print("FACETS="+json.dumps(result["facets"],ensure_ascii=False))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 RECOVERY_AUTHORIZED=0")

if __name__=="__main__":
    main()
