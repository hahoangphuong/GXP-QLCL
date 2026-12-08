"""V56 inspect only frozen date structure; never approve source evidence."""
from copy import deepcopy
from hashlib import sha256

import pytest

from test_prepare_legacy_period_pending_worklist import _context
from tools.prepare_legacy_period_pending_worklist import build_pending_worklist
from tools.prepare_legacy_period_evidence_intake import prepare_intake
from tools.inspect_legacy_multivisit_evidence_gaps import (
    _dates, inspect_multivisit,
)
from tools.build_legacy_period_private_review_queue import canonical_bytes


def test_v56_extracts_only_valid_iso_dates_and_no_identifiers():
    assert _dates({"date": "2020-02-29",
                   "note": "Case uuid 1234, 2020-02-30 invalid"}) == ["2020-02-29"]
    assert _dates({"case_id": "2010-01-01", "reviewer": "2020-10-10"}) == []


def test_v56_full_real_scope_guard_rejects_synthetic_one_case(tmp_path):
    source, queue, chain, head, handoff, load = _context(tmp_path)
    worklist, _ = build_pending_worklist(
        source, queue, chain, head, handoff, load,
        review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
        expected_cases=1, expected_segments=2)
    rawsha = sha256(canonical_bytes(worklist) + b"\n").hexdigest()
    blank, _ = prepare_intake(worklist, rawsha)
    with pytest.raises(ValueError, match="V56_FROZEN_MULTIVISIT_SCOPE"):
        inspect_multivisit(
            source, queue, chain, head, handoff, worklist, blank, load,
            rawsha, expected_cases=1, expected_segments=2)
    forged = deepcopy(worklist)
    forged["pending"][0]["source_visits_count"] = 100
    with pytest.raises(ValueError, match="V49_HANDOFF|V51_WORKLIST_CONTENT_DRIFT"):
        inspect_multivisit(
            source, queue, chain, head, handoff, forged, blank, load,
            rawsha, expected_cases=1, expected_segments=2)
