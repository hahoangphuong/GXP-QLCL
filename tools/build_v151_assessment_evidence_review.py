"""V151 private source-evidence review packets for exactly 764 missing assessments.

AssessmentResult cannot be recovered from InspectionOutcome automatically.
This only drafts per-case evidence requirements. No DB connection, value
assignment, approvals, or write path exists in this module.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

V149_SHA = "767057ad79e634d92b21429475b9364d5e619331f1ab7494614bd9f536f000e8"
V147_SHA = "50332eb084ce80195ba0471edb85a14fb452727dd453135d053176e02db019ab"
V148_SHA = "d89bd841916e57ba4bde0fce67ec45e8d9ce078ec1811561b9d19a9f128e5706"
SOURCE_SHA = "3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f"
REQUIRED_WITNESSES = (
    "SOURCE_ROW_AND_WORKBOOK_VERSION_AT_ORIGINAL_IMPORT",
    "VBA_FIELD_MAPPING_AS_EXECUTED_ON_2026_09_09",
    "SIGNED_OR_ORIGIN_AUTHENTICATED_ASSESSMENT_SOURCE",
    "CASE_SITE_AND_ASSESSMENT_OWNER_JOIN",
    "ASSESSMENT_OWNER_POST_IMPORT_CHANGE_TRACE",
    "OUTCOME_OWNER_POST_IMPORT_CHANGE_TRACE",
    "CURRENT_ASSESSMENT_OWNER_VERSION_AND_VALUE",
    "CURRENT_OUTCOME_OWNER_VERSION_AND_VALUE",
    "REVIEWER_INDEPENDENT_ADJUDICATION",
    "BACKUP_ROLLBACK_AND_POST_RECOVERY_QA",
)
CROSS_OWNER_CLASSIFICATION = {
    "PRESERVE_CURRENT_PENDING_PROVENANCE":"OUTCOME_CURRENT_VALUE_PROTECTED",
    "SOURCE_PRESENT_TARGET_MISSING_REVIEW":"OUTCOME_TARGET_MISSING",
    "SOURCE_TARGET_PARITY_OBSERVED":"OUTCOME_SOURCE_TARGET_AGREE",
    "SOURCE_TARGET_BOTH_EMPTY":"OUTCOME_SOURCE_TARGET_BOTH_EMPTY",
}
EXPECTED_COHORTS = {"P390":390,"P199":199,"P197":197,"P128":128,"OTHER":582}
FIELDS = {"submitted_on","dossier_code","assessed_on","assessment_result",
          "outcome_result","inspection_period","inspection_children"}

def guard(ok, reason):
    if not ok:
        raise ValueError("BLOCKED=V151_"+reason)

def build(dossier, *, v149_digest):
    guard(v149_digest==V149_SHA,"V149_SHA")
    guard(isinstance(dossier,dict) and
          dossier.get("schema")=="gxp-v149-private-recovery-qualification-dossier/v1",
          "V149_SCHEMA")
    guard(dossier.get("input_v147_decision_pack_sha256")==V147_SHA and
          dossier.get("input_v148_admission_sha256")==V148_SHA and
          dossier.get("source_projection_sha256")==SOURCE_SHA,
          "UPSTREAM_SHA_CHAIN")
    guard(dossier.get("status")=="QUALIFICATION_EVIDENCE_NOT_PROVIDED_NO_WRITE"
          and dossier.get("historical_writes_authorized") is False
          and dossier.get("database_writes")==0
          and dossier.get("approved_cases")==0
          and dossier.get("approved_fields")==0, "NO_WRITE_POLICY")
    counts=dossier.get("counts")
    guard(isinstance(counts,dict) and
          counts.get("JOINED_CASE_REVIEW")==1496 and
          counts.get("CASE_MISSING")==37 and
          counts.get("FIELD_REVIEW_assessment_result")==764 and
          counts.get("FIELD_REVIEW_inspection_children")==1496,
          "UPSTREAM_COUNTS")
    cases=dossier.get("cases")
    guard(isinstance(cases,list) and len(cases)==1533, "RECORD_COUNT")
    ids=set()
    case_ids=set()
    cases_by_cohort=Counter()
    packet_by_cohort=Counter()
    cross_owner=Counter()
    packets=[]
    full_joined=0
    missing=0
    for record in cases:
        guard(isinstance(record,dict), "RECORD_TYPE")
        legacy=record.get("legacy_inspection_id")
        guard(type(legacy) is int and legacy>0 and legacy not in ids,"LEGACY_ID")
        ids.add(legacy)
        guard(record.get("write_authorized") is False, "CASE_WRITE")
        cohort=record.get("cohort")
        if cohort=="CASE_MISSING":
            missing+=1
            guard(record.get("case_id") is None and record.get("field_reviews")=={}
                  and record.get("disposition")=="MISSING_CASE_SITE_RECONCILIATION",
                  "MISSING_CASE")
            continue
        guard(cohort in EXPECTED_COHORTS and
              isinstance(record.get("case_id"),str) and record["case_id"]
              and record["case_id"] not in case_ids and
              type(record.get("source_row")) is int and record["source_row"]>0
              and record.get("disposition")=="REVIEW_ONLY", "JOIN_IDENTITY")
        case_ids.add(record["case_id"])
        full_joined+=1
        cases_by_cohort[cohort]+=1
        fields=record.get("field_reviews")
        guard(isinstance(fields,dict) and set(fields).issubset(FIELDS)
              and "inspection_children" in fields, "FIELD_SET")
        for field, review in fields.items():
            guard(isinstance(review,dict) and
                  review.get("write_authorized") is False and
                  review.get("proposed_new_value") is None and
                  review.get("reviewer_attestation") is None and
                  review.get("approval_reference") is None and
                  review.get("current_owner_snapshot") is None and
                  review.get("source_at_import_witness") is None and
                  isinstance(review.get("required_evidence"),dict)
                  and all(v=="NOT_PROVIDED" for v in review["required_evidence"].values()),
                  "UNEXPECTED_FIELD_EVIDENCE")
        assessment=fields.get("assessment_result")
        if assessment is None:
            continue
        guard(assessment.get("owner")=="case_assessment"
              and assessment.get("source_comparison")==
                  "SOURCE_PRESENT_CANONICAL_MISSING"
              and assessment.get("disposition")==
                  "SOURCE_PRESENT_TARGET_MISSING_REVIEW", "ASSESSMENT_SCOPE")
        guard(set(assessment["required_evidence"])>={
              "IMMUTABLE_SOURCE_VERSION_AT_ORIGINAL_IMPORT",
              "COMPLETE_FIELD_LEVEL_POST_IMPORT_EDIT_TRACE",
              "HUMAN_FIELD_SPECIFIC_ADJUDICATION"}, "ASSESSMENT_EVIDENCE_GATES")
        outcome=fields.get("outcome_result")
        if outcome is None:
            outcome_class="OUTCOME_NO_ACTION_CURRENT_EQUIVALENCE_UNPROVEN"
        else:
            guard(outcome.get("owner")=="inspection_outcome"
                  and outcome.get("disposition") in CROSS_OWNER_CLASSIFICATION,
                  "OUTCOME_SCOPE")
            outcome_class=CROSS_OWNER_CLASSIFICATION[outcome["disposition"]]
        packet={
            "legacy_inspection_id":legacy,
            "case_id":record["case_id"],
            "source_row":record["source_row"],
            "cohort":cohort,
            "field_to_review":"assessment_result",
            "target_owner":"case_assessment",
            "historical_candidate_holder":"inspection_outcome",
            "cross_owner_observation":outcome_class,
            "assessment_source_comparison":assessment["source_comparison"],
            "evidence_required":{key:"NOT_PROVIDED" for key in REQUIRED_WITNESSES},
            "original_assessment_document_reference":None,
            "source_at_import_hash":None,
            "original_import_execution_receipt":None,
            "complete_field_history_reference":None,
            "current_assessment_owner_lock":None,
            "current_outcome_owner_lock":None,
            "independent_reviewer_reference":None,
            "proposed_replacement_value":None,
            "approval_reference":None,
            "classification":"B_IMPORTER_PATTERN_ONLY_UNPROVEN",
            "write_authorized":False,
        }
        packets.append(packet)
        packet_by_cohort[cohort]+=1
        cross_owner[outcome_class]+=1
    guard(full_joined==1496 and missing==37, "POPULATION")
    guard(dict(cases_by_cohort)==EXPECTED_COHORTS,"COHORTS")
    guard(len(packets)==764,"ASSESSMENT_PACKETS")
    guard(sum(packet_by_cohort.values())==764 and
          sum(cross_owner.values())==764,"PARTITIONS")
    return {
        "schema":"gxp-v151-private-assessment-evidence-review/v1",
        "input_v149_qualification_sha256":v149_digest,
        "source_projection_sha256":SOURCE_SHA,
        "status":"REVIEW_ONLY_IMPORTER_PATTERN_UNPROVEN",
        "source_id_count":1533,
        "joined_case_count":1496,
        "missing_case_count":37,
        "assessment_packets":764,
        "cohort_packet_counts":dict(sorted(packet_by_cohort.items())),
        "cross_owner_observations":dict(sorted(cross_owner.items())),
        "evidence_required":list(REQUIRED_WITNESSES),
        "evidence_verified":0,
        "approved_fields":0,
        "approved_cases":0,
        "automatic_repairs":0,
        "historical_writes_authorized":False,
        "database_writes":0,
        "interpretation":{
            "source_value_in_outcome_proves_original_import_mapping":False,
            "original_import_execution_proven":False,
            "missing_audit_event_proves_no_edits":False,
            "source_value_can_be_copied_from_outcome":False,
            "all_source_records_recovered":False,
        },
        "packets":packets,
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-v149-dossier",required=True,type=Path)
    p.add_argument("--private-output",required=True,type=Path)
    a=p.parse_args()
    try:
        raw=a.private_v149_dossier.read_bytes()
        actual=sha256(raw).hexdigest()
        guard(actual==V149_SHA,"INPUT_BYTES")
        result=build(json.loads(raw),v149_digest=actual)
        dest=a.private_output
        guard(dest.parent.is_dir() and not dest.parent.is_symlink() and
              dest.parent.stat().st_mode&0o077==0 and
              not dest.exists() and not dest.is_symlink(), "PRIVATE_DESTINATION")
        with dest.open("x",encoding="utf-8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2,sort_keys=True)
        dest.chmod(0o600)
        print(json.dumps({k:result[k] for k in (
              "schema","status","source_id_count","joined_case_count",
              "missing_case_count","assessment_packets","cohort_packet_counts",
              "cross_owner_observations","evidence_verified","approved_fields",
              "historical_writes_authorized","database_writes")},
              ensure_ascii=False,sort_keys=True,indent=2))
        print("PRIVATE_V151_SHA256="+sha256(dest.read_bytes()).hexdigest())
        return 0
    except Exception as exc:
        msg=str(exc)
        print(msg if msg.startswith("BLOCKED=V151_") else
              "BLOCKED=V151_EVIDENCE_PACKET_FAILED:"+type(exc).__name__,file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
