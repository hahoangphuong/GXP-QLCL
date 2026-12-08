"""V56 inspect only frozen date structure; never approve source evidence."""
from copy import deepcopy
from hashlib import sha256

import pytest

from test_prepare_legacy_period_pending_worklist import _context
from tools.prepare_legacy_period_pending_worklist import build_pending_worklist
from tools.prepare_legacy_period_evidence_intake import prepare_intake
from tools.inspect_legacy_multivisit_evidence_gaps import (
    _dates, inspect_multivisit, classify_visit_calendar,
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


def test_v57_reversed_ordinal_chronology_is_not_mislabelled_overlap():
    visits = [
        {"ordinal": 1, "started_on": "2015-09-03", "ended_on": "2015-09-03"},
        {"ordinal": 2, "started_on": "2013-12-13", "ended_on": "2013-12-13"},
    ]
    result, flags = classify_visit_calendar(visits)
    assert flags == ["VISIT_ORDINAL_REVERSED_CHRONOLOGY"]
    assert result[0]["ordinal"] == 1
    assert result[1]["ordinal"] == 2
    assert result[0]["start"] == "2015-09-03"
    assert result[1]["start"] == "2013-12-13"


@pytest.mark.parametrize("ranges,expected", [
    ([(1, "2024-05-01", "2024-05-03"),
      (2, "2024-05-03", "2024-05-05")],
     ["VISIT_DATE_RANGES_OVERLAP"]),
    ([(1, "2024-05-01", "2024-05-03"),
      (2, "2024-05-02", "2024-05-02")],
     ["VISIT_DATE_RANGES_OVERLAP"]),
    ([(1, "2024-05-01", "2024-05-03"),
      (2, "2024-05-04", "2024-05-05")], []),
    ([(1, "2024-05-01", "2024-05-03"),
      (2, "2024-06-01", "2024-06-02")],
     ["INTER_VISIT_GAP"]),
    ([(1, "2024-05-01", "2024-05-03"),
      (2, "2024-04-30", "2024-05-05")],
     ["VISIT_ORDINAL_REVERSED_CHRONOLOGY"]),
])
def test_v57_calendar_flags_are_disjoint_and_not_adjudications(ranges, expected):
    visits = [{"ordinal": ordinal, "started_on": start, "ended_on": end}
              for ordinal, start, end in ranges]
    _, flags = classify_visit_calendar(visits)
    assert flags == expected


def test_v57_invalid_visit_dates_fail_closed():
    with pytest.raises(ValueError, match="V56_INVALID_VISIT_RANGE"):
        classify_visit_calendar([
            {"ordinal": 1, "started_on": "2024-09-04",
             "ended_on": "2024-09-03"},
            {"ordinal": 2, "started_on": "2024-09-05",
             "ended_on": "2024-09-06"},
        ])
    with pytest.raises(ValueError, match="V56_ORDINAL_DRIFT"):
        classify_visit_calendar([
            {"ordinal": 1, "started_on": "2024-09-01",
             "ended_on": "2024-09-02"},
            {"ordinal": 3, "started_on": "2024-09-03",
             "ended_on": "2024-09-04"},
        ])


def test_v60_legacy_minutes_label_is_canonical_observation_not_snapshot():
    from pathlib import Path
    src = Path("tools/inspect_legacy_multivisit_evidence_gaps.py").read_text(encoding="utf-8")
    assert '"minutes_observation_owner": "CANONICAL_INSPECTION_OUTCOME_MINUTES_RECORDED_ON"' in src
    assert '"snapshot_minutes_raw_compared": False' in src
    assert 'minutes_evidence = classify_minutes_text(record["observed_minutes_before"])' in src
