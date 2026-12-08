"""V53 manual evidence intake conversion: never synthesize reviews."""
from copy import deepcopy
from hashlib import sha256

import pytest

from test_prepare_legacy_period_pending_worklist import _context
from tools.prepare_legacy_period_pending_worklist import build_pending_worklist
from tools.prepare_legacy_period_evidence_intake import prepare_intake
from tools.advance_legacy_period_review_case import prepare_review_update
from tools.prepare_legacy_period_human_intake_additions import prepare_additions
from tools.build_legacy_period_private_review_queue import canonical_bytes


def _sample(tmp_path):
    source, queue, chain, head, handoff, loader = _context(tmp_path)
    worklist, _ = build_pending_worklist(
        source, queue, chain, head, handoff, loader,
        review_group="REVIEW_MULTIVISIT_SEQUENCE", offset=0,
        expected_cases=1, expected_segments=2)
    sha = sha256(canonical_bytes(worklist) + b"\n").hexdigest()
    blank, _ = prepare_intake(worklist, sha)
    campaign = loader(head["campaign_filename"], head["campaign_file_sha256"])
    window = campaign["batch_entries"][0]
    batch = loader(window["batch_filename"], window["batch_file_sha256"])
    register = loader(window["register_filename"], window["register_file_sha256"])
    completed = deepcopy(blank)
    row = completed["cases"][0]
    row.update({
        "reviewer_reference": "Human QLCL Reviewer 001",
        "reviewed_on": "2026-12-08",
        "conclusion": "INSUFFICIENT_EVIDENCE",
        "rationale": "Chưa có hồ sơ đủ tin cậy để xác minh từng ngày kiểm tra tại cơ sở.",
        "evidence": [{"type": "INSPECTION_DECISION", "reference": "QD-001",
                      "location": "Archive-001", "observed_on": "2015-09-03"}],
        "evidence_ownership_confirmed": True,
        "minutes_date_checked_separately": True,
    })
    return source, queue, chain, head, handoff, loader, worklist, sha, blank, completed, batch, register


def _convert(ctx):
    source, queue, _, _, _, _, worklist, sha, blank, completed, batch, register = ctx
    return prepare_additions(
        source, queue, batch, register, worklist, sha, blank, completed,
        expected_cases=1, expected_segments=2)


def test_v53_manual_entry_converts_only_human_filled_fields(tmp_path):
    ctx = _sample(tmp_path)
    additions, receipt = _convert(ctx)
    assert receipt["new_human_review_count"] == 1
    assert receipt["resulting_review_count"] == 1
    assert receipt["human_conclusions_generated"] is False
    assert receipt["head_published"] is False
    assert receipt["database_mutated"] is False
    assert receipt["historical_writes_authorized"] == 0
    entry = additions["entries"][0]
    assert entry["reviewer_reference"] == "Human QLCL Reviewer 001"
    assert entry["migration_decision"] == "DO_NOT_MIGRATE"
    assert entry["historical_write_authorized"] is False
    assert "minutes_date_checked_separately" not in entry
    assert "case-800" not in str(receipt)


@pytest.mark.parametrize("field,value,code", [
    ("case_id", "another-case", "V53_CASE_OWNER_OR_SOURCE_DRIFT"),
    ("frozen_queue_row_sha256", "0"*64, "V53_CASE_OWNER_OR_SOURCE_DRIFT"),
    ("evidence_ownership_confirmed", False, "V53_REVIEWER_ATTESTATIONS_REQUIRED"),
    ("minutes_date_checked_separately", False, "V53_REVIEWER_ATTESTATIONS_REQUIRED"),
    ("reviewer_reference", None, "V53_PARTIAL_REVIEW_NOT_ACCEPTED"),
    ("conclusion", "SOURCE_VISITS_SUPPORTED", "V53_POSITIVE_NEEDS_DISTINCT_DOCUMENT_REFERENCES"),
    ("historical_write_authorized", True, "V53_CASE_OWNER_OR_SOURCE_DRIFT"),
])
def test_v53_rejects_incomplete_or_forged_reviews(tmp_path, field, value, code):
    ctx = list(_sample(tmp_path))
    ctx[9]["cases"][0][field] = value
    with pytest.raises(ValueError, match=code):
        _convert(ctx)


def test_v53_rejects_empty_unreviewed_intake_and_changed_wrapper(tmp_path):
    ctx = list(_sample(tmp_path))
    ctx[9] = deepcopy(ctx[8])
    with pytest.raises(ValueError, match="V53_NO_COMPLETED_HUMAN_REVIEWS"):
        _convert(ctx)
    ctx[9] = deepcopy(ctx[8])
    ctx[9]["review_complete"] = True
    with pytest.raises(ValueError, match="V53_COMPLETED_INTAKE_HEADER_DRIFT"):
        _convert(ctx)


def test_v53_positive_cannot_relabel_one_document_as_two_sources(tmp_path):
    ctx = list(_sample(tmp_path))
    row = ctx[9]["cases"][0]
    row["conclusion"] = "SOURCE_VISITS_SUPPORTED"
    row["evidence"] = [
        {"type": "INSPECTION_DECISION", "reference": "Doc-001",
         "location": "Archive", "observed_on": None},
        {"type": "VISIT_RECORD", "reference": " doc-001 ",
         "location": "Archive", "observed_on": None},
    ]
    with pytest.raises(ValueError, match="V53_POSITIVE_NEEDS_DISTINCT_DOCUMENT_REFERENCES"):
        _convert(ctx)
    row["evidence"][1]["reference"] = "Visit-record-002"
    additions, receipt = _convert(ctx)
    assert receipt["new_human_review_count"] == 1
    assert additions["entries"][0]["conclusion"] == "SOURCE_VISITS_SUPPORTED"


def test_v53_rejects_inserted_extra_case_and_unchanged_completed_header(tmp_path):
    ctx = list(_sample(tmp_path))
    ctx[9]["cases"].append(deepcopy(ctx[9]["cases"][0]))
    with pytest.raises(ValueError, match="V53_COMPLETED_INTAKE_SCHEMA"):
        _convert(ctx)
    # Reuse the same synthetic head; _sample() initializes it exclusively.
    # A second call with the same tmp_path would fail in fixture setup,
    # not in the V53 header-drift guard under test.
    ctx[9]["cases"].pop()
    ctx[9]["current_head_file_sha256"] = "0"*64
    with pytest.raises(ValueError, match="V53_COMPLETED_INTAKE_HEADER_DRIFT"):
        _convert(ctx)
