"""V48 offline bulk registration of all remaining immutable human-review batches.

No auto-adjudication, SQL, restoration, or migration. The complete generated
successor chain is validated in memory against the pinned V46 ancestor chain
before any private file creation; only the *final* head pointer is published
under the same flock used by V45. Orphaned immutable files are harmless if
a process fails before pointer publication.
"""
from __future__ import annotations

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path

from tools.build_legacy_period_private_review_queue import (
    canonical_bytes, write_private_exclusive,
)
from tools.manage_legacy_period_human_review_register import new_register
from tools.legacy_period_qualification_scope import qualification_scope
from tools.manage_legacy_period_review_campaign import (
    _digest, _name, _sha, next_campaign, verify_campaign,
)
from tools.plan_legacy_period_review_batches import plan_all_batches
from tools.prepare_legacy_period_review_batch import build_batch
from tools.private_historical_review_files import _private_dir, read_pinned_private
from tools.publish_legacy_period_campaign_head import (
    HEAD_NAME, HEAD_SCHEMA, LOCK_NAME, _load_head, _regular_owned_private,
    _store_head,
)
from tools.qualify_legacy_period_review_ledger import _require
from tools.verify_legacy_period_campaign_chain import (
    SCHEMA as CHAIN_SCHEMA, verify_campaign_chain,
)


def _file_ref(prefix: str, payload: dict) -> tuple[str, str]:
    raw = canonical_bytes(payload) + b"\n"
    return f"v48-{prefix}-{sha256(raw).hexdigest()[:32]}.json", sha256(raw).hexdigest()


def _load_private(root: Path, name: str, digest: str) -> dict:
    _require(_name(name) and _sha(digest), "V48_FILE_REFERENCE")
    return json.loads(read_pinned_private(root / name, digest))


def prepare_bulk(source: dict, queue: dict, chain: dict, head: dict,
                 loader, *, expected_cases: int = 1424,
                 expected_segments: int = 1437,
                 expect_new_windows: int = 25) -> tuple[list, dict, dict]:
    """Return staged immutable objects, final head reference and aggregate receipt."""
    _require(type(expect_new_windows) is int and 1 <= expect_new_windows <= 26,
             "V48_EXPECTED_WINDOWS")
    original = verify_campaign_chain(
        source, queue, chain, loader,
        expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(type(head) is dict and
             head["schema"] == HEAD_SCHEMA and
             head["campaign_filename"] == original["final_campaign_filename"] and
             head["campaign_file_sha256"] == original["final_campaign_file_sha256"],
             "V48_CHAIN_HEAD_MISMATCH")
    plan = plan_all_batches(
        source, queue, expected_cases=expected_cases,
        expected_segments=expected_segments)
    current = loader(head["campaign_filename"], head["campaign_file_sha256"])
    covered = {(x["review_group"], x["offset"])
               for x in current["batch_entries"]}
    missing = [w for w in plan["batch_windows"]
               if (w["review_group"], w["offset"]) not in covered]
    _require(len(missing) == expect_new_windows,
             "V48_MISSING_WINDOW_COUNT_DRIFT")

    objects: dict[tuple[str, str], dict] = {}
    staged = []
    refs = list(chain["manifests"])

    def stage(kind: str, obj: dict) -> tuple[str, str]:
        name, digest = _file_ref(kind, obj)
        key = (name, digest)
        _require(key not in objects, "V48_DUPLICATE_GENERATED_FILE")
        objects[key] = obj
        staged.append((name, digest, obj))
        return key

    def load(name: str, digest: str) -> dict:
        obj = objects.get((name, digest))
        return obj if obj is not None else loader(name, digest)

    for window in missing:
        batch, summary = build_batch(
            source, queue, group=window["review_group"],
            limit=window["limit"], offset=window["offset"],
            expected_cases=expected_cases,
            expected_segments=expected_segments)
        _require(summary["batch_sha256"] == window["batch_template_sha256"],
                 "V48_BATCH_TEMPLATE_DRIFT")
        register = new_register(batch)
        batch_ref = stage("batch", batch)
        register_ref = stage("register", register)
        successor, receipt = next_campaign(
            source, queue, current, load,
            batch_filename=batch_ref[0],
            batch_file_sha256=batch_ref[1],
            register_filename=register_ref[0],
            register_file_sha256=register_ref[1],
            expected_cases=expected_cases,
            expected_segments=expected_segments)
        _require(receipt["new_window_added"] is True,
                 "V48_EXISTING_WINDOW_CHANGED")
        manifest_ref = stage("campaign", successor)
        refs.append({"filename": manifest_ref[0],
                     "file_sha256": manifest_ref[1]})
        current = successor
    chain_successor = {
        "schema": CHAIN_SCHEMA,
        "historical_writes_authorized": 0,
        "manifests": refs,
    }
    result = verify_campaign_chain(
        source, queue, chain_successor, load,
        expected_cases=expected_cases,
        expected_segments=expected_segments)
    _require(result["manifest_count"] ==
             original["manifest_count"] + expect_new_windows and
             result["registered_batch_count"] == plan["planned_batch_count"] and
             result["registered_case_count"] == plan["planned_case_count"] and
             result["reviewed_case_count"] == original["reviewed_case_count"] and
             result["transition_counts"]["BATCH_REGISTERED"] ==
             original["transition_counts"]["BATCH_REGISTERED"] + expect_new_windows and
             result["transition_counts"]["REGISTER_ADVANCED"] ==
             original["transition_counts"]["REGISTER_ADVANCED"],
             "V48_BULK_PROGRESS_DRIFT")
    chain_ref = stage("chain", chain_successor)
    final_ref = refs[-1]
    return staged, {
        "schema": HEAD_SCHEMA,
        "campaign_filename": final_ref["filename"],
        "campaign_file_sha256": final_ref["file_sha256"],
    }, {
        "status": "V48_BULK_VALIDATED_NOT_REVIEWED",
        "new_registered_windows": expect_new_windows,
        "registered_batch_count": result["registered_batch_count"],
        "registered_case_count": result["registered_case_count"],
        "reviewed_case_count": result["reviewed_case_count"],
        "manifest_count": result["manifest_count"],
        "final_chain_sha256": result["chain_sha256"],
        "final_chain_file_sha256": chain_ref[1],
        "final_campaign_file_sha256": final_ref["file_sha256"],
        "historical_writes_authorized": 0,
        "migration_authorized": False,
        "database_mutated": False,
        "head_published": False,
    }


def _persist_immutable(root: Path, staged: list) -> None:
    for name, digest, obj in staged:
        path = root / name
        expected = canonical_bytes(obj) + b"\n"
        try:
            write_private_exclusive(path, obj)
        except FileExistsError:
            _require(read_pinned_private(path, digest) == expected,
                     "V48_EXISTING_FILE_CONTENT_DRIFT")
        _require(read_pinned_private(path, digest) == expected,
                 "V48_NEW_FILE_CONTENT_DRIFT")
    directory_fd = _private_dir(root)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def execute_bulk(root: Path, source: dict, queue: dict, *,
                 expected_head_filename: str,
                 expected_head_sha256: str,
                 existing_chain_filename: str,
                 existing_chain_sha256: str,
                 expect_new_windows: int = 25,
                 publish: bool = False,
                 expected_cases: int = 1424,
                 expected_segments: int = 1437) -> dict:
    """Hold V45 lock for validation, staging and optional single final CAS."""
    _require(_name(expected_head_filename) and _sha(expected_head_sha256) and
             _name(existing_chain_filename) and _sha(existing_chain_sha256),
             "V48_EXPECTED_REFERENCES")
    dir_fd = _private_dir(root)
    lock_fd = None
    try:
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        lock_fd = os.open(LOCK_NAME, flags, 0o600, dir_fd=dir_fd)
        _regular_owned_private(lock_fd)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            head = _load_head(dir_fd)
            _require(head is not None and
                     head["campaign_filename"] == expected_head_filename and
                     head["campaign_file_sha256"] == expected_head_sha256,
                     "V48_STALE_CURRENT_HEAD")
            chain = _load_private(root, existing_chain_filename,
                                  existing_chain_sha256)
            with qualification_scope(source, queue):
                staged, successor_head, receipt = prepare_bulk(
                source, queue, chain, head,
                lambda name, digest: _load_private(root, name, digest),
                expect_new_windows=expect_new_windows,
                expected_cases=expected_cases,
                    expected_segments=expected_segments)
            if publish:
                _persist_immutable(root, staged)
                # Repeat the CAS immediately before publication, inside lock.
                _require(_load_head(dir_fd) == head, "V48_STALE_CURRENT_HEAD")
                _store_head(dir_fd, successor_head)
                receipt["status"] = "V48_BULK_HEAD_PUBLISHED_NOT_REVIEWED"
                receipt["head_published"] = True
            return receipt
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        os.close(dir_fd)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--operation", choices=("verify-only", "publish"), required=True)
    p.add_argument("--private-dir", required=True, type=Path)
    p.add_argument("--source-report", required=True, type=Path)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", required=True, type=Path)
    p.add_argument("--expected-queue-sha256", required=True)
    p.add_argument("--expected-head-filename", required=True)
    p.add_argument("--expected-head-sha256", required=True)
    p.add_argument("--existing-chain-filename", required=True)
    p.add_argument("--existing-chain-sha256", required=True)
    p.add_argument("--expected-new-windows", required=True, type=int)
    args = p.parse_args()
    try:
        _require(args.source_report.parent == args.private_dir and
                 args.private_queue.parent == args.private_dir,
                 "V48_PRIVATE_INPUT_DIRECTORY")
        source = _load_private(args.private_dir, args.source_report.name,
                               args.expected_report_sha256)
        queue = _load_private(args.private_dir, args.private_queue.name,
                              args.expected_queue_sha256)
        receipt = execute_bulk(
            args.private_dir, source, queue,
            expected_head_filename=args.expected_head_filename,
            expected_head_sha256=args.expected_head_sha256,
            existing_chain_filename=args.existing_chain_filename,
            existing_chain_sha256=args.existing_chain_sha256,
            expect_new_windows=args.expected_new_windows,
            publish=args.operation == "publish")
    except Exception as exc:
        code = str(exc)
        if (isinstance(exc, ValueError) and code.startswith("BLOCKED=") and
                code[8:].replace("_", "").isalnum()):
            print(code)
        else:
            print("BLOCKED=V48_BULK_REGISTRATION_FAILED")
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
