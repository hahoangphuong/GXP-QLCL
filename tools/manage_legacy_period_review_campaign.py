"""V43 offline human-review campaign: frozen source, 26 windows, immutable rollups.

The campaign is a PRIVATE, append-only index of separately verified V39
batch packets and V41 review registers. Its progress counters are *never*
migration permissions. No SQL, API or network access.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.manage_legacy_period_human_review_register import validate_register
from tools.plan_legacy_period_review_batches import plan_all_batches
from tools.private_historical_review_files import read_pinned_private
from tools.prepare_legacy_period_review_batch import verify_batch
from tools.qualify_legacy_period_review_ledger import _require
from tools.legacy_period_qualification_scope import cached, remember
from tools.verify_legacy_period_human_review_successor import verify_successor

SCHEMA = "gxp-private-historical-period-review-campaign/v1"
_ENTRY_FIELDS = frozenset({
    "review_group", "offset", "limit", "batch_filename", "batch_file_sha256",
    "register_filename", "register_file_sha256",
})
_FIELDS = frozenset({
    "schema", "source_queue_sha256", "source_ledger_sha256",
    "previous_campaign_sha256", "batch_entries", "migration_authorized",
    "historical_writes_authorized",
})


def _digest(obj: object) -> str:
    return sha256(canonical_bytes(obj)).hexdigest()


def _name(name: object) -> bool:
    return (type(name) is str and bool(re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,150}\.json", name))
        and ".." not in name)


def _sha(value: object) -> bool:
    return (type(value) is str and bool(re.fullmatch(r"[0-9a-f]{64}", value)))


def new_campaign(source: dict, queue: dict, *, expected_cases: int = 1424,
                 expected_segments: int = 1437) -> dict:
    plan = plan_all_batches(source, queue, expected_cases=expected_cases,
                            expected_segments=expected_segments)
    return {
        "schema": SCHEMA,
        "source_queue_sha256": plan["source_queue_sha256"],
        "source_ledger_sha256": plan["source_ledger_sha256"],
        "previous_campaign_sha256": None,
        "batch_entries": [],
        "migration_authorized": False,
        "historical_writes_authorized": 0,
    }


def verify_campaign(source: dict, queue: dict, campaign: dict, loader, *,
                    expected_cases: int = 1424,
                    expected_segments: int = 1437) -> dict:
    """The loader(name, file_sha256) returns JSON after a pinned private read."""
    key = (expected_cases, expected_segments, _digest(campaign), loader)
    hit = cached("campaign", source, queue, key)
    if hit is not None:
        return hit
    plan = plan_all_batches(source, queue, expected_cases=expected_cases,
                            expected_segments=expected_segments)
    _require(type(campaign) is dict and set(campaign) == _FIELDS and
             campaign["schema"] == SCHEMA and
             campaign["source_queue_sha256"] == plan["source_queue_sha256"] and
             campaign["source_ledger_sha256"] == plan["source_ledger_sha256"] and
             (campaign["previous_campaign_sha256"] is None or
              _sha(campaign["previous_campaign_sha256"])) and
             campaign["migration_authorized"] is False and
             type(campaign["historical_writes_authorized"]) is int and
             campaign["historical_writes_authorized"] == 0 and
             type(campaign["batch_entries"]) is list,
             "CAMPAIGN_SCHEMA_OR_SOURCE_DRIFT")
    planned = {
        (w["review_group"], w["offset"]): w for w in plan["batch_windows"]
    }
    seen_windows = set()
    seen_legacy = set()
    seen_cases = set()
    seen_outcomes = set()
    reviewed = set()
    counts = Counter()
    by_group = Counter()
    for item in campaign["batch_entries"]:
        _require(type(item) is dict and set(item) == _ENTRY_FIELDS,
                 "CAMPAIGN_ENTRY_FIELDS")
        key = (item["review_group"], item["offset"])
        _require(key in planned and key not in seen_windows and
                 type(item["offset"]) is int and
                 type(item["limit"]) is int and
                 item["limit"] == planned[key]["limit"],
                 "CAMPAIGN_WINDOW_DUPLICATE_OR_UNKNOWN")
        seen_windows.add(key)
        _require(_name(item["batch_filename"]) and
                 _name(item["register_filename"]) and
                 _sha(item["batch_file_sha256"]) and
                 _sha(item["register_file_sha256"]),
                 "CAMPAIGN_FILE_REFERENCE")
        batch = loader(item["batch_filename"], item["batch_file_sha256"])
        register = loader(item["register_filename"], item["register_file_sha256"])
        batch_result = verify_batch(
            source, queue, batch, expected_cases=expected_cases,
            expected_segments=expected_segments)
        _require(batch_result["batch_sha256"] ==
                 planned[key]["batch_template_sha256"] and
                 batch["review_group"] == key[0] and
                 batch["offset"] == key[1] and
                 batch["limit"] == item["limit"],
                 "CAMPAIGN_BATCH_TEMPLATE_DRIFT")
        reg_result = validate_register(
            source, queue, batch, register,
            expected_cases=expected_cases,
            expected_segments=expected_segments)
        for row in batch["candidates"]:
            legacy = row["legacy_inspection_id"]
            case = row["case_id"]
            outcome = row["outcome_id"]
            _require(legacy not in seen_legacy and case not in seen_cases and
                     outcome not in seen_outcomes,
                     "CAMPAIGN_CROSS_BATCH_OWNER_DUPLICATE")
            seen_legacy.add(legacy)
            seen_cases.add(case)
            seen_outcomes.add(outcome)
        for row in register["entries"]:
            ident = row["legacy_inspection_id"]
            _require(ident not in reviewed, "CAMPAIGN_REVIEW_DUPLICATE")
            reviewed.add(ident)
            counts[row["conclusion"]] += 1
        by_group[key[0]] += reg_result["reviewed_case_count"]
    _require(len(campaign["batch_entries"]) <= plan["planned_batch_count"],
             "CAMPAIGN_BATCH_COUNT")
    total = len(seen_legacy)
    _require(len(reviewed) <= total, "CAMPAIGN_REVIEW_COUNT")
    return remember("campaign", source, queue, key, {
        "status": "V43_PRIVATE_CAMPAIGN_VERIFIED_NOT_APPROVED",
        "campaign_sha256": _digest(campaign),
        "source_queue_sha256": plan["source_queue_sha256"],
        "planned_batch_count": plan["planned_batch_count"],
        "planned_case_count": plan["planned_case_count"],
        "registered_batch_count": len(seen_windows),
        "registered_case_count": total,
        "reviewed_case_count": len(reviewed),
        "unreviewed_registered_case_count": total - len(reviewed),
        "remaining_unregistered_case_count": plan["planned_case_count"] - total,
        "reviewed_by_group": dict(sorted(by_group.items())),
        "conclusion_counts": dict(sorted(counts.items())),
        "migration_authorized": False,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    })


def next_campaign(source: dict, queue: dict, previous: dict, loader, *,
                  batch_filename: str, batch_file_sha256: str,
                  register_filename: str, register_file_sha256: str,
                  expected_cases: int = 1424,
                  expected_segments: int = 1437) -> tuple[dict, dict]:
    """Add a window, or advance an existing window via V42 successor gate."""
    verify_campaign(source, queue, previous, loader, expected_cases=expected_cases,
                    expected_segments=expected_segments)
    _require(_name(batch_filename) and _name(register_filename) and
             _sha(batch_file_sha256) and _sha(register_file_sha256),
             "CAMPAIGN_NEW_FILE_REFERENCE")
    batch = loader(batch_filename, batch_file_sha256)
    latest = loader(register_filename, register_file_sha256)
    batch_summary = verify_batch(
        source, queue, batch, expected_cases=expected_cases,
        expected_segments=expected_segments)
    key = (batch["review_group"], batch["offset"])
    item = {
        "review_group": key[0],
        "offset": key[1],
        "limit": batch["limit"],
        "batch_filename": batch_filename,
        "batch_file_sha256": batch_file_sha256,
        "register_filename": register_filename,
        "register_file_sha256": register_file_sha256,
    }
    old = next((x for x in previous["batch_entries"]
                if (x["review_group"], x["offset"]) == key), None)
    items = [x for x in previous["batch_entries"]
             if (x["review_group"], x["offset"]) != key]
    if old is not None:
        _require(old["batch_file_sha256"] == batch_file_sha256 and
                 old["batch_filename"] == batch_filename,
                 "CAMPAIGN_BATCH_CHANGED")
        previous_register = loader(
            old["register_filename"], old["register_file_sha256"])
        verify_successor(source, queue, batch, previous_register, latest,
                         expected_cases=expected_cases,
                         expected_segments=expected_segments)
    else:
        validate_register(source, queue, batch, latest,
                          expected_cases=expected_cases,
                          expected_segments=expected_segments)
    items.append(item)
    items.sort(key=lambda x: (x["review_group"], x["offset"]))
    successor = {
        **previous,
        "previous_campaign_sha256": _digest(previous),
        "batch_entries": items,
    }
    progress = verify_campaign(
        source, queue, successor, loader, expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(progress["reviewed_case_count"] >=
             sum(1 for x in previous["batch_entries"] for _ in
                 loader(x["register_filename"], x["register_file_sha256"])["entries"]),
             "CAMPAIGN_PROGRESS_REGRESSION")
    progress["predecessor_campaign_sha256"] = _digest(previous)
    progress["predecessor_unchanged"] = True
    progress["new_window_added"] = old is None
    progress["existing_window_advanced"] = old is not None
    return successor, progress



def verify_campaign_transition(source: dict, queue: dict, predecessor: dict,
                               successor: dict, loader, *,
                               expected_cases: int = 1424,
                               expected_segments: int = 1437) -> dict:
    """V44 independent one-window transition proof; no implicit approvals.

    A stand-alone successor may be internally valid while silently rewriting
    other windows. Reconstruct the uniquely allowed successor using the
    predecessor and the single new/advanced window, then compare full bytes.
    This proves the transition, not that predecessor is the current global tip.
    """
    before = verify_campaign(
        source, queue, predecessor, loader,
        expected_cases=expected_cases, expected_segments=expected_segments)
    after = verify_campaign(
        source, queue, successor, loader,
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(successor["previous_campaign_sha256"] == _digest(predecessor),
             "CAMPAIGN_PREDECESSOR_MISMATCH")
    old = {(x["review_group"], x["offset"]): x
           for x in predecessor["batch_entries"]}
    new = {(x["review_group"], x["offset"]): x
           for x in successor["batch_entries"]}
    _require(set(old).issubset(new), "CAMPAIGN_WINDOW_REMOVED")
    changed = [key for key in new if key not in old or
               canonical_bytes(old[key]) != canonical_bytes(new[key])]
    _require(len(changed) == 1, "CAMPAIGN_TRANSITION_NOT_SINGLE_WINDOW")
    item = new[changed[0]]
    expected, receipt = next_campaign(
        source, queue, predecessor, loader,
        batch_filename=item["batch_filename"],
        batch_file_sha256=item["batch_file_sha256"],
        register_filename=item["register_filename"],
        register_file_sha256=item["register_file_sha256"],
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(canonical_bytes(successor) == canonical_bytes(expected),
             "CAMPAIGN_TRANSITION_UNAUTHORIZED_CHANGE")
    _require(after["reviewed_case_count"] >= before["reviewed_case_count"] and
             after["registered_case_count"] >= before["registered_case_count"],
             "CAMPAIGN_TRANSITION_PROGRESS_LOST")
    return {
        "status": "V44_TRANSITION_VERIFIED_NO_HISTORICAL_WRITE",
        "predecessor_campaign_sha256": _digest(predecessor),
        "successor_campaign_sha256": _digest(successor),
        "transition_kind": ("REGISTER_ADVANCED" if receipt["existing_window_advanced"]
                            else "BATCH_REGISTERED"),
        "registered_batch_count": after["registered_batch_count"],
        "registered_case_count": after["registered_case_count"],
        "reviewed_case_count": after["reviewed_case_count"],
        "remaining_unregistered_case_count":
            after["remaining_unregistered_case_count"],
        "migration_authorized": False,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("init", "verify", "advance", "verify-transition"), required=True)
    p.add_argument("--source-report", required=True, type=Path)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", required=True, type=Path)
    p.add_argument("--expected-queue-sha256", required=True)
    p.add_argument("--private-dir", required=True, type=Path)
    p.add_argument("--campaign", type=Path)
    p.add_argument("--expected-campaign-sha256")
    p.add_argument("--predecessor-campaign", type=Path)
    p.add_argument("--expected-predecessor-campaign-sha256")
    p.add_argument("--batch-filename")
    p.add_argument("--batch-file-sha256")
    p.add_argument("--register-filename")
    p.add_argument("--register-file-sha256")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    try:
        source = json.loads(read_pinned_private(
            args.source_report, args.expected_report_sha256))
        queue = json.loads(read_pinned_private(
            args.private_queue, args.expected_queue_sha256))
        def loader(name, file_sha):
            _require(_name(name), "CAMPAIGN_FILENAME")
            return json.loads(read_pinned_private(
                args.private_dir / name, file_sha))
        if args.operation != "verify-transition":
            _require(args.predecessor_campaign is None and
                     args.expected_predecessor_campaign_sha256 is None,
                     "CAMPAIGN_UNEXPECTED_PREDECESSOR")
        if args.operation == "init":
            _require(args.campaign is None and
                     args.expected_campaign_sha256 is None and
                     args.output is not None and
                     args.batch_filename is None and
                     args.register_filename is None,
                     "CAMPAIGN_INIT_ARGUMENTS")
            obj = new_campaign(source, queue)
            result = verify_campaign(source, queue, obj, loader)
            write_private_exclusive(args.output, obj)
        else:
            _require(args.campaign is not None and
                     args.campaign.parent == args.private_dir and
                     args.expected_campaign_sha256 is not None,
                     "CAMPAIGN_INPUT_REQUIRED")
            obj = json.loads(read_pinned_private(
                args.campaign, args.expected_campaign_sha256))
            if args.operation == "verify-transition":
                _require(args.predecessor_campaign is not None and
                         args.predecessor_campaign.parent == args.private_dir and
                         args.expected_predecessor_campaign_sha256 is not None and
                         args.output is None and args.batch_filename is None and
                         args.register_filename is None,
                         "CAMPAIGN_TRANSITION_ARGUMENTS")
                predecessor = json.loads(read_pinned_private(
                    args.predecessor_campaign,
                    args.expected_predecessor_campaign_sha256))
                result = verify_campaign_transition(
                    source, queue, predecessor, obj, loader)
            elif args.operation == "verify":
                _require(args.output is None and args.batch_filename is None
                         and args.register_filename is None,
                         "CAMPAIGN_VERIFY_ARGUMENTS")
                result = verify_campaign(source, queue, obj, loader)
            else:
                _require(args.output is not None and
                         args.batch_filename is not None and
                         args.batch_file_sha256 is not None and
                         args.register_filename is not None and
                         args.register_file_sha256 is not None,
                         "CAMPAIGN_ADVANCE_ARGUMENTS")
                successor, result = next_campaign(
                    source, queue, obj, loader,
                    batch_filename=args.batch_filename,
                    batch_file_sha256=args.batch_file_sha256,
                    register_filename=args.register_filename,
                    register_file_sha256=args.register_file_sha256)
                write_private_exclusive(args.output, successor)
    except Exception as exc:
        code = str(exc)
        if isinstance(exc, ValueError) and code.startswith("BLOCKED=") and \
           code[8:].replace("_", "").isalnum():
            print(code)
        else:
            print("BLOCKED=PRIVATE_REVIEW_CAMPAIGN_FAILED")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
