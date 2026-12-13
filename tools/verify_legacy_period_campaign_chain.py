"""V46 independent private campaign chain attestation; strictly read-only.

A valid V44 transition pair does not prove a historical chain was preserved.
This tool validates the entire ordered, file-SHA-pinned sequence starting from
an empty genesis and ending at the selected checkpoint. No head publication,
database access or human approval is performed.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_review_campaign import (
    _digest, _name, _sha, verify_campaign, verify_campaign_transition,
)
from tools.private_historical_review_files import read_pinned_private
from tools.plan_legacy_period_review_batches import plan_all_batches
from tools.qualify_legacy_period_review_ledger import _require

SCHEMA = "gxp-private-historical-period-campaign-chain/v1"
CHAIN_FIELDS = frozenset({"schema", "manifests", "historical_writes_authorized"})
REFERENCE_FIELDS = frozenset({"filename", "file_sha256"})


def verify_campaign_chain(source: dict, queue: dict, chain: dict, loader, *,
                          expected_cases: int = 1424,
                          expected_segments: int = 1437) -> dict:
    """Attest all predecessor links and exactly one valid change at each hop.

    loader(filename, file_sha256) must check the *raw file bytes* and private
    ownership/permissions before returning a parsed JSON object.
    """
    plan = plan_all_batches(source, queue, expected_cases=expected_cases,
                            expected_segments=expected_segments)
    max_manifests = 1 + plan["planned_batch_count"] + plan["planned_case_count"]
    _require(type(chain) is dict and set(chain) == CHAIN_FIELDS and
             chain["schema"] == SCHEMA and
             type(chain["historical_writes_authorized"]) is int and
             chain["historical_writes_authorized"] == 0 and
             type(chain["manifests"]) is list and
             1 <= len(chain["manifests"]) <= max_manifests,
             "CAMPAIGN_CHAIN_SCHEMA")
    prev = None
    prev_digest = None
    refs = set()
    digests = set()
    transitions = {"BATCH_REGISTERED": 0, "REGISTER_ADVANCED": 0}
    latest = None
    for index, ref in enumerate(chain["manifests"]):
        _require(type(ref) is dict and set(ref) == REFERENCE_FIELDS and
                 _name(ref["filename"]) and _sha(ref["file_sha256"]),
                 "CAMPAIGN_CHAIN_REFERENCE")
        key = (ref["filename"], ref["file_sha256"])
        _require(key not in refs, "CAMPAIGN_CHAIN_REPEATED_REFERENCE")
        refs.add(key)
        current = loader(*key)
        digest = _digest(current)
        _require(digest not in digests, "CAMPAIGN_CHAIN_REPEATED_STATE")
        digests.add(digest)
        if index == 0:
            latest = verify_campaign(source, queue, current, loader,
                                     expected_cases=expected_cases,
                                     expected_segments=expected_segments)
            _require(current["previous_campaign_sha256"] is None and
                     current["batch_entries"] == [],
                     "CAMPAIGN_CHAIN_GENESIS_NOT_EMPTY")
        else:
            _require(current["previous_campaign_sha256"] == prev_digest,
                     "CAMPAIGN_CHAIN_BROKEN_LINK")
            latest = verify_campaign_transition(
                source, queue, prev, current, loader,
                expected_cases=expected_cases,
                expected_segments=expected_segments)
            transitions[latest["transition_kind"]] += 1
        prev = current
        prev_digest = digest
    final_ref = chain["manifests"][-1]
    return {
        "status": "V46_PRIVATE_CAMPAIGN_CHAIN_ATTESTED_NOT_APPROVED",
        "chain_sha256": sha256(canonical_bytes(chain)).hexdigest(),
        "manifest_count": len(chain["manifests"]),
        "transition_counts": transitions,
        "final_campaign_filename": final_ref["filename"],
        "final_campaign_file_sha256": final_ref["file_sha256"],
        "final_campaign_canonical_sha256": prev_digest,
        "registered_batch_count": latest["registered_batch_count"],
        "registered_case_count": latest["registered_case_count"],
        "reviewed_case_count": latest["reviewed_case_count"],
        "historical_writes_authorized": 0,
        "migration_authorized": False,
        "database_mutated": False,
        "campaign_head_published": False,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-dir", type=Path, required=True)
    p.add_argument("--source-report", type=Path, required=True)
    p.add_argument("--expected-report-sha256", required=True)
    p.add_argument("--private-queue", type=Path, required=True)
    p.add_argument("--expected-queue-sha256", required=True)
    p.add_argument("--chain-file", type=Path, required=True)
    p.add_argument("--expected-chain-sha256", required=True)
    args = p.parse_args()
    try:
        _require(args.source_report.parent == args.private_dir and
                 args.private_queue.parent == args.private_dir and
                 args.chain_file.parent == args.private_dir,
                 "CAMPAIGN_CHAIN_INPUT_DIRECTORY")
        def load(name: str, digest: str) -> dict:
            _require(_name(name) and _sha(digest), "CAMPAIGN_CHAIN_FILE_REFERENCE")
            return json.loads(read_pinned_private(
                args.private_dir / name, digest))
        source = json.loads(read_pinned_private(
            args.source_report, args.expected_report_sha256))
        queue = json.loads(read_pinned_private(
            args.private_queue, args.expected_queue_sha256))
        chain = json.loads(read_pinned_private(
            args.chain_file, args.expected_chain_sha256))
        result = verify_campaign_chain(source, queue, chain, load)
    except Exception:
        print("BLOCKED=PRIVATE_CAMPAIGN_CHAIN_ATTESTATION_FAILED")
        return 2
    # Only aggregate progress and pinned digests, never Case identifiers.
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
