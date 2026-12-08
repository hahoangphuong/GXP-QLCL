"""V50 operator-supplied human-review additions -> immutable register + one-window CAS.

Only human-authored, byte-pinned V41 additions are accepted. The complete
existing chain and V49 handoff must match the V48 head. All new states are
independently qualified before any private file is created. No database,
source date repair, inferred conclusions or migration authorization.
"""
from __future__ import annotations

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path

from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.legacy_period_qualification_scope import qualification_scope
from tools.manage_legacy_period_human_review_register import append_successor
from tools.manage_legacy_period_review_campaign import (
    _name, _sha, next_campaign, verify_campaign_transition,
)
from tools.prepare_legacy_period_reviewer_handoff import verify_handoff
from tools.private_historical_review_files import _private_dir, read_pinned_private
from tools.publish_legacy_period_campaign_head import (
    HEAD_SCHEMA, LOCK_NAME, _load_head, _regular_owned_private, _store_head,
)
from tools.qualify_legacy_period_review_ledger import _require
from tools.register_legacy_period_bulk_campaign import _persist_immutable
from tools.verify_legacy_period_campaign_chain import (
    SCHEMA as CHAIN_SCHEMA, verify_campaign_chain,
)


def _ref(kind: str, obj: dict) -> tuple[str, str]:
    raw = canonical_bytes(obj) + b"\n"
    digest = sha256(raw).hexdigest()
    return "v50-" + kind + "-" + digest[:32] + ".json", digest


def _load(root: Path, name: str, digest: str) -> dict:
    _require(_name(name) and _sha(digest), "V50_FILE_REFERENCE")
    return json.loads(read_pinned_private(root / name, digest))


def prepare_review_update(source: dict, queue: dict, chain: dict,
                          head: dict, handoff: dict, additions: dict,
                          loader, *, review_group: str, offset: int,
                          expected_cases: int = 1424,
                          expected_segments: int = 1437):
    """Validate a single genuine reviewer addition; return staged evidence only."""
    old = verify_campaign_chain(
        source, queue, chain, loader, expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(type(head) is dict and head.get("schema") == HEAD_SCHEMA and
             head.get("campaign_filename") == old["final_campaign_filename"] and
             head.get("campaign_file_sha256") == old["final_campaign_file_sha256"],
             "V50_CHAIN_HEAD_DRIFT")
    handoff_proof = verify_handoff(
        source, queue, chain, head, handoff, loader,
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(handoff_proof["current_head_file_sha256"] ==
             head["campaign_file_sha256"], "V50_HANDOFF_STALE")
    _require(type(review_group) is str and type(offset) is int and
             offset >= 0, "V50_WINDOW_SELECTION")
    current = loader(head["campaign_filename"], head["campaign_file_sha256"])
    matches = [x for x in current["batch_entries"]
               if x["review_group"] == review_group and x["offset"] == offset]
    _require(len(matches) == 1, "V50_WINDOW_NOT_REGISTERED")
    item = matches[0]
    batch = loader(item["batch_filename"], item["batch_file_sha256"])
    register = loader(item["register_filename"], item["register_file_sha256"])

    # V41 validates full owner identity, evidence, rationale and keeps
    # DO_NOT_MIGRATE; V42 protects every existing reviewer conclusion.
    next_reg, register_proof = append_successor(
        source, queue, batch, register, additions,
        expected_cases=expected_cases, expected_segments=expected_segments)
    additions_count = register_proof["newly_recorded_count"]
    _require(type(additions_count) is int and additions_count > 0 and
             additions_count <= 60, "V50_REVIEW_COUNT")

    objects = {}
    staged = []
    def stage(kind, payload):
        key = _ref(kind, payload)
        _require(key not in objects, "V50_DUPLICATE_STAGE")
        objects[key] = payload
        staged.append((key[0], key[1], payload))
        return key
    def load(name, digest):
        return objects.get((name, digest)) or loader(name, digest)

    reg_ref = stage("register", next_reg)
    successor, _ = next_campaign(
        source, queue, current, load,
        batch_filename=item["batch_filename"],
        batch_file_sha256=item["batch_file_sha256"],
        register_filename=reg_ref[0],
        register_file_sha256=reg_ref[1],
        expected_cases=expected_cases, expected_segments=expected_segments)
    transition = verify_campaign_transition(
        source, queue, current, successor, load,
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(transition["transition_kind"] == "REGISTER_ADVANCED" and
             transition["reviewed_case_count"] ==
             old["reviewed_case_count"] + additions_count,
             "V50_TRANSITION_PROGRESS_DRIFT")
    manifest_ref = stage("campaign", successor)
    new_chain = {
        "schema": CHAIN_SCHEMA, "historical_writes_authorized": 0,
        "manifests": list(chain["manifests"]) + [
            {"filename": manifest_ref[0], "file_sha256": manifest_ref[1]}],
    }
    chain_proof = verify_campaign_chain(
        source, queue, new_chain, load,
        expected_cases=expected_cases, expected_segments=expected_segments)
    _require(chain_proof["manifest_count"] == old["manifest_count"] + 1 and
             chain_proof["registered_case_count"] == old["registered_case_count"] and
             chain_proof["registered_batch_count"] == old["registered_batch_count"] and
             chain_proof["reviewed_case_count"] ==
             old["reviewed_case_count"] + additions_count and
             chain_proof["transition_counts"]["REGISTER_ADVANCED"] ==
             old["transition_counts"]["REGISTER_ADVANCED"] + 1,
             "V50_CHAIN_PROGRESS_DRIFT")
    chain_ref = stage("chain", new_chain)
    receipt = {
        "status": "V50_REVIEW_TRANSITION_VALIDATED_NOT_MIGRATED",
        "new_human_review_count": additions_count,
        "registered_case_count": chain_proof["registered_case_count"],
        "registered_batch_count": chain_proof["registered_batch_count"],
        "reviewed_case_count": chain_proof["reviewed_case_count"],
        "manifest_count": chain_proof["manifest_count"],
        "transition_kind": "REGISTER_ADVANCED",
        "final_campaign_file_sha256": manifest_ref[1],
        "final_chain_sha256": chain_proof["chain_sha256"],
        "final_chain_file_sha256": chain_ref[1],
        "head_published": False,
        "human_conclusions_generated": False,
        "migration_authorized": False,
        "historical_writes_authorized": 0,
        "database_mutated": False,
    }
    new_head = {
        "schema": HEAD_SCHEMA,
        "campaign_filename": manifest_ref[0],
        "campaign_file_sha256": manifest_ref[1],
    }
    return staged, new_head, receipt


def execute_review_update(root: Path, source: dict, queue: dict, *,
                          expected_head_filename: str,
                          expected_head_sha256: str,
                          chain_filename: str, chain_file_sha256: str,
                          handoff_filename: str, handoff_file_sha256: str,
                          additions_filename: str, additions_file_sha256: str,
                          review_group: str, offset: int,
                          publish: bool = False,
                          expected_cases: int = 1424,
                          expected_segments: int = 1437) -> dict:
    for filename, digest in (
        (expected_head_filename, expected_head_sha256),
        (chain_filename, chain_file_sha256),
        (handoff_filename, handoff_file_sha256),
        (additions_filename, additions_file_sha256),
    ):
        _require(_name(filename) and _sha(digest),
                 "V50_REFERENCE_PIN_INVALID")
    fd = _private_dir(root)
    lock_fd = None
    try:
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        lock_fd = os.open(LOCK_NAME, flags, 0o600, dir_fd=fd)
        _regular_owned_private(lock_fd)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            head = _load_head(fd)
            _require(head is not None and
                     head.get("campaign_filename") == expected_head_filename and
                     head.get("campaign_file_sha256") == expected_head_sha256,
                     "V50_STALE_CURRENT_HEAD")
            chain = _load(root, chain_filename, chain_file_sha256)
            handoff = _load(root, handoff_filename, handoff_file_sha256)
            additions = _load(root, additions_filename, additions_file_sha256)
            with qualification_scope(source, queue):
                staged, new_head, receipt = prepare_review_update(
                    source, queue, chain, head, handoff, additions,
                    lambda name, digest: _load(root, name, digest),
                    review_group=review_group, offset=offset,
                    expected_cases=expected_cases,
                    expected_segments=expected_segments)
            if publish:
                _persist_immutable(root, staged)
                _require(_load_head(fd) == head, "V50_STALE_CURRENT_HEAD")
                _store_head(fd, new_head)
                receipt["head_published"] = True
                receipt["status"] = "V50_REVIEW_HEAD_ADVANCED_NOT_MIGRATED"
            return receipt
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        os.close(fd)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("verify-only", "publish"), required=True)
    p.add_argument("--private-dir", type=Path, required=True)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    for field in ("head-filename", "head-sha256", "chain-filename",
                  "chain-file-sha256", "handoff-filename",
                  "handoff-file-sha256", "additions-filename",
                  "additions-file-sha256", "review-group"):
        p.add_argument("--" + field, required=True)
    p.add_argument("--offset", required=True, type=int)
    args = p.parse_args()
    try:
        root = args.private_dir
        _require(args.source_report.parent == root and
                 args.private_queue.parent == root,
                 "V50_PRIVATE_INPUT_DIRECTORY")
        source = _load(root, args.source_report.name,
                       args.expected_report_sha256)
        queue = _load(root, args.private_queue.name,
                      args.expected_queue_sha256)
        result = execute_review_update(
            root, source, queue,
            expected_head_filename=args.head_filename,
            expected_head_sha256=args.head_sha256,
            chain_filename=args.chain_filename,
            chain_file_sha256=args.chain_file_sha256,
            handoff_filename=args.handoff_filename,
            handoff_file_sha256=args.handoff_file_sha256,
            additions_filename=args.additions_filename,
            additions_file_sha256=args.additions_file_sha256,
            review_group=args.review_group, offset=args.offset,
            publish=args.operation == "publish")
    except Exception as exc:
        code = str(exc)
        if isinstance(exc, ValueError) and code.startswith("BLOCKED=") and (
                code[8:].replace("_", "").isalnum()):
            print(code)
        else:
            print("BLOCKED=V50_REVIEW_UPDATE_FAILED")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
