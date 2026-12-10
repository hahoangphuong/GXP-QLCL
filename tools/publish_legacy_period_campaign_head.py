"""V45 serialized, private-only campaign head publication.

Publishes *already validated and immutable* campaign manifests. The only
mutable file is the private head pointer. Neither PostgreSQL nor the historical
source nor human-review conclusions are modified. All participating operators
must use this publisher; unmanaged writers are outside its guarantee.
"""
from __future__ import annotations

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_review_campaign import (
    _name, _sha, verify_campaign, verify_campaign_transition,
)
from tools.private_historical_review_files import _private_dir, read_pinned_private
from tools.qualify_legacy_period_review_ledger import _require
from tools.verify_legacy_period_campaign_chain import verify_campaign_chain

HEAD_SCHEMA = "gxp-private-historical-period-campaign-head/v1"
HEAD_NAME = "campaign-current-head.json"
LOCK_NAME = "campaign-current-head.lock"
HEAD_KEYS = frozenset({"schema", "campaign_filename", "campaign_file_sha256"})


def _regular_owned_private(fd: int) -> None:
    info = os.fstat(fd)
    _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and
             stat.S_IMODE(info.st_mode) & 0o077 == 0,
             "CAMPAIGN_HEAD_PRIVATE_FILE")


def _load_head(dir_fd: int) -> dict | None:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(HEAD_NAME, flags, dir_fd=dir_fd)
    except FileNotFoundError:
        return None
    try:
        _regular_owned_private(fd)
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(4097)
        _require(len(raw) <= 4096, "CAMPAIGN_HEAD_TOO_LARGE")
    finally:
        os.close(fd)
    head = json.loads(raw)
    _require(type(head) is dict and set(head) == HEAD_KEYS and
             head["schema"] == HEAD_SCHEMA and
             _name(head["campaign_filename"]) and
             _sha(head["campaign_file_sha256"]),
             "CAMPAIGN_HEAD_SCHEMA")
    return head


def _store_head(dir_fd: int, head: dict) -> None:
    temp = ".campaign-head-" + uuid4().hex + ".tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(temp, flags, 0o600, dir_fd=dir_fd)
    try:
        try:
            data = canonical_bytes(head) + b"\n"
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(data)
                stream.flush()
                os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, HEAD_NAME, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        os.fsync(dir_fd)
    finally:
        try:
            os.unlink(temp, dir_fd=dir_fd)
        except FileNotFoundError:
            pass


def publish_campaign_head(
    private_dir: Path, source: dict, queue: dict, *,
    successor_filename: str, successor_file_sha256: str,
    predecessor_filename: str | None = None,
    predecessor_file_sha256: str | None = None,
    expected_cases: int = 1424, expected_segments: int = 1437,
    adoption_chain_filename: str | None = None,
    adoption_chain_file_sha256: str | None = None,
) -> dict:
    """Compare-and-swap under interprocess flock; no historical writes.

    Initial publication must have no predecessor. Every later publication
    must exactly name the currently pinned private manifest. The successor
    must be a valid one-window transition. Stale concurrent updates fail
    closed after acquiring the same lock, even when separately valid.
    """
    _require(_name(successor_filename) and _sha(successor_file_sha256),
             "CAMPAIGN_HEAD_NEW_REFERENCE")
    initial = predecessor_filename is None and predecessor_file_sha256 is None
    _require(initial or (_name(predecessor_filename) and
                         _sha(predecessor_file_sha256)),
             "CAMPAIGN_HEAD_PREDECESSOR_REFERENCE")

    adopting = (adoption_chain_filename is not None or
                adoption_chain_file_sha256 is not None)
    _require(not adopting or (initial and
             _name(adoption_chain_filename) and
             _sha(adoption_chain_file_sha256)),
             "CAMPAIGN_HEAD_ADOPTION_REFERENCE")

    dir_fd = _private_dir(private_dir)
    lock_fd = None
    try:
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        lock_fd = os.open(LOCK_NAME, flags, 0o600, dir_fd=dir_fd)
        _regular_owned_private(lock_fd)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            head = _load_head(dir_fd)
            expected = None if initial else {
                "schema": HEAD_SCHEMA,
                "campaign_filename": predecessor_filename,
                "campaign_file_sha256": predecessor_file_sha256,
            }
            _require(head == expected, "CAMPAIGN_HEAD_STALE_OR_ALREADY_INITIALIZED")

            def load(name: str, digest: str) -> dict:
                _require(_name(name) and _sha(digest),
                         "CAMPAIGN_HEAD_REFERENCE")
                return json.loads(read_pinned_private(private_dir / name, digest))

            successor = load(successor_filename, successor_file_sha256)
            if initial and adopting:
                chain = load(adoption_chain_filename, adoption_chain_file_sha256)
                progress = verify_campaign_chain(
                    source, queue, chain, load,
                    expected_cases=expected_cases,
                    expected_segments=expected_segments)
                _require(progress["manifest_count"] >= 2 and
                         progress["final_campaign_filename"] == successor_filename and
                         progress["final_campaign_file_sha256"] ==
                         successor_file_sha256,
                         "CAMPAIGN_HEAD_ADOPTION_CHAIN_TIP_MISMATCH")
                transition = "ADOPTED_ATTESTED_CHAIN"
            elif initial:
                progress = verify_campaign(
                    source, queue, successor, load,
                    expected_cases=expected_cases,
                    expected_segments=expected_segments)
                _require(successor["previous_campaign_sha256"] is None and
                         successor["batch_entries"] == [],
                         "CAMPAIGN_HEAD_INITIAL_MUST_BE_EMPTY")
                transition = "INITIALIZED"
            else:
                previous = load(predecessor_filename, predecessor_file_sha256)
                progress = verify_campaign_transition(
                    source, queue, previous, successor, load,
                    expected_cases=expected_cases,
                    expected_segments=expected_segments)
                transition = progress["transition_kind"]
            _store_head(dir_fd, {
                "schema": HEAD_SCHEMA,
                "campaign_filename": successor_filename,
                "campaign_file_sha256": successor_file_sha256,
            })
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        return {
            "status": "V45_PRIVATE_CAMPAIGN_HEAD_PUBLISHED_NOT_APPROVED",
            "transition_kind": transition,
            "campaign_file_sha256": successor_file_sha256,
            "registered_batch_count": progress["registered_batch_count"],
            "registered_case_count": progress["registered_case_count"],
            "reviewed_case_count": progress["reviewed_case_count"],
            "historical_writes_authorized": 0,
            "migration_authorized": False,
            "database_mutated": False,
        }
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        os.close(dir_fd)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-dir", type=Path, required=True)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    p.add_argument("--successor-filename", required=True)
    p.add_argument("--successor-file-sha256", required=True)
    p.add_argument("--predecessor-filename")
    p.add_argument("--predecessor-file-sha256")
    p.add_argument("--adoption-chain-filename")
    p.add_argument("--adoption-chain-sha256")
    args = p.parse_args()
    try:
        _require(args.source_report.parent == args.private_dir and
                 args.private_queue.parent == args.private_dir,
                 "CAMPAIGN_HEAD_INPUT_DIRECTORY")
        source = json.loads(read_pinned_private(
            args.source_report, args.expected_report_sha256))
        queue = json.loads(read_pinned_private(
            args.private_queue, args.expected_queue_sha256))
        result = publish_campaign_head(
            args.private_dir, source, queue,
            successor_filename=args.successor_filename,
            successor_file_sha256=args.successor_file_sha256,
            predecessor_filename=args.predecessor_filename,
            predecessor_file_sha256=args.predecessor_file_sha256,
            adoption_chain_filename=args.adoption_chain_filename,
            adoption_chain_file_sha256=args.adoption_chain_sha256)
    except Exception:
        print("BLOCKED=CAMPAIGN_PRIVATE_HEAD_PUBLICATION_FAILED")
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
