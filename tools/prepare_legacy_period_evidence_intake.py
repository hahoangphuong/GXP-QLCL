"""V52 reviewer evidence-capture template, intentionally NOT V41 additions.

Builds a private, immutable blank intake guide from a source-verified V51
worklist. No evidence, dates, reviewer identities, conclusions or permissions
are synthesized. The draft can never be submitted directly as V41 additions.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.manage_legacy_period_review_campaign import _name, _sha
from tools.manage_legacy_period_human_review_register import (
    CONCLUSIONS, EVIDENCE_TYPES,
)
from tools.prepare_legacy_period_pending_worklist import (
    SCHEMA as WORKLIST_SCHEMA, ITEM_FIELDS, _load,
)
from tools.private_historical_review_files import read_pinned_private
from tools.qualify_legacy_period_review_ledger import _require

SCHEMA = "gxp-private-historical-period-evidence-intake-template/v1"
FIELDS = frozenset({
    "schema", "source_worklist_file_sha256", "source_worklist_sha256",
    "current_head_file_sha256", "review_group", "offset", "cases",
    "allowed_conclusion_codes", "allowed_evidence_types",
    "inspection_date_and_minutes_date_independent",
    "is_v41_additions", "review_complete", "migration_authorized",
    "historical_writes_authorized",
})
CASE_FIELDS = frozenset({
    "legacy_inspection_id", "case_id", "outcome_id", "case_updated_at",
    "outcome_updated_at", "frozen_queue_row_sha256", "source_visits_count",
    "required_evidence_checklist", "reviewer_reference", "reviewed_on",
    "conclusion", "rationale", "evidence", "evidence_ownership_confirmed",
    "minutes_date_checked_separately", "migration_decision",
    "historical_write_authorized",
})


def prepare_intake(worklist: dict, raw_sha: str) -> tuple[dict, dict]:
    _require(type(worklist) is dict and
             worklist.get("schema") == WORKLIST_SCHEMA and
             type(worklist.get("reviewed_count")) is int and
             0 <= worklist["reviewed_count"] <= 59 and
             worklist.get("conclusions_generated") is False and
             worklist.get("historical_writes_authorized") == 0 and
             worklist.get("migration_authorized") is False and
             type(worklist.get("pending")) is list and
             1 <= len(worklist["pending"]) <= 60 and
             len(worklist["pending"]) + worklist["reviewed_count"] <= 60,
             "V52_UNVERIFIED_WORKLIST_STRUCTURE")
    _require(_sha(raw_sha), "V52_WORKLIST_RAW_SHA_INVALID")
    _require(all(type(x) is dict and set(x) == ITEM_FIELDS and
                 x["evidence_collected"] is False and
                 x["reviewer_conclusion"] is None and
                 type(x["source_visits_count"]) is int and
                 x["source_visits_count"] >= 1
                 for x in worklist["pending"]),
             "V52_WORKLIST_UNREVIEWED_ONLY")
    ids = [x["legacy_inspection_id"] for x in worklist["pending"]]
    _require(len(ids) == len(set(ids)), "V52_DUPLICATE_CASE")
    cases = [{
        "legacy_inspection_id": x["legacy_inspection_id"],
        "case_id": x["case_id"],
        "outcome_id": x["outcome_id"],
        "case_updated_at": x["case_updated_at"],
        "outcome_updated_at": x["outcome_updated_at"],
        "frozen_queue_row_sha256": x["frozen_queue_row_sha256"],
        "source_visits_count": x["source_visits_count"],
        "required_evidence_checklist": list(x["required_evidence_checklist"]),
        "reviewer_reference": None, "reviewed_on": None,
        "conclusion": None, "rationale": None, "evidence": [],
        "evidence_ownership_confirmed": False,
        "minutes_date_checked_separately": False,
        "migration_decision": "DO_NOT_MIGRATE",
        "historical_write_authorized": False,
    } for x in worklist["pending"]]
    draft = {
        "schema": SCHEMA,
        "source_worklist_file_sha256": raw_sha,
        "source_worklist_sha256": sha256(canonical_bytes(worklist)).hexdigest(),
        "current_head_file_sha256": worklist["current_head_file_sha256"],
        "review_group": worklist["review_group"],
        "offset": worklist["offset"],
        "cases": cases,
        "allowed_conclusion_codes": sorted(CONCLUSIONS),
        "allowed_evidence_types": sorted(EVIDENCE_TYPES),
        "inspection_date_and_minutes_date_independent": True,
        "is_v41_additions": False,
        "review_complete": False,
        "migration_authorized": False,
        "historical_writes_authorized": 0,
    }
    return draft, {
        "status": "V52_BLANK_EVIDENCE_INTAKE_NO_CONCLUSIONS",
        "template_sha256": sha256(canonical_bytes(draft)).hexdigest(),
        "pending_case_count": len(cases),
        "source_segment_count": sum(x["source_visits_count"] for x in cases),
        "reviewer_conclusions_generated": False,
        "is_v41_additions": False,
        "historical_writes_authorized": 0,
        "migration_authorized": False,
        "database_mutated": False,
    }


def verify_intake(worklist: dict, raw_sha: str, intake: dict) -> dict:
    _require(type(intake) is dict and set(intake) == FIELDS and
             type(intake.get("cases")) is list and
             all(type(row) is dict and set(row) == CASE_FIELDS
                 for row in intake["cases"]),
             "V52_INTAKE_SCHEMA")
    expected, receipt = prepare_intake(worklist, raw_sha)
    _require(canonical_bytes(intake) == canonical_bytes(expected),
             "V52_INTAKE_CONTENT_DRIFT")
    return receipt


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("plan", "write", "verify"),
                   required=True)
    p.add_argument("--private-dir", type=Path, required=True)
    p.add_argument("--worklist-filename", required=True)
    p.add_argument("--worklist-file-sha256", required=True)
    p.add_argument("--expected-head-sha256", required=True)
    p.add_argument("--expected-worklist-canonical-sha256", required=True)
    p.add_argument("--intake-filename")
    p.add_argument("--intake-file-sha256")
    args = p.parse_args()
    try:
        root = args.private_dir
        _require(_name(args.worklist_filename) and
                 _sha(args.worklist_file_sha256) and
                 _sha(args.expected_head_sha256) and
                 _sha(args.expected_worklist_canonical_sha256),
                 "V52_FILE_REFERENCE")
        if args.operation == "plan":
            _require(args.intake_filename is None and
                     args.intake_file_sha256 is None, "V52_PLAN_ARGUMENTS")
        elif args.operation == "write":
            _require(_name(args.intake_filename) and
                     args.intake_file_sha256 is None,
                     "V52_WRITE_ARGUMENTS")
        else:
            _require(_name(args.intake_filename) and
                     _sha(args.intake_file_sha256), "V52_VERIFY_ARGUMENTS")
        # V51 already independently attested the full source chain; reject a
        # changed head before and after, without reprocessing the private PII.
        from tools.private_historical_review_files import _private_dir
        from tools.publish_legacy_period_campaign_head import _load_head
        import os
        fd = _private_dir(root)
        try:
            head = _load_head(fd)
            _require(head is not None and
                     head["campaign_file_sha256"] == args.expected_head_sha256,
                     "V52_STALE_HEAD")
        finally:
            os.close(fd)
        worklist = _load(root, args.worklist_filename,
                         args.worklist_file_sha256)
        _require(sha256(canonical_bytes(worklist)).hexdigest() ==
                 args.expected_worklist_canonical_sha256,
                 "V52_WORKLIST_CANONICAL_PIN_DRIFT")
        _require(worklist.get("current_head_file_sha256") ==
                 args.expected_head_sha256, "V52_STALE_WORKLIST")
        intake, receipt = prepare_intake(worklist,
                                         args.worklist_file_sha256)
        fd = _private_dir(root)
        try:
            head = _load_head(fd)
            _require(head is not None and
                     head["campaign_file_sha256"] == args.expected_head_sha256,
                     "V52_STALE_HEAD")
        finally:
            os.close(fd)
        if args.operation == "write":
            write_private_exclusive(root / args.intake_filename, intake)
            receipt["template_file_sha256"] = sha256(
                canonical_bytes(intake) + b"\n").hexdigest()
        elif args.operation == "verify":
            existing = _load(root, args.intake_filename,
                             args.intake_file_sha256)
            verify_intake(worklist, args.worklist_file_sha256, existing)
        print(json.dumps(receipt, sort_keys=True, ensure_ascii=False))
        return 0
    except Exception as exc:
        reason = str(exc)
        if (isinstance(exc, ValueError) and reason.startswith("BLOCKED=")
                and reason[8:].replace("_", "").isalnum()):
            print(reason)
        else:
            print("BLOCKED=V52_EVIDENCE_INTAKE_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
