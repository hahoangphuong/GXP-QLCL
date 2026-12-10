"""Generate a private, immutable read-only V145 reconciliation decision pack.

Every field remains non-authorized until external field-level provenance and
explicit approval exist. No database connection, no migration, no SQL writes.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

SOURCE_SHA = "3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f"
WORKBOOK_SHA = "c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d"
FIELDS = ("submitted_on", "dossier_code", "assessed_on", "assessment_result",
          "outcome_result", "inspection_period", "inspection_children")
MISSING = "SOURCE_PRESENT_CANONICAL_MISSING"
END_AS_START = "SOURCE_END_AS_SCALAR_START_REVIEW"
EXACT = {"EXACT", "ORDERED_CHILDREN_EXACT"}
BOTH_EMPTY = {"EMPTY_BOTH"}
EXPECTED_COHORTS = {"P390":390,"P199":199,"P197":197,"P128":128,"OTHER":582}

def require(value, code):
    if not value:
        raise ValueError("BLOCKED=V145_DECISION_"+code)

def cohort(comparisons):
    t = tuple(comparisons.get(k) for k in
              ("submitted_on","assessment_result","outcome_result","inspection_period"))
    if t == (MISSING, MISSING, "DIFFERENT_REVIEW", END_AS_START):
        return "P390"
    if t == ("EMPTY_BOTH","EMPTY_BOTH",MISSING,"EXACT_SINGLE_PERIOD"):
        return "P199"
    if t == ("EMPTY_BOTH","EMPTY_BOTH",MISSING,END_AS_START):
        return "P197"
    if t == (MISSING,"EMPTY_BOTH",MISSING,END_AS_START):
        return "P128"
    return "OTHER"

def decision(field, category):
    # Scalar equality is not visit parity while ALL ordered children are absent.
    if field == "inspection_period" and category == "EXACT_SINGLE_PERIOD":
        return "SINGLE_VISIT_SCALARS_COMPATIBLE_CHILDREN_ABSENT"
    if field == "inspection_period" and category == "MULTIVISIT_SCALARS_EMPTY":
        return "MULTIVISIT_EMPTY_SCALARS_CHILDREN_ABSENT"
    if category in EXACT:
        return "SOURCE_TARGET_PARITY_OBSERVED"
    if category in BOTH_EMPTY:
        return "SOURCE_TARGET_BOTH_EMPTY"
    if category == MISSING:
        return "SOURCE_PRESENT_TARGET_MISSING_REVIEW"
    if category == "CHILDREN_MISSING":
        return "ORDERED_SEGMENTS_ABSENT_REVIEW"
    if category in ("SOURCE_END_AS_SCALAR_START_REVIEW", "SOURCE_SINGLE_PERIOD_DIFFERS_REVIEW",
                    "MULTIVISIT_SCALARS_PRESENT_REVIEW"):
        return "PERIOD_CONFLICT_REVIEW"
    if category in ("SOURCE_DATE_UNRESOLVED_REVIEW", "SOURCE_UNRESOLVED"):
        return "SOURCE_AMBIGUOUS_REVIEW"
    if category in ("DIFFERENT_REVIEW", "SOURCE_EMPTY_CANONICAL_PRESENT_REVIEW",
                    "CHILD_COUNT_DIFFERENT", "CHILD_CONTENT_DIFFERENT"):
        return "PRESERVE_CURRENT_PENDING_PROVENANCE"
    return "BLOCKED_UNRECOGNIZED_CLASSIFICATION"

def build(payload, *, source_digest):
    require(source_digest == SOURCE_SHA, "SOURCE_HASH")
    require(payload.get("schema") == "gxp-source-owner-private-review/v143",
            "REPORT_SCHEMA")
    require(payload.get("migration_authorized") is False, "REPORT_POLICY")
    summary = payload.get("summary")
    require(isinstance(summary, dict) and summary.get("source_ids") == 1533
            and summary.get("canonical_cases") == 1496
            and summary.get("source_projection_sha256") == SOURCE_SHA
            and summary.get("source_workbook_sha256") == WORKBOOK_SHA
            and summary.get("database_mutated") is False
            and summary.get("historical_writes_authorized") == 0
            and summary.get("persisted_segments_read") == 0, "REPORT_ATTESTATION")
    records = payload.get("records")
    require(isinstance(records, list) and len(records) == 1533, "RECORD_COUNT")
    seen = set()
    seen_case_ids = set()
    counts = Counter()
    actual_classifications = Counter()
    cohorts = Counter()
    category_counts = Counter()
    output_rows = []
    for rec in records:
        ident = rec.get("legacy_inspection_id")
        require(type(ident) is int and ident > 0 and ident not in seen, "SOURCE_ID")
        seen.add(ident)
        status = rec.get("status")
        require(status in ("CASE_MISSING", "JOIN_MATCH"), "OWNER_STATUS")
        out = {"legacy_inspection_id":ident, "case_id":None, "source_row":None,
               "cohort":"CASE_MISSING", "field_decisions":{},
               "eligible_for_automatic_repair":False,
               "approved_for_write":False,
               "approval":None}
        if status == "CASE_MISSING":
            counts["CASE_MISSING"] += 1
            output_rows.append(out)
            continue
        require(isinstance(rec.get("case_id"), str) and bool(rec["case_id"])
                and type(rec.get("source_row")) is int, "JOIN_IDENTITY")
        comparisons = rec.get("comparisons")
        require(isinstance(comparisons, dict) and set(comparisons) == set(FIELDS),
                "COMPARISON_KEYS")
        group = cohort(comparisons)
        cohorts[group] += 1
        counts["JOIN_MATCH"] += 1
        require(rec["case_id"] not in seen_case_ids, "DUPLICATE_CASE_ID")
        seen_case_ids.add(rec["case_id"])
        out["case_id"] = rec["case_id"]
        out["source_row"] = rec["source_row"]
        out["cohort"] = group
        for field in FIELDS:
            classification = comparisons[field]
            require(isinstance(classification, str), "CLASSIFICATION_TYPE")
            disposition = decision(field, classification)
            require(disposition != "BLOCKED_UNRECOGNIZED_CLASSIFICATION",
                    "UNKNOWN_CATEGORY_"+field)
            out["field_decisions"][field] = {
                "classification":classification, "disposition":disposition,
                "original_source_row_verified_at_import":False,
                "post_import_field_history_complete":False,
                "current_owner_version_locked":False,
                "human_adjudication":None,
                "authorized":False
            }
            category_counts[field+":"+disposition] += 1
            actual_classifications[field+":"+classification] += 1
        # A scalar match never overrides absence of ordered child records.
        require(out["field_decisions"]["inspection_children"]["disposition"]
                == "ORDERED_SEGMENTS_ABSENT_REVIEW", "MISSING_CHILD_PROTECTION")
        output_rows.append(out)
    require(counts == {"CASE_MISSING":37, "JOIN_MATCH":1496}, "OWNER_COUNTS")
    require(dict(cohorts) == EXPECTED_COHORTS, "COHORT_COUNTS")
    require(sum(v for k,v in category_counts.items() if k.startswith("inspection_children:"))
            == 1496, "CHILD_ACCOUNTING")
    reported = summary.get("classifications")
    if reported is not None:
        require(isinstance(reported, dict), "CLASSIFICATIONS_TYPE")
        for key, count in actual_classifications.items():
            require(reported.get(key) == count, "CLASSIFICATION_SUMMARY_MISMATCH")
        for key, count in reported.items():
            if key.startswith(tuple(f+":" for f in FIELDS)):
                require(actual_classifications.get(key, 0) == count,
                        "CLASSIFICATION_SUMMARY_EXTRA")
    require(category_counts["inspection_period:SINGLE_VISIT_SCALARS_COMPATIBLE_CHILDREN_ABSENT"]
            == 269, "EXACT_SINGLE_SOURCE_COUNT")
    require(category_counts["inspection_period:MULTIVISIT_EMPTY_SCALARS_CHILDREN_ABSENT"]
            == 6, "MULTIVISIT_EMPTY_COUNT")
    return {
        "schema":"gxp-v145-private-reconciliation-decision-pack/v1",
        "source_projection_sha256":SOURCE_SHA,
        "source_workbook_sha256":WORKBOOK_SHA,
        "input_report_sha256":None,
        "policies":{"database_writes":0, "historical_writes_authorized":False,
                    "automatic_repair_eligible":0, "approval_authorized":False,
                    "field_level_provenance_proven":False},
        "summary":{"source_ids":1533,"matched_cases":1496,"missing_cases":37,
                   "cohorts":dict(sorted(cohorts.items())),
                   "scalar_compatibility_without_ordered_children":275,
                   "verified_complete_visit_parity_cases":0,
                   "field_dispositions":dict(sorted(category_counts.items()))},
        "records":output_rows
    }

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-projection",type=Path,required=True)
    p.add_argument("--private-report",type=Path,required=True)
    p.add_argument("--private-output",type=Path,required=True)
    args=p.parse_args()
    require(sha256(args.source_projection.read_bytes()).hexdigest()==SOURCE_SHA,
            "SOURCE_BYTES")
    raw=args.private_report.read_bytes()
    pack=build(json.loads(raw),source_digest=SOURCE_SHA)
    pack["input_report_sha256"]=sha256(raw).hexdigest()
    out=args.private_output
    require(out.parent.is_dir() and not out.is_symlink() and not out.exists()
            and out.parent.stat().st_mode & 0o077 == 0, "PRIVATE_OUTPUT")
    with out.open("x",encoding="utf-8") as stream:
        json.dump(pack,stream,ensure_ascii=False,indent=2,sort_keys=True)
    out.chmod(0o600)
    # Only aggregate counts may leave private storage.
    print(json.dumps({"schema":pack["schema"], "summary":pack["summary"],
                      "policies":pack["policies"],"decision_pack_sha256":
                      sha256(out.read_bytes()).hexdigest()},ensure_ascii=False,
                     indent=2,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
