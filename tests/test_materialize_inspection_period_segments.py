"""Admission and transactional isolation tests for future approved migration."""
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace

import pytest

from tools import materialize_inspection_period_segments as writer
from tools.plan_inspection_period_segment_reconciliation import plan_segments


def _source(value="20-21/10/2011"):
    return {"__source_ktra": {"ID": "41", "Ngày K.tra": value}}


def _case(start=None, end=None, state=None, segments=None):
    outcome = {"id": "outcome-41", "inspected_on": start, "inspected_to_on": end,
               "inspection_period_state": state, "inspection_period_segments": segments or []}
    return {"id": "case-41", "legacy_inspection_id": 41, "legacy_lineage": [],
            "outcomes": [outcome], "outcome": outcome}


class _FakeResult:
    def all(self):
        return []


class _Session:
    def __init__(self):
        self.case = SimpleNamespace(id="case-41", legacy_inspection_id=41)
        self.outcome = SimpleNamespace(id="outcome-41", case_id="case-41",
                                       inspected_on=None, inspected_to_on=None,
                                       inspection_period_state=None)
        self.mapping = SimpleNamespace(
            legacy_id="41", target_table="case", target_entity_id="case-41")
        self.existing_segments = []
        self.no_autoflush = nullcontext()
        self.added = []
        self.flush_calls = []
        self.commit_calls = 0

    def scalar(self, query):
        # The owner first selects Case, then the corresponding Outcome.
        if not hasattr(self, "_selected_case"):
            self._selected_case = True
            return self.case
        if self.case.legacy_inspection_id is None and not hasattr(
            self, "_selected_mapping"
        ):
            self._selected_mapping = True
            return self.mapping
        return self.outcome

    def scalars(self, query):
        return self.existing_segments

    def add(self, item):
        self.added.append(item)

    def flush(self, objects):
        self.flush_calls.append(list(objects))

    def commit(self):
        self.commit_calls += 1


def _approved(source, owner=None):
    return plan_segments([source], [owner or _case()])


def test_locked_writer_stages_single_visit_without_outer_commit(monkeypatch):
    source = _source()
    plan = _approved(source)
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection", lambda session, legacy_id: [_case()])
    result = writer.materialize_approved_periods(
        session, audited_legacy_rows=[source], approved_legacy_ids={41},
        expected_plan=plan)
    assert result == {"visits_inserted": 1, "outcomes_updated": 1, "already_materialized": 0}
    assert session.outcome.inspected_on == date(2011, 10, 20)
    assert session.outcome.inspected_to_on == date(2011, 10, 21)
    assert session.outcome.inspection_period_state == "KNOWN"
    assert len(session.added) == 1
    assert session.added[0].ordinal == 1
    assert session.flush_calls == [[session.outcome, *session.added]]
    assert session.commit_calls == 0


def test_multiple_source_visits_keep_distinct_ordinals_and_null_scalars(monkeypatch):
    source = _source("20/10/2011; 23-24/10/2011")
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection", lambda session, legacy_id: [_case()])
    report = writer.materialize_approved_periods(
        session, audited_legacy_rows=[source],
        approved_legacy_ids={41}, expected_plan=_approved(source))
    assert report["visits_inserted"] == 2
    assert [(item.ordinal, item.started_on, item.ended_on) for item in session.added] == [
        (1, date(2011, 10, 20), date(2011, 10, 20)),
        (2, date(2011, 10, 23), date(2011, 10, 24)),
    ]
    assert session.outcome.inspected_on is None
    assert session.outcome.inspected_to_on is None
    assert session.commit_calls == 0


def test_rerun_after_exact_source_materialization_does_not_write(monkeypatch):
    source = _source()
    plan = _approved(source)
    already = _case(start=date(2011, 10, 20), end=date(2011, 10, 21),
                    state="KNOWN", segments=[{"ordinal": 1, "started_on": date(2011, 10, 20),
                                              "ended_on": date(2011, 10, 21)}])
    session = _Session()
    session.outcome.inspected_on = date(2011, 10, 20)
    session.outcome.inspected_to_on = date(2011, 10, 21)
    session.outcome.inspection_period_state = "KNOWN"
    session.existing_segments = [SimpleNamespace(
        ordinal=1, started_on=date(2011, 10, 20),
        ended_on=date(2011, 10, 21))]
    monkeypatch.setattr(writer, "_locked_case_projection", lambda session, legacy_id: [already])
    report = writer.materialize_approved_periods(session, audited_legacy_rows=[source],
                   approved_legacy_ids={41}, expected_plan=plan)
    assert report["already_materialized"] == 1
    assert not session.flush_calls and not session.added
    assert session.commit_calls == 0


@pytest.mark.parametrize("changed_owner", [
    _case(start=date(2011, 10, 22)),
    _case(state="UNRESOLVED"),
    _case(segments=[{"ordinal": 1, "started_on": date(2011, 10, 20),
                     "ended_on": date(2011, 10, 22)}]),
])
def test_changed_state_between_plan_and_write_fails_closed(monkeypatch, changed_owner):
    source = _source()
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection", lambda session, legacy_id: [changed_owner])
    with pytest.raises(writer.PeriodMaterializationConflict):
        writer.materialize_approved_periods(session, audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=_approved(source))
    assert not session.added and not session.flush_calls


def test_explicit_approved_cohort_and_population_required():
    source = _source()
    session = _Session()
    with pytest.raises(writer.PeriodMaterializationConflict, match="explicit"):
        writer.materialize_approved_periods(session, audited_legacy_rows=[source],
            approved_legacy_ids=set(), expected_plan=_approved(source))
    with pytest.raises(writer.PeriodMaterializationConflict, match="populations"):
        writer.materialize_approved_periods(session, audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=_approved(source, _case()).copy() | {"records": []})


def test_legacy_unknown_source_cannot_be_migrated():
    source = _source("???")
    with pytest.raises(writer.PeriodMaterializationConflict, match="unqualified"):
        writer.materialize_approved_periods(_Session(), audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=_approved(source))


def test_writer_must_not_overwrite_legacy_scalar_equal_to_source_end(monkeypatch):
    source = _source("26-27/08/2016")
    owner = _case(start=date(2016, 8, 27))
    report = plan_segments([source], [owner])
    assert report["records"][0]["scalar_conflict_morphology"] == (
        "SCALAR_START_EQUALS_SOURCE_END")
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection", lambda session, legacy_id: [owner])
    with pytest.raises(writer.PeriodMaterializationConflict, match="unqualified"):
        writer.materialize_approved_periods(session, audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=report)
    assert not session.added and not session.flush_calls
    assert session.commit_calls == 0


def test_writer_must_not_overwrite_legacy_scalar_outside_source_interval(monkeypatch):
    source = _source("11-12/03/2016")
    owner = _case(start=date(2016, 3, 25))
    report = plan_segments([source], [owner])
    assert report["records"][0]["scalar_conflict_morphology"] == (
        "SCALAR_START_DIFFERENT_END_NULL")
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection", lambda session, legacy_id: [owner])
    with pytest.raises(writer.PeriodMaterializationConflict, match="unqualified"):
        writer.materialize_approved_periods(session, audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=report)
    assert not session.added and not session.flush_calls
    assert session.commit_calls == 0


def test_same_candidate_status_with_changed_scalar_fails_closed(monkeypatch):
    source = _source()
    # Both NULL and matching-start/NULL are the same candidate status, yet
    # they are not the same observed state at the time of source approval.
    approved = _approved(source, _case())
    current = _case(start=date(2011, 10, 20))
    assert approved["records"][0]["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED"
    assert _approved(source, current)["records"][0]["status"] == approved["records"][0]["status"]
    session = _Session()
    # The identity-map projection is a separate read. Simulate the changed
    # value on the ACTUAL row returned by the fresh SELECT ... FOR UPDATE.
    session.outcome.inspected_on = date(2011, 10, 20)
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [current])
    with pytest.raises(writer.PeriodMaterializationConflict,
                       match="scalar evidence drifted"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=approved)
    assert session.added == []
    assert session.flush_calls == []
    assert session.commit_calls == 0


def test_missing_approved_scalar_evidence_fails_closed(monkeypatch):
    source = _source()
    approved = _approved(source)
    del approved["records"][0]["observed_scalar_start"]
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [_case()])
    with pytest.raises(writer.PeriodMaterializationConflict,
                       match="approved scalar evidence missing"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source],
            approved_legacy_ids={41}, expected_plan=approved)
    assert not session.flush_calls
    assert session.commit_calls == 0


def test_legacy_map_only_owner_can_stage_under_locked_mapping(monkeypatch):
    source = _source()
    mapped = _case()
    mapped["legacy_inspection_id"] = None
    mapped["legacy_lineage"] = [{
        "entity_type": "case", "legacy_id": "41",
        "target_table": "case", "target_entity_id": "case-41",
    }]
    plan = _approved(source, mapped)
    assert plan["records"][0]["status"] == "CANDIDATE_SINGLE_SOURCE_VERIFIED"
    session = _Session()
    session.case.legacy_inspection_id = None
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [mapped])
    result = writer.materialize_approved_periods(
        session, audited_legacy_rows=[source], approved_legacy_ids={41},
        expected_plan=plan)
    assert result["visits_inserted"] == 1
    assert session.commit_calls == 0


def test_legacy_map_only_owner_rejects_missing_locked_mapping(monkeypatch):
    source = _source()
    mapped = _case()
    mapped["legacy_inspection_id"] = None
    mapped["legacy_lineage"] = [{
        "entity_type": "case", "legacy_id": "41",
        "target_table": "case", "target_entity_id": "case-41",
    }]
    session = _Session()
    session.case.legacy_inspection_id = None
    session.mapping = None
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [mapped])
    with pytest.raises(writer.PeriodMaterializationConflict, match="lineage"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source], approved_legacy_ids={41},
            expected_plan=_approved(source, mapped))
    assert not session.flush_calls


def test_cached_planner_scalar_must_match_fresh_locked_row(monkeypatch):
    source = _source()
    session = _Session()
    session.outcome.inspected_on = date(2011, 10, 20)
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [_case()])
    with pytest.raises(writer.PeriodMaterializationConflict,
                       match="scalar evidence drifted"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source], approved_legacy_ids={41},
            expected_plan=_approved(source))
    assert not session.added
    assert not session.flush_calls


def test_idempotent_status_must_recheck_fresh_locked_segments(monkeypatch):
    source = _source()
    existing = _case(
        start=date(2011, 10, 20), end=date(2011, 10, 21), state="KNOWN",
        segments=[{"ordinal": 1, "started_on": date(2011, 10, 20),
                   "ended_on": date(2011, 10, 21)}])
    session = _Session()
    session.outcome.inspected_on = date(2011, 10, 20)
    session.outcome.inspected_to_on = date(2011, 10, 21)
    session.outcome.inspection_period_state = "KNOWN"
    session.existing_segments = [SimpleNamespace(
        ordinal=1, started_on=date(2011, 10, 20),
        ended_on=date(2011, 10, 22))]
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [existing])
    with pytest.raises(writer.PeriodMaterializationConflict,
                       match="already materialized state drifted"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source], approved_legacy_ids={41},
            expected_plan=_approved(source))
    assert not session.flush_calls


def test_direct_case_identity_rechecked_after_cached_projection(monkeypatch):
    source = _source()
    session = _Session()
    session.case.legacy_inspection_id = 99
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [_case()])
    with pytest.raises(writer.PeriodMaterializationConflict, match="Case identity"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source], approved_legacy_ids={41},
            expected_plan=_approved(source))
    assert not session.added and not session.flush_calls


def test_idempotent_cached_projection_cannot_override_state_drift(monkeypatch):
    source = _source()
    projection = _case(
        start=date(2011, 10, 20), end=date(2011, 10, 21),
        state="KNOWN", segments=[{
            "ordinal": 1, "started_on": date(2011, 10, 20),
            "ended_on": date(2011, 10, 21),
        }])
    session = _Session()
    session.outcome.inspected_on = date(2011, 10, 20)
    session.outcome.inspected_to_on = date(2011, 10, 21)
    session.outcome.inspection_period_state = "PENDING_INPUT"
    session.existing_segments = [SimpleNamespace(
        ordinal=1, started_on=date(2011, 10, 20),
        ended_on=date(2011, 10, 21))]
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [projection])
    with pytest.raises(writer.PeriodMaterializationConflict,
                       match="already materialized state drifted"):
        writer.materialize_approved_periods(
            session, audited_legacy_rows=[source], approved_legacy_ids={41},
            expected_plan=_approved(source))
    assert not session.added and not session.flush_calls


def test_stale_candidate_projection_does_not_fake_locked_row_drift(monkeypatch):
    source = _source()
    approved = _approved(source)
    # The projection has source-start instead of NULL, but the freshly
    # locked Outcome still has the approved NULL/NULL values.
    stale = _case(start=date(2011, 10, 20))
    session = _Session()
    monkeypatch.setattr(writer, "_locked_case_projection",
                        lambda session, legacy_id: [stale])
    result = writer.materialize_approved_periods(
        session, audited_legacy_rows=[source],
        approved_legacy_ids={41}, expected_plan=approved)
    assert result["visits_inserted"] == 1
    assert session.outcome.inspected_to_on == date(2011, 10, 21)
    assert session.commit_calls == 0
