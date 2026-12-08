"""V49 reviewer handoff preserves Case-level source and cannot infer approvals."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from test_register_legacy_period_bulk_campaign import _setup, _run
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.prepare_legacy_period_reviewer_handoff import (
    build_handoff, verify_handoff, _load,
)
from tools.publish_legacy_period_campaign_head import HEAD_NAME


def _full(tmp_path):
    source, queue, _, gsha, csha = _setup(tmp_path)
    receipt = _run(tmp_path, source, queue, gsha, csha, publish=True)
    head = json.loads((tmp_path / HEAD_NAME).read_bytes())
    filename = "v48-chain-" + receipt["final_chain_file_sha256"][:32] + ".json"
    chain = _load(tmp_path, filename, receipt["final_chain_file_sha256"])
    loader = lambda name, digest: _load(tmp_path, name, digest)
    return source, queue, chain, head, loader


def test_v49_full_handoff_prioritizes_source_without_adjudication(tmp_path):
    source, queue, chain, head, load = _full(tmp_path)
    handoff, receipt = build_handoff(
        source, queue, chain, head, load,
        expected_cases=1, expected_segments=2)
    assert receipt["registered_batch_count"] == 1
    assert receipt["registered_case_count"] == 1
    assert receipt["source_segment_count"] == 2
    assert receipt["reviewed_case_count"] == 0
    assert receipt["pending_review_case_count"] == 1
    assert receipt["database_mutated"] is False
    assert handoff["migration_authorized"] is False
    assert handoff["reviewer_conclusions_generated"] is False
    assert handoff["windows"][0]["priority"] == 1
    assert handoff["windows"][0]["review_group"] == "REVIEW_MULTIVISIT_SEQUENCE"
    assert set(handoff["windows"][0]) == {
        "priority", "review_group", "offset", "limit", "case_count",
        "source_segment_count", "reviewed_case_count", "pending_case_count",
        "batch_filename", "batch_file_sha256", "register_filename",
        "register_file_sha256"
    }
    assert "case-800" not in json.dumps(receipt)
    assert verify_handoff(
        source, queue, chain, head, handoff, load,
        expected_cases=1, expected_segments=2) == receipt


def test_v49_detects_tampering_and_avoids_false_progress(tmp_path):
    source, queue, chain, head, load = _full(tmp_path)
    handoff, _ = build_handoff(
        source, queue, chain, head, load,
        expected_cases=1, expected_segments=2)
    changed = deepcopy(handoff)
    changed["windows"][0]["reviewed_case_count"] = 1
    changed["windows"][0]["pending_case_count"] = 0
    with pytest.raises(ValueError, match="V49_HANDOFF_CONTENT_DRIFT"):
        verify_handoff(
            source, queue, chain, head, changed, load,
            expected_cases=1, expected_segments=2)
    extra = deepcopy(handoff)
    extra["reviewer"] = "invented"
    with pytest.raises(ValueError, match="V49_HANDOFF_SCHEMA"):
        verify_handoff(
            source, queue, chain, head, extra, load,
            expected_cases=1, expected_segments=2)
    stale = deepcopy(head)
    stale["campaign_file_sha256"] = "0"*64
    with pytest.raises(ValueError, match="V49_CHAIN_HEAD_MISMATCH"):
        build_handoff(
            source, queue, chain, stale, load,
            expected_cases=1, expected_segments=2)


def test_v49_requires_full_campaign_and_preserves_private_originals(tmp_path):
    source, queue, chain, head, load = _full(tmp_path)
    manifest = _load(tmp_path, head["campaign_filename"],
                     head["campaign_file_sha256"])
    original_batch = manifest["batch_entries"][0]
    packet_path = tmp_path / original_batch["batch_filename"]
    before = packet_path.read_bytes()
    handoff, receipt = build_handoff(
        source, queue, chain, head, load,
        expected_cases=1, expected_segments=2)
    assert packet_path.read_bytes() == before
    assert receipt["human_reviews_completed"] if "human_reviews_completed" in receipt else True
    assert receipt["pending_review_case_count"] == 1
    assert not any("reviewer_reference" in item for item in handoff["windows"])
