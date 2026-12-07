"""Positive and negative source-ownership regression for the no-write period plan."""
from datetime import date

import pytest

from tools.plan_inspection_period_segment_reconciliation import plan_segments


def _source(value="20-21/10/2011", legacy_id=41):
    return {"__source_ktra": {"ID": str(legacy_id), "Ngày K.tra": value,
                              "Q. định": "01/QD", "B. bản": "22/10/2011"}}


def _case(*, start=None, end=None, segments=None, state=None, legacy_id=41, outcomes=True):
    outcome = {"id": "outcome-41", "inspected_on": start, "inspected_to_on": end,
               "inspection_period_state": state, "inspection_period_segments": segments or []}
    return {"id": "case-41", "legacy_inspection_id": legacy_id,
            "legacy_lineage": [], "outcome": outcome if outcomes else {},
            "outcomes": [outcome] if outcomes else []}


def _status(row=None, owner=None):
    return plan_segments([_source() if row is None else row],
                         [_case() if owner is None else owner])["records"][0]["status"]


def test_source_verified_range_and_existing_start_only():
    assert _status(owner=_case(start=date(2011, 10, 20))) == "CANDIDATE_SINGLE_SOURCE_VERIFIED"
    plan = plan_segments([_source()], [_case(start=date(2011, 10, 20),
                                             end=date(2011, 10, 21))])
    assert plan["database_mutated"] is False
    assert plan["summary"]["segment_insert_candidates"] == 1
    assert plan["records"][0]["source_visits"] == [
        {"ordinal": 1, "started_on": "2011-10-20", "ended_on": "2011-10-21"}]


def test_multiple_visits_never_collapse_into_range():
    row = _source("20/10/2011; 23-24/10/2011")
    plan = plan_segments([row], [_case()])
    assert plan["records"][0]["status"] == "CANDIDATE_MULTI_SOURCE_VERIFIED"
    assert len(plan["records"][0]["source_visits"]) == 2
    assert _status(row, _case(start=date(2011, 10, 20))) == "BLOCKED_MULTI_WITH_SCALAR"


def test_existing_segments_noop_or_conflict():
    segment = [{"ordinal": 1, "started_on": date(2011, 10, 20),
                "ended_on": date(2011, 10, 21)}]
    assert _status(owner=_case(segments=segment, start=date(2011, 10, 20),
                               end=date(2011, 10, 21), state="KNOWN")) == "ALREADY_MATCHES"
    segment[0]["ended_on"] = date(2011, 10, 22)
    assert _status(owner=_case(segments=segment, start=date(2011, 10, 20),
                               end=date(2011, 10, 21), state="KNOWN")) == "CONFLICT_CANONICAL_SEGMENTS"


@pytest.mark.parametrize("value", ["", "???", "-", "Xét hồ sơ", "24-01/2018"])
def test_unknown_source_blocks_scalar_rescue(value):
    assert _status(_source(value), _case(start=date(2011, 10, 20))) == "BLOCKED_SOURCE_UNRESOLVED"


def test_no_decision_or_minutes_used_as_day():
    assert _status(_source("")) == "BLOCKED_SOURCE_UNRESOLVED"


def test_conflicting_scalar_does_not_qualify():
    assert _status(owner=_case(start=date(2011, 10, 22))) == "CONFLICT_SCALAR_DATE"
    assert _status(owner=_case(start=date(2011, 10, 20),
                               end=date(2011, 10, 22))) == "CONFLICT_SCALAR_DATE"


def test_owner_identity_cardinality_and_source_state_gates():
    assert _status(owner=_case(outcomes=False)) == "BLOCKED_OUTCOME_CARDINALITY"
    assert _status(owner=_case(state="UNRESOLVED")) == "BLOCKED_SOURCE_OWNED_STATE"
    assert _status(owner=_case(legacy_id=99)) == "BLOCKED_CASE_IDENTITY"


def test_duplicate_source_id_fails_closed():
    with pytest.raises(ValueError, match="duplicate"):
        plan_segments([_source(), _source()], [_case()])


def test_invalid_current_segments_fail_closed():
    current = [{"ordinal": 1, "started_on": date(2011, 10, 22),
                "ended_on": date(2011, 10, 20)}]
    assert _status(owner=_case(segments=current)) == "BLOCKED_INVALID_CANONICAL_SEGMENT"

def test_existing_segments_with_scalar_or_state_drift_are_never_noop():
    segment = [{"ordinal": 1, "started_on": date(2011, 10, 20),
                "ended_on": date(2011, 10, 21)}]
    assert _status(owner=_case(segments=segment, state="KNOWN")) == "BLOCKED_SCALAR_SEGMENT_DRIFT"
    assert _status(owner=_case(segments=segment, start=date(2011, 10, 20),
                               end=date(2011, 10, 21))) == "BLOCKED_SEGMENT_STATE_DRIFT"
    multiple = [{"ordinal": 1, "started_on": date(2011, 10, 20),
                 "ended_on": date(2011, 10, 20)},
                {"ordinal": 2, "started_on": date(2011, 10, 23),
                 "ended_on": date(2011, 10, 24)}]
    row = _source("20/10/2011; 23-24/10/2011")
    assert _status(row, _case(segments=multiple, state="KNOWN")) == "ALREADY_MATCHES"
    assert _status(row, _case(segments=multiple, state="KNOWN",
                              start=date(2011, 10, 20))) == "BLOCKED_SCALAR_SEGMENT_DRIFT"

def test_bulk_projection_reads_four_owner_tables_without_n_plus_one():
    from types import SimpleNamespace
    from tools.plan_inspection_period_segment_reconciliation import _bulk_case_projection

    class Session:
        def __init__(self):
            self.calls = 0
            self.case = SimpleNamespace(id="case-41", legacy_inspection_id=41)
            self.outcome = SimpleNamespace(id="outcome-41", case_id="case-41",
                                           inspected_on=date(2011, 10, 20),
                                           inspected_to_on=date(2011, 10, 21),
                                           inspection_period_state="KNOWN")
            self.visit = SimpleNamespace(inspection_outcome_id="outcome-41",
                                         ordinal=1, started_on=date(2011, 10, 20),
                                         ended_on=date(2011, 10, 21))

        def scalars(self, query):
            result = [[self.case], [], [self.outcome], [self.visit]][self.calls]
            self.calls += 1
            return result

    session = Session()
    result = _bulk_case_projection(session)
    assert session.calls == 4
    assert len(result) == 1
    assert result[0]["legacy_inspection_id"] == 41
    assert result[0]["outcomes"][0]["inspection_period_segments"] == [
        {"ordinal": 1, "started_on": date(2011, 10, 20),
         "ended_on": date(2011, 10, 21)}]


def test_historical_end_as_start_is_diagnostic_only_not_auto_eligible():
    # Source 26-27 Aug and a legacy scalar containing 27 Aug (real corpus shape).
    plan = plan_segments([_source("26-27/08/2016")],
                         [_case(start=date(2016, 8, 27))])
    rec = plan["records"][0]
    assert rec["status"] == "CONFLICT_SCALAR_DATE"
    assert rec["scalar_conflict_morphology"] == "SCALAR_START_EQUALS_SOURCE_END"
    assert plan["summary"]["scalar_conflict_morphology"] == {
        "SCALAR_START_EQUALS_SOURCE_END": 1}
    assert plan["summary"]["segment_insert_candidates"] == 0
    assert rec["source_visits"] == [{
        "ordinal": 1, "started_on": "2016-08-26",
        "ended_on": "2016-08-27",
    }]


def test_scalar_outside_source_range_is_not_misclassified_as_end_as_start():
    plan = plan_segments([_source("11-12/03/2016")],
                         [_case(start=date(2016, 3, 25))])
    assert plan["records"][0]["status"] == "CONFLICT_SCALAR_DATE"
    assert plan["records"][0]["scalar_conflict_morphology"] == (
        "SCALAR_START_DIFFERENT_END_NULL")
    assert plan["summary"]["segment_insert_candidates"] == 0


def test_scalar_end_mismatch_is_blocked_even_if_start_matches_source():
    plan = plan_segments([_source("20-21/10/2011")],
                         [_case(start=date(2011, 10, 20),
                                end=date(2011, 10, 22))])
    assert plan["records"][0]["status"] == "CONFLICT_SCALAR_DATE"
    assert plan["records"][0]["scalar_conflict_morphology"] == (
        "SCALAR_END_DIFFERENT")


def test_end_as_start_diagnosis_does_not_apply_to_single_day():
    plan = plan_segments([_source("27/08/2016")],
                         [_case(start=date(2016, 8, 27))])
    assert plan["records"][0]["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED"
    assert "scalar_conflict_morphology" not in plan["records"][0]
