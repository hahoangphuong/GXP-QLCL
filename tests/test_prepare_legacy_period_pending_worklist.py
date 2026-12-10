"""V51 exact private pending Case worklist, without synthetic approvals."""
from copy import deepcopy
import json

import pytest

from test_prepare_legacy_period_reviewer_handoff import _full
from tools.prepare_legacy_period_reviewer_handoff import build_handoff
from tools.prepare_legacy_period_pending_worklist import (
    build_pending_worklist, verify_pending_worklist,
)


def _context(tmp_path):
    source, queue, chain, head, load = _full(tmp_path)
    handoff, _ = build_handoff(
        source, queue, chain, head, load,
        expected_cases=1, expected_segments=2)
    return source, queue, chain, head, handoff, load


def test_v51_pending_worklist_only_source_pinned_empty_evidence(tmp_path):
    source, queue, chain, head, handoff, load = _context(tmp_path)
    original = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    packet, receipt = build_pending_worklist(
        source, queue, chain, head, handoff, load,
        review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
        expected_cases=1, expected_segments=2)
    assert receipt["pending_case_count"] == 1
    assert receipt["reviewed_case_count"] == 0
    assert receipt["source_segment_count"] == 2
    assert receipt["conclusions_generated"] is False
    assert receipt["database_mutated"] is False
    assert receipt["historical_writes_authorized"] == 0
    assert packet["pending"][0]["evidence_collected"] is False
    assert packet["pending"][0]["reviewer_conclusion"] is None
    assert packet["pending"][0]["source_visits_count"] == 2
    assert "case-800" not in json.dumps(receipt)
    assert verify_pending_worklist(
        source, queue, chain, head, handoff, packet, load,
        expected_cases=1, expected_segments=2) == receipt
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == original


def test_v51_worklist_tampering_and_stale_head_are_rejected(tmp_path):
    source, queue, chain, head, handoff, load = _context(tmp_path)
    packet, _ = build_pending_worklist(
        source, queue, chain, head, handoff, load,
        review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
        expected_cases=1, expected_segments=2)
    fake = deepcopy(packet)
    fake["pending"][0]["evidence_collected"] = True
    fake["pending"][0]["reviewer_conclusion"] = "SOURCE_VISITS_SUPPORTED"
    with pytest.raises(ValueError, match="V51_WORKLIST_CONTENT_DRIFT"):
        verify_pending_worklist(
            source, queue, chain, head, handoff, fake, load,
            expected_cases=1, expected_segments=2)
    extra = deepcopy(packet)
    extra["pending"][0]["reviewer_reference"] = "Forged"
    with pytest.raises(ValueError, match="V51_WORKLIST_SCHEMA"):
        verify_pending_worklist(
            source, queue, chain, head, handoff, extra, load,
            expected_cases=1, expected_segments=2)
    with pytest.raises(ValueError, match="V51_WINDOW_NOT_REGISTERED"):
        build_pending_worklist(
            source, queue, chain, head, handoff, load,
            review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=60,
            expected_cases=1, expected_segments=2)
    badhead = deepcopy(head)
    badhead["campaign_file_sha256"] = "0"*64
    with pytest.raises(ValueError, match="V49_CHAIN_HEAD_MISMATCH"):
        build_pending_worklist(
            source, queue, chain, badhead, handoff, load,
            review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
            expected_cases=1, expected_segments=2)
