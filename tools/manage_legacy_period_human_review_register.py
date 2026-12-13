"""V41 private human inspection-period review register.

An append-only OFFLINE register, separate from immutable V34/V38/V39
source packets. Human conclusions are audit evidence, never authorization
to migrate, repair dates, or mutate any historical database.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.private_historical_review_files import read_pinned_private
from tools.prepare_legacy_period_review_batch import verify_batch
from tools.qualify_legacy_period_review_ledger import _require

SCHEMA = "gxp-private-historical-period-human-review-register/v1"
CONCLUSIONS = frozenset({
    "SOURCE_VISITS_SUPPORTED", "CURRENT_SCALAR_SUPPORTED",
    "CONTRADICTORY_EVIDENCE", "INSUFFICIENT_EVIDENCE",
})
EVIDENCE_TYPES = frozenset({
    "INSPECTION_DECISION", "INSPECTION_MINUTES",
    "VISIT_RECORD", "FORMAL_AMENDMENT", "OTHER_PRIMARY_RECORD",
})
ENTRY_FIELDS = frozenset({
    "legacy_inspection_id", "case_id", "outcome_id",
    "case_updated_at", "outcome_updated_at", "frozen_queue_row_sha256",
    "reviewer_reference", "reviewed_on", "conclusion", "rationale",
    "evidence", "migration_decision", "historical_write_authorized",
})
EVIDENCE_FIELDS = frozenset({"type", "reference", "location", "observed_on"})


def _digest(obj: object) -> str:
    return sha256(canonical_bytes(obj)).hexdigest()


def _valid_iso(value: object) -> bool:
    if type(value) is not str or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _text(value: object, minimum: int, maximum: int) -> bool:
    return (type(value) is str and minimum <= len(value.strip()) <= maximum
            and not any(ord(c) < 32 for c in value))


def new_register(batch: dict) -> dict:
    _require(type(batch) is dict and
             batch.get("schema") == "gxp-private-historical-period-review-batch/v1"
             and batch.get("historical_writes_authorized") == 0,
             "REGISTER_BATCH_INVALID")
    return {
        "schema": SCHEMA,
        "source_batch_sha256": _digest(batch),
        "source_queue_sha256": batch["source_queue_sha256"],
        "entries": [],
        "migration_authorized": False,
        "historical_writes_authorized": 0,
    }


def validate_register(source_report: dict, queue: dict, batch: dict,
                      register: dict, *, expected_cases: int = 1424,
                      expected_segments: int = 1437) -> dict:
    verification = verify_batch(source_report, queue, batch,
                                expected_cases=expected_cases,
                                expected_segments=expected_segments)
    _require(type(register) is dict and
             set(register) == {"schema", "source_batch_sha256", "source_queue_sha256",
                               "entries", "migration_authorized", "historical_writes_authorized"}
             and register["schema"] == SCHEMA
             and register["source_batch_sha256"] == verification["batch_sha256"]
             and register["source_queue_sha256"] == verification["source_queue_sha256"]
             and register["migration_authorized"] is False
             and type(register["historical_writes_authorized"]) is int
             and register["historical_writes_authorized"] == 0
             and type(register["entries"]) is list,
             "REGISTER_SCHEMA_OR_SOURCE_DRIFT")
    candidates = {x["legacy_inspection_id"]: x for x in batch["candidates"]}
    _require(len(candidates) == len(batch["candidates"]), "REGISTER_BATCH_DUPLICATES")
    seen = set()
    counts = Counter()
    for entry in register["entries"]:
        _require(type(entry) is dict and set(entry) == ENTRY_FIELDS,
                 "REGISTER_ENTRY_FIELDS")
        ident = entry["legacy_inspection_id"]
        _require(type(ident) is int and ident in candidates and ident not in seen,
                 "REGISTER_ENTRY_SCOPE_OR_DUPLICATE")
        seen.add(ident)
        original = candidates[ident]
        for key in ("case_id", "outcome_id", "case_updated_at", "outcome_updated_at",
                    "frozen_queue_row_sha256"):
            _require(entry[key] == original[key], "REGISTER_OWNER_OR_SOURCE_DRIFT")
        _require(entry["migration_decision"] == "DO_NOT_MIGRATE" and
                 entry["historical_write_authorized"] is False,
                 "REGISTER_MIGRATION_NOT_AUTHORIZED")
        _require(entry["conclusion"] in CONCLUSIONS,
                 "REGISTER_CONCLUSION_CODE")
        _require(_text(entry["reviewer_reference"], 5, 200) and
                 _text(entry["rationale"], 20, 2000) and
                 _valid_iso(entry["reviewed_on"]),
                 "REGISTER_REVIEW_METADATA")
        evidence = entry["evidence"]
        _require(type(evidence) is list and 1 <= len(evidence) <= 20,
                 "REGISTER_EVIDENCE_COUNT")
        evidence_keys = set()
        evidence_types = set()
        for item in evidence:
            _require(type(item) is dict and set(item) == EVIDENCE_FIELDS and
                     item["type"] in EVIDENCE_TYPES and
                     _text(item["reference"], 3, 500) and
                     _text(item["location"], 3, 500) and
                     (item["observed_on"] is None or
                      _valid_iso(item["observed_on"])),
                     "REGISTER_EVIDENCE_FIELDS")
            key = (item["type"], item["reference"], item["location"])
            _require(key not in evidence_keys, "REGISTER_EVIDENCE_DUPLICATE")
            evidence_keys.add(key)
            evidence_types.add(item["type"])
        if entry["conclusion"] in {"SOURCE_VISITS_SUPPORTED",
                                   "CURRENT_SCALAR_SUPPORTED"}:
            _require(("INSPECTION_MINUTES" in evidence_types or
                      "VISIT_RECORD" in evidence_types) and
                     len(evidence_types) >= 2,
                     "REGISTER_INDEPENDENT_PRIMARY_EVIDENCE")
        counts[entry["conclusion"]] += 1
    return {
        "status": "V41_HUMAN_CONCLUSIONS_VALIDATED_NO_MIGRATION",
        "source_batch_sha256": verification["batch_sha256"],
        "register_sha256": _digest(register),
        "batch_case_count": len(candidates),
        "reviewed_case_count": len(seen),
        "remaining_unreviewed_count": len(candidates) - len(seen),
        "conclusion_counts": dict(sorted(counts.items())),
        "historical_writes_authorized": 0,
        "migration_authorized": False,
        "database_mutated": False,
        "source_requalification_required_before_any_repair": True,
    }


def append_successor(source_report: dict, queue: dict, batch: dict,
                     register: dict, additions: dict, *,
                     expected_cases: int = 1424,
                     expected_segments: int = 1437) -> tuple[dict, dict]:
    validate_register(source_report, queue, batch, register,
                      expected_cases=expected_cases,
                      expected_segments=expected_segments)
    _require(type(additions) is dict and
             set(additions) == {"schema", "source_batch_sha256", "entries"} and
             additions["schema"] == "gxp-private-historical-period-review-additions/v1"
             and additions["source_batch_sha256"] == _digest(batch) and
             type(additions["entries"]) is list and
             1 <= len(additions["entries"]) <= len(batch["candidates"]),
             "REGISTER_ADDITIONS_INVALID")
    successor = {
        **register,
        "entries": sorted(register["entries"] + additions["entries"],
                          key=lambda x: x["legacy_inspection_id"]),
    }
    receipt = validate_register(source_report, queue, batch, successor,
                                expected_cases=expected_cases,
                                expected_segments=expected_segments)
    receipt["newly_recorded_count"] = len(additions["entries"])
    receipt["predecessor_register_sha256"] = _digest(register)
    receipt["predecessor_unmodified"] = True
    return successor, receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", required=True,
                        choices=("init", "verify", "append"))
    parser.add_argument("--source-report", required=True, type=Path)
    parser.add_argument("--expected-report-sha256", required=True)
    parser.add_argument("--private-queue", required=True, type=Path)
    parser.add_argument("--expected-queue-sha256", required=True)
    parser.add_argument("--private-batch", required=True, type=Path)
    parser.add_argument("--expected-batch-sha256", required=True)
    parser.add_argument("--register", type=Path)
    parser.add_argument("--expected-register-sha256")
    parser.add_argument("--additions", type=Path)
    parser.add_argument("--expected-additions-sha256")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        source = json.loads(read_pinned_private(
            args.source_report, args.expected_report_sha256))
        queue = json.loads(read_pinned_private(
            args.private_queue, args.expected_queue_sha256))
        batch = json.loads(read_pinned_private(
            args.private_batch, args.expected_batch_sha256))
        if args.operation == "init":
            _require(args.output is not None and args.register is None
                     and args.additions is None, "REGISTER_INIT_ARGUMENTS")
            verify_batch(source, queue, batch)
            register = new_register(batch)
            receipt = validate_register(source, queue, batch, register)
            write_private_exclusive(args.output, register)
        else:
            _require(args.register is not None and
                     args.expected_register_sha256 is not None,
                     "REGISTER_INPUT_REQUIRED")
            register = json.loads(read_pinned_private(
                args.register, args.expected_register_sha256))
            if args.operation == "verify":
                _require(args.output is None and args.additions is None,
                         "REGISTER_VERIFY_ARGUMENTS")
                receipt = validate_register(source, queue, batch, register)
            else:
                _require(args.output is not None and args.additions is not None
                         and args.expected_additions_sha256 is not None,
                         "REGISTER_APPEND_ARGUMENTS")
                additions = json.loads(read_pinned_private(
                    args.additions, args.expected_additions_sha256))
                successor, receipt = append_successor(
                    source, queue, batch, register, additions)
                write_private_exclusive(args.output, successor)
    except Exception as exc:
        message = str(exc)
        if isinstance(exc, ValueError) and message.startswith("BLOCKED=") and \
           message[8:].replace("_", "").isalnum():
            print(message)
        else:
            print("BLOCKED=PRIVATE_HUMAN_REGISTER_FAILED")
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
