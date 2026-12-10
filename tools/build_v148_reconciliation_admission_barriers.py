"""V148: audited, aggregate-only admission barriers for a private V147 decision pack.

Never connects to a DB, writes a Case, unlocks a decision or prints row-level
source data. The manifest is a barrier report, not a migration plan.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

PACK_SHA = "50332eb084ce80195ba0471edb85a14fb452727dd453135d053176e02db019ab"
SOURCE_SHA = "3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f"
EXPECTED_COHORTS = {"P390":390,"P199":199,"P197":197,"P128":128,"OTHER":582}
FIELDS = ("submitted_on","dossier_code","assessed_on","assessment_result",
          "outcome_result","inspection_period","inspection_children")
OWNERS = {
    "submitted_on":"case_application",
    "dossier_code":"case_application",
    "assessed_on":"case_assessment",
    "assessment_result":"case_assessment",
    "outcome_result":"inspection_outcome",
    "inspection_period":"inspection_outcome",
    "inspection_children":"inspection_period_segment",
}
PROTECTED = {"PRESERVE_CURRENT_PENDING_PROVENANCE"}
SOURCE_REVIEW = {"SOURCE_PRESENT_TARGET_MISSING_REVIEW",
                 "SOURCE_AMBIGUOUS_REVIEW", "PERIOD_CONFLICT_REVIEW",
                 "ORDERED_SEGMENTS_ABSENT_REVIEW",
                 "SINGLE_VISIT_SCALARS_COMPATIBLE_CHILDREN_ABSENT",
                 "MULTIVISIT_EMPTY_SCALARS_CHILDREN_ABSENT"}
NO_ACTION = {"SOURCE_TARGET_PARITY_OBSERVED","SOURCE_TARGET_BOTH_EMPTY"}
KNOWN = PROTECTED | SOURCE_REVIEW | NO_ACTION
REQUIRED_GATES = (
    "IMMUTABLE_SOURCE_AT_IMPORT_VERIFIED",
    "ORIGINAL_VBA_FIELD_OWNER_BINDING_VERIFIED",
    "POST_IMPORT_FIELD_EDIT_HISTORY_COMPLETE",
    "CURRENT_OWNER_VERSION_AND_SITE_REVALIDATED",
    "HUMAN_FIELD_ADJUDICATION_SIGNED",
    "TRANSACTIONAL_ROLLBACK_AND_AFTER_STATE_PROVEN",
)

def require(value,reason):
    if not value:
        raise ValueError("BLOCKED=V148_"+reason)

def aggregate(pack):
    require(isinstance(pack,dict) and
            pack.get("schema")=="gxp-v145-private-reconciliation-decision-pack/v1",
            "SCHEMA")
    require(pack.get("source_projection_sha256")==SOURCE_SHA, "SOURCE")
    policies=pack.get("policies")
    require(isinstance(policies,dict) and
            policies.get("database_writes")==0 and
            policies.get("historical_writes_authorized") is False and
            policies.get("approval_authorized") is False and
            policies.get("automatic_repair_eligible")==0 and
            policies.get("field_level_provenance_proven") is False,
            "POLICY")
    summary=pack.get("summary")
    require(isinstance(summary,dict) and
            summary.get("source_ids")==1533 and
            summary.get("matched_cases")==1496 and
            summary.get("missing_cases")==37 and
            summary.get("scalar_compatibility_without_ordered_children")==275 and
            summary.get("verified_complete_visit_parity_cases")==0 and
            summary.get("cohorts")==EXPECTED_COHORTS, "POPULATION")
    rows=pack.get("records")
    require(isinstance(rows,list) and len(rows)==1533, "RECORDS")
    ids=set()
    case_ids=set()
    group_counts=Counter()
    field_counts=Counter()
    category_by_cohort=Counter()
    owner_counts=Counter()
    blocker_case_counts=Counter()
    for row in rows:
        require(isinstance(row,dict),"ROW_TYPE")
        legacy_id=row.get("legacy_inspection_id")
        require(type(legacy_id) is int and legacy_id>0 and legacy_id not in ids, "LEGACY_IDENTITY")
        ids.add(legacy_id)
        require(row.get("approved_for_write") is False and
                row.get("eligible_for_automatic_repair") is False and
                row.get("approval") is None, "ROW_AUTHORIZATION")
        group=row.get("cohort")
        decisions=row.get("field_decisions")
        if group=="CASE_MISSING":
            require(row.get("case_id") is None and decisions=={},"MISSING_CASE_SCOPE")
            group_counts[group]+=1
            continue
        require(group in EXPECTED_COHORTS and
                isinstance(row.get("case_id"),str) and row["case_id"] and
                row["case_id"] not in case_ids and
                isinstance(decisions,dict) and set(decisions)==set(FIELDS),
                "JOIN_IDENTITY")
        case_ids.add(row["case_id"])
        group_counts[group]+=1
        blockers=set()
        for field in FIELDS:
            d=decisions[field]
            require(isinstance(d,dict),"FIELD_DECISION")
            disposition=d.get("disposition")
            require(disposition in KNOWN and
                    d.get("authorized") is False and
                    d.get("human_adjudication") is None and
                    d.get("original_source_row_verified_at_import") is False and
                    d.get("post_import_field_history_complete") is False and
                    d.get("current_owner_version_locked") is False,
                    "FIELD_AUTHORIZATION")
            field_counts[field+":"+disposition]+=1
            category_by_cohort[group+"|"+field+":"+disposition]+=1
            if disposition in PROTECTED:
                blockers.add("PROTECT_CURRENT_VALUES")
                owner_counts[OWNERS[field]+":PROTECT_CURRENT_VALUES"]+=1
            if disposition in SOURCE_REVIEW:
                blockers.add("SOURCE_OR_OWNER_REVIEW")
                owner_counts[OWNERS[field]+":SOURCE_OR_OWNER_REVIEW"]+=1
        require(decisions["inspection_children"]["disposition"]==
                "ORDERED_SEGMENTS_ABSENT_REVIEW","SEGMENT_PROTECTION")
        for blocker in blockers:
            blocker_case_counts[blocker]+=1
    require(group_counts["CASE_MISSING"]==37 and
            all(group_counts[x]==v for x,v in EXPECTED_COHORTS.items()),
            "COHORT_CARDINALITY")
    require(sum(v for k,v in field_counts.items() if k.startswith("inspection_children:"))==1496,
            "VISIT_CARDINALITY")
    require(field_counts["inspection_period:SINGLE_VISIT_SCALARS_COMPATIBLE_CHILDREN_ABSENT"]==269 and
            field_counts["inspection_period:MULTIVISIT_EMPTY_SCALARS_CHILDREN_ABSENT"]==6,
            "SCALAR_COMPATIBILITY")
    require(summary.get("field_dispositions")==dict(field_counts), "DECISION_ACCOUNTING")
    return {
        "schema":"gxp-v148-private-admission-barriers/v1",
        "input_decision_pack_sha256":PACK_SHA,
        "source_projection_sha256":SOURCE_SHA,
        "status":"CLOSED_NO_HISTORICAL_WRITES_AUTHORIZED",
        "case_totals":{"source":1533,"matched":1496,"missing":37,
                       "approved_for_repair":0,"verified_complete_visit_parity":0},
        "cohorts":dict(sorted(group_counts.items())),
        "owner_dispositions":dict(sorted(owner_counts.items())),
        "case_blocker_counts":dict(sorted(blocker_case_counts.items())),
        "required_independent_evidence":list(REQUIRED_GATES),
        "interpretation":{
            "missing_audit_event_proves_no_field_edit":False,
            "matching_scalar_proves_visits_complete":False,
            "final_evaluation_is_authoritative_grade":False,
            "source_version_at_historical_import_proven":False,
            "automatic_correction_authorized":False,
            "approval_would_be_sufficient_without_new_review":False,
        },
        "database_writes":0,
    }

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private-pack",type=Path,required=True)
    ap.add_argument("--private-output",type=Path,required=True)
    args=ap.parse_args()
    raw=args.private_pack.read_bytes()
    require(sha256(raw).hexdigest()==PACK_SHA, "PACK_SHA")
    report=aggregate(json.loads(raw))
    out=args.private_output
    require(out.parent.is_dir() and
            not out.exists() and not out.is_symlink() and
            out.parent.stat().st_mode & 0o077==0, "PRIVATE_OUTPUT")
    with out.open("x",encoding="utf-8") as handle:
        json.dump(report,handle,ensure_ascii=False,indent=2,sort_keys=True)
    out.chmod(0o600)
    print(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
