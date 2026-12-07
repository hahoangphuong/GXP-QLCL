"""Prepare and commit private human-review batches without editing the source register.

No SQL, network, migration, or automatic business-date adjudication.
A batch is a private worksheet; only completed, validated conclusions may be
appended to a NEW immutable successor register. Never overwrite an old one.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import (
    _hash, _exclusive_private_output,
)
from tools.verify_inspection_period_human_adjudications import (
    _guard, _private, run, validate_decisions,
    PINNED_CONFLICT_COUNT, PINNED_PRIVATE_PACKETS_SHA256,
)
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError

GROUPS = ("OTHER_START", "END_AS_START")
MAX_BATCH_SIZE = 60


def _read(path: Path):
    _private(path)
    return json.loads(path.read_text(encoding="utf-8"))


def build_batch(packets, register, group, limit, offset=0):
    _guard(group in GROUPS, "BATCH_GROUP")
    _guard(type(limit) is int and 1 <= limit <= MAX_BATCH_SIZE, "BATCH_LIMIT")
    _guard(type(offset) is int and 0 <= offset <= PINNED_CONFLICT_COUNT,
           "BATCH_OFFSET")
    _guard(type(packets) is dict
           and _hash(packets) == PINNED_PRIVATE_PACKETS_SHA256
           and packets.get("conflict_count") == PINNED_CONFLICT_COUNT,
           "BATCH_SOURCE")
    _guard(type(register) is dict
           and type(register.get("entries")) is list
           and register.get("source_private_packets_sha256") ==
           PINNED_PRIVATE_PACKETS_SHA256,
           "BATCH_REGISTER")
    reviewed = {x["legacy_inspection_id"] for x in register["entries"]}
    _guard(len(reviewed) == len(register["entries"]), "BATCH_DUPLICATE_REVIEW")
    choices = sorted(
        (row for row in packets["cases"]
         if row.get("review_group") == group
         and row["legacy_inspection_id"] not in reviewed),
        key=lambda row: row["legacy_inspection_id"],
    )
    _guard(offset < len(choices), "BATCH_OFFSET_OUT_OF_RANGE")
    selected = choices[offset:offset + limit]
    result = {
        "schema_version": ("gxp-inspection-period-private-batch/v2"
                           if offset else "gxp-inspection-period-private-batch/v1"),
        "source_private_packets_sha256": _hash(packets),
        "base_register_sha256": _hash(register),
        "review_group": group,
        "limit": limit,
        "selected_count": len(selected),
        "remaining_in_group_after_selection": len(choices) - offset - len(selected),
        "review_candidates": [{
            "legacy_inspection_id": c["legacy_inspection_id"],
            "case_id": c["case_id"],
            "outcome_id": c["outcome_id"],
            "source_visit": c["source_visit"],
            "observed_scalar_start": c["observed_scalar_start"],
            "observed_scalar_end": c["observed_scalar_end"],
            "bbkt_reference_parsed": c["bbkt_reference_parsed"],
            "review_group": c["review_group"],
            "required_business_evidence": c["required_business_evidence"],
        } for c in selected],
        # Decisions must be entered deliberately, never derived from dates.
        "completed_entries": [],
        "migration_authorized": False,
        "auto_resolved": False,
    }
    if offset:
        result["offset"] = offset
    return result


def validate_batch_for_commit(batch, packets, register):
    _guard(type(batch) is dict, "BATCH_FIELDS")
    version = batch.get("schema_version")
    _guard(version in {"gxp-inspection-period-private-batch/v1",
                       "gxp-inspection-period-private-batch/v2"},
           "BATCH_FLAGS")
    fields = {
        "schema_version", "source_private_packets_sha256",
        "base_register_sha256", "review_group", "limit",
        "selected_count", "remaining_in_group_after_selection",
        "review_candidates", "completed_entries",
        "migration_authorized", "auto_resolved",
    }
    if version.endswith("/v2"):
        fields.add("offset")
    _guard(set(batch) == fields, "BATCH_FIELDS")
    _guard(batch["migration_authorized"] is False
           and batch["auto_resolved"] is False,
           "BATCH_FLAGS")
    offset = batch["offset"] if version.endswith("/v2") else 0
    _guard(version.endswith("/v1") or offset != 0, "BATCH_OFFSET")
    expected = build_batch(
        packets, register, batch["review_group"], batch["limit"], offset)
    _guard(all(batch[key] == expected[key]
               for key in expected if key != "completed_entries"),
           "BATCH_TAMPER_OR_STALE_REGISTER")
    entries = batch["completed_entries"]
    _guard(type(entries) is list and 1 <= len(entries) <= batch["selected_count"],
           "BATCH_COMPLETED_COUNT")
    choices = {c["legacy_inspection_id"] for c in batch["review_candidates"]}
    ids = [e.get("legacy_inspection_id") for e in entries
           if type(e) is dict]
    _guard(len(ids) == len(entries)
           and all(type(i) is int and i in choices for i in ids)
           and len(set(ids)) == len(ids),
           "BATCH_ENTRY_SCOPE")
    _guard(type(register.get("entries")) is list, "BATCH_REGISTER")
    updated = {
        "schema_version": register["schema_version"],
        "source_private_packets_sha256": register["source_private_packets_sha256"],
        "entries": sorted(register["entries"] + entries,
                          key=lambda item: item["legacy_inspection_id"]),
    }
    return updated


def prepare(packet_path, summary_path, register_path, group, limit, output_path,
            offset=0):
    # run() independently enforces the WSL-pinned packet SHA and the full
    # human registry schema. Read each private input only after that gate.
    run(packet_path, summary_path, register_path)
    _guard(output_path.parent.resolve() == register_path.parent.resolve()
           and not output_path.exists() and not output_path.is_symlink(),
           "BATCH_OUTPUT")
    packets, register = _read(packet_path), _read(register_path)
    batch = build_batch(packets, register, group, limit, offset)
    _guard(batch["selected_count"] > 0, "BATCH_EMPTY")
    _exclusive_private_output(output_path, batch)
    return {
        "schema_version": "gxp-inspection-period-review-batch-receipt/v1",
        "selected_count": batch["selected_count"],
        "group": group,
        "remaining_in_group_after_selection":
            batch["remaining_in_group_after_selection"],
        "base_register_sha256": batch["base_register_sha256"],
        "private_batch_sha256": _hash(batch),
        "reviewed_or_approved_automatically": False,
        "migration_authorized": False,
        "database_mutated": False,
    }


def commit(packet_path, summary_path, register_path, batch_path, output_path):
    run(packet_path, summary_path, register_path)
    _guard(output_path.parent.resolve() == register_path.parent.resolve()
           and not output_path.exists() and not output_path.is_symlink(),
           "REGISTER_OUTPUT")
    packets, summary, register, batch = (
        _read(packet_path), _read(summary_path),
        _read(register_path), _read(batch_path))
    result = validate_batch_for_commit(batch, packets, register)
    receipt = validate_decisions(packets, summary, result)
    _exclusive_private_output(output_path, result)
    return {
        **receipt,
        "newly_recorded_count": len(batch["completed_entries"]),
        "previous_register_sha256": _hash(register),
        "new_register_sha256": _hash(result),
        "source_register_unchanged": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operation", choices=("prepare", "commit"), required=True)
    parser.add_argument("--private-packets", type=Path, required=True)
    parser.add_argument("--packet-summary", type=Path, required=True)
    parser.add_argument("--human-decisions", type=Path, required=True)
    parser.add_argument("--review-batch", type=Path, required=True)
    parser.add_argument("--next-register", type=Path)
    parser.add_argument("--group", choices=GROUPS, default="OTHER_START")
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    try:
        if args.operation == "prepare":
            _guard(args.next_register is None, "UNEXPECTED_NEXT_REGISTER")
            output = prepare(args.private_packets, args.packet_summary,
                             args.human_decisions, args.group, args.limit,
                             args.review_batch, args.offset)
        else:
            _guard(args.next_register is not None, "NEXT_REGISTER_REQUIRED")
            _guard(args.offset == 0, "UNEXPECTED_COMMIT_OFFSET")
            output = commit(args.private_packets, args.packet_summary,
                            args.human_decisions, args.review_batch,
                            args.next_register)
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_REVIEW_BATCH_FAILED:" + type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
