"""V52 blank, byte-pinned evidence intake cannot become fabricated V41 review."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from test_prepare_legacy_period_pending_worklist import _context
from tools.prepare_legacy_period_pending_worklist import build_pending_worklist
from tools.prepare_legacy_period_evidence_intake import (
    prepare_intake, verify_intake, SCHEMA,
)
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_human_review_register import (
    append_successor,
)


def _ready(tmp_path):
    source, queue, chain, head, handoff, load = _context(tmp_path)
    worklist, _ = build_pending_worklist(
        source, queue, chain, head, handoff, load,
        review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
        expected_cases=1, expected_segments=2)
    raw = canonical_bytes(worklist) + b"\n"
    return source, queue, chain, head, handoff, load, worklist, sha256(raw).hexdigest()


def test_v52_draft_keeps_all_human_evidence_and_findings_blank(tmp_path):
    source, queue, chain, head, handoff, load, worklist, raw_sha = _ready(tmp_path)
    draft, receipt = prepare_intake(worklist, raw_sha)
    assert draft["schema"] == SCHEMA
    assert draft["source_worklist_file_sha256"] == raw_sha
    assert len(draft["cases"]) == 1
    item = draft["cases"][0]
    assert item["reviewer_reference"] is None
    assert item["reviewed_on"] is None
    assert item["conclusion"] is None
    assert item["rationale"] is None
    assert item["evidence"] == []
    assert item["evidence_ownership_confirmed"] is False
    assert item["minutes_date_checked_separately"] is False
    assert item["migration_decision"] == "DO_NOT_MIGRATE"
    assert item["historical_write_authorized"] is False
    assert draft["inspection_date_and_minutes_date_independent"] is True
    assert draft["is_v41_additions"] is False
    assert draft["review_complete"] is False
    assert receipt["pending_case_count"] == 1
    assert receipt["source_segment_count"] == 2
    assert receipt["reviewer_conclusions_generated"] is False
    assert receipt["database_mutated"] is False
    assert "case-800" not in json.dumps(receipt)
    assert verify_intake(worklist, raw_sha, draft) == receipt


def test_v52_draft_cannot_be_used_as_v41_review_additions(tmp_path):
    source, queue, chain, head, handoff, load, worklist, raw_sha = _ready(tmp_path)
    draft, _ = prepare_intake(worklist, raw_sha)
    campaign = load(head["campaign_filename"], head["campaign_file_sha256"])
    window = campaign["batch_entries"][0]
    batch = load(window["batch_filename"], window["batch_file_sha256"])
    original = load(window["register_filename"], window["register_file_sha256"])
    with pytest.raises(ValueError, match="REGISTER_ADDITIONS_INVALID"):
        append_successor(source, queue, batch, original, draft,
                         expected_cases=1, expected_segments=2)
    assert original["entries"] == []


def test_v52_rejects_tampered_template_and_fake_worklist_review(tmp_path):
    *_, worklist, raw_sha = _ready(tmp_path)
    draft, _ = prepare_intake(worklist, raw_sha)
    forged = deepcopy(draft)
    forged["cases"][0]["conclusion"] = "SOURCE_VISITS_SUPPORTED"
    forged["cases"][0]["evidence"] = [
        {"type": "VISIT_RECORD", "reference": "Made up",
         "location": "None", "observed_on": None}]
    with pytest.raises(ValueError, match="V52_INTAKE_CONTENT_DRIFT"):
        verify_intake(worklist, raw_sha, forged)
    fabricated = deepcopy(worklist)
    fabricated["pending"][0]["evidence_collected"] = True
    with pytest.raises(ValueError, match="V52_WORKLIST_UNREVIEWED_ONLY"):
        prepare_intake(fabricated, raw_sha)
    extra = deepcopy(draft)
    extra["cases"][0]["approved"] = True
    with pytest.raises(ValueError, match="V52_INTAKE_SCHEMA"):
        verify_intake(worklist, raw_sha, extra)


def test_v55_remaining_pending_after_first_genuine_review_is_supported(tmp_path):
    # A V51 worklist can legitimately have reviewed_count>0 after V50
    # publishes the previous batch review. V52 must still prepare a new
    # blank intake for only the remaining pending Cases, without refilling
    # already reviewed Cases. Full provenance is verified by V51/V53.
    from copy import deepcopy
    from test_prepare_legacy_period_pending_worklist import _context
    from tools.prepare_legacy_period_pending_worklist import build_pending_worklist
    from tools.prepare_legacy_period_evidence_intake import prepare_intake
    from hashlib import sha256
    from tools.build_legacy_period_private_review_queue import canonical_bytes
    source, queue, chain, head, handoff, load = _context(tmp_path)
    worklist, _ = build_pending_worklist(
        source, queue, chain, head, handoff, load,
        review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
        expected_cases=1, expected_segments=2)
    later = deepcopy(worklist)
    later["reviewed_count"] = 1
    later["pending"][0]["legacy_inspection_id"] = 321
    raw_sha = sha256(canonical_bytes(later) + b"\n").hexdigest()
    draft, receipt = prepare_intake(later, raw_sha)
    assert receipt["pending_case_count"] == 1
    assert draft["cases"][0]["legacy_inspection_id"] == 321
    assert draft["cases"][0]["reviewer_reference"] is None
    assert draft["cases"][0]["conclusion"] is None
    assert draft["is_v41_additions"] is False
    assert draft["historical_writes_authorized"] == 0
    too_many = deepcopy(later)
    too_many["reviewed_count"] = 60
    with pytest.raises(ValueError, match="V52_UNVERIFIED_WORKLIST_STRUCTURE"):
        prepare_intake(too_many, raw_sha)
    invalid = deepcopy(later)
    invalid["reviewed_count"] = True
    with pytest.raises(ValueError, match="V52_UNVERIFIED_WORKLIST_STRUCTURE"):
        prepare_intake(invalid, raw_sha)
