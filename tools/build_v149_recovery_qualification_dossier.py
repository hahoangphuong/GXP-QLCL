"""V149 offline recovery qualification dossier from SHA-pinned private V147/V148.

This module has no DB/SQL/network access and no apply, migration, approval,
or state transition API. It builds a review-only evidence checklist.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tools.build_v148_reconciliation_admission_barriers import (
    aggregate, PACK_SHA, FIELDS, OWNERS, KNOWN, NO_ACTION
)

EVIDENCE = (
    "IMMUTABLE_SOURCE_VERSION_AT_ORIGINAL_IMPORT",
    "VBA_OWNER_BINDING_AND_EXACT_SOURCE_ROW",
    "COMPLETE_FIELD_LEVEL_POST_IMPORT_EDIT_TRACE",
    "CURRENT_CASE_SITE_AND_CHILD_IDENTITY",
    "CURRENT_OWNER_ROW_VERSION_AND_VALUE_LOCK",
    "HUMAN_FIELD_SPECIFIC_ADJUDICATION",
    "DURABLE_BACKUP_ROLLBACK_AND_AFTER_STATE_PROOF",
)
PERIOD_EVIDENCE = (
    "ORDERED_VISIT_BOUNDARIES_AND_ORDINAL_PROOF",
    "MULTIVISIT_NO_ENCLOSING_RANGE_PROOF",
)
MISSING_CASE_EVIDENCE = (
    "ORIGINAL_LEGACY_ID_AND_SITE_IDENTITY",
    "AUTHENTICATED_CASE_MISSING_CAUSE",
    "HUMAN_CASE_SITE_DECISION",
)

def require(ok, reason):
    if not ok:
        raise ValueError("BLOCKED=V149_"+reason)

def build(pack, admission, *, pack_hash, admission_hash):
    require(pack_hash==PACK_SHA, "PINNED_PACK_SHA")
    recomputed=aggregate(pack)  # independently checks 1,533 source identities and policy
    require(admission==recomputed, "ADMISSION_AGGREGATES_MISMATCH")
    require(admission.get("input_decision_pack_sha256")==PACK_SHA, "ADMISSION_PACK_LINK")
    require(admission.get("status")=="CLOSED_NO_HISTORICAL_WRITES_AUTHORIZED",
            "ADMISSION_NOT_CLOSED")
    counts=Counter()
    cases=[]
    for row in pack["records"]:
        group=row["cohort"]
        fields={}
        if group=="CASE_MISSING":
            counts["CASE_MISSING"]+=1
            case={"legacy_inspection_id":row["legacy_inspection_id"],
                  "case_id":None,"source_row":None,"cohort":group,
                  "disposition":"MISSING_CASE_SITE_RECONCILIATION",
                  "evidence_status":{k:"NOT_PROVIDED" for k in MISSING_CASE_EVIDENCE},
                  "field_reviews":{},"write_authorized":False}
            cases.append(case)
            continue
        for name in FIELDS:
            item=row["field_decisions"][name]
            disposition=item["disposition"]
            require(disposition in KNOWN, "UNKNOWN_DISPOSITION")
            # No action indicated by the source comparison is not proof that
            # an edited owner or a full Case lifecycle has been qualified.
            if disposition in NO_ACTION:
                counts["NO_ACTION_FIELDS"]+=1
                continue
            evidence=EVIDENCE+(PERIOD_EVIDENCE if name in
                      ("inspection_period","inspection_children") else ())
            fields[name]={
                "owner":OWNERS[name],"source_comparison":item["classification"],
                "disposition":disposition,
                "required_evidence":{k:"NOT_PROVIDED" for k in evidence},
                "current_owner_snapshot":None,
                "source_at_import_witness":None,
                "reviewer_attestation":None,
                "approval_reference":None,
                "proposed_new_value":None,
                "write_authorized":False,
            }
            counts["FIELD_REVIEW_"+name]+=1
            counts["FIELD_REVIEW_"+name+"_"+disposition]+=1
        require("inspection_children" in fields, "MISSING_PERIOD_SEGMENT_BARRIER")
        cases.append({
            "legacy_inspection_id":row["legacy_inspection_id"],
            "case_id":row["case_id"],
            "source_row":row["source_row"],
            "cohort":group,"disposition":"REVIEW_ONLY",
            "field_reviews":fields, "write_authorized":False,
        })
        counts["JOINED_CASE_REVIEW"]+=1
    require(counts["JOINED_CASE_REVIEW"]==1496 and counts["CASE_MISSING"]==37,
            "COHORT_ACCOUNTING")
    require(counts["FIELD_REVIEW_inspection_children"]==1496,
            "MISSING_CHILDREN")
    require(counts["FIELD_REVIEW_assessment_result"]==764,
            "ASSESSMENT_ACCOUNTING")
    require(counts["FIELD_REVIEW_submitted_on"]==1030,
            "SUBMISSION_ACCOUNTING")
    require(counts["FIELD_REVIEW_outcome_result"]==1313,
            "OUTCOME_ACCOUNTING")
    require(counts["FIELD_REVIEW_inspection_period"]==1496,
            "PERIOD_ACCOUNTING")
    return {
        "schema":"gxp-v149-private-recovery-qualification-dossier/v1",
        "input_v147_decision_pack_sha256":pack_hash,
        "input_v148_admission_sha256":admission_hash,
        "source_projection_sha256":pack["source_projection_sha256"],
        "status":"QUALIFICATION_EVIDENCE_NOT_PROVIDED_NO_WRITE",
        "database_writes":0,"historical_writes_authorized":False,
        "approved_cases":0,"approved_fields":0,
        "counts":dict(sorted(counts.items())),
        "independent_gates_required":list(EVIDENCE),
        "limitations":{
            "original_import_source_version_proven":False,
            "post_import_field_level_history_complete":False,
            "authoritative_case_site_recovery_proven":False,
            "durable_rollback_available_and_tested":False,
            "source_equality_is_a_write_authorization":False,
            "absence_of_audit_event_proves_no_edits":False,
            "scalar_parity_proves_ordered_visit_parity":False,
        },
        "cases":cases,
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-v147-pack",type=Path,required=True)
    p.add_argument("--private-v148-admission",type=Path,required=True)
    p.add_argument("--private-output",type=Path,required=True)
    args=p.parse_args()
    raw_pack=args.private_v147_pack.read_bytes()
    pack_hash=sha256(raw_pack).hexdigest()
    require(pack_hash==PACK_SHA, "PACK_BYTES")
    raw_admission=args.private_v148_admission.read_bytes()
    admission_hash=sha256(raw_admission).hexdigest()
    dossier=build(json.loads(raw_pack),json.loads(raw_admission),
                  pack_hash=pack_hash,admission_hash=admission_hash)
    dest=args.private_output
    require(dest.parent.is_dir() and dest.parent.stat().st_mode & 0o077==0
            and not dest.exists() and not dest.is_symlink(),
            "PRIVATE_EXCLUSIVE_DESTINATION")
    with dest.open("x",encoding="utf-8") as f:
        json.dump(dossier,f,ensure_ascii=False,indent=2,sort_keys=True)
    dest.chmod(0o600)
    # Print only aggregate counts, hashes, and fixed nonauthorization flags.
    print(json.dumps({k:dossier[k] for k in (
        "schema","status","database_writes","historical_writes_authorized",
        "approved_cases","approved_fields","counts",
        "input_v147_decision_pack_sha256","input_v148_admission_sha256")},
        ensure_ascii=False,sort_keys=True,indent=2))
    print("PRIVATE_DOSSIER_SHA256="+sha256(dest.read_bytes()).hexdigest())
    return 0

if __name__=="__main__":
    raise SystemExit(main())
