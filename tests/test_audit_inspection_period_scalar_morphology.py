"""Read-only scalar provenance diagnostics: positive and negative regressions."""
from datetime import date

import pytest

from tools.audit_inspection_period_scalar_morphology import (
    SQL, analyze, classify_scalar, fetch_rehearsal_rows,
)
from backend.app.domain.inspection_periods import parse_legacy_inspection_periods


def _source(id, day, submitted="", assessed=""):
    return {"__source_ktra": {
        "ID": str(id),
        "Ngày K.tra": day,
        "Ngày nộp": submitted,
        "Ngày thẩm định": assessed,
    }}


def _db(id, start=None, end=None):
    return {"id": id, "start": start, "end": end, "state": None}


def test_real_end_as_start_morphology_stays_diagnostic_only():
    result = analyze([_source(1, "26-27/08/2016")], [_db(1, "2016-08-27")])
    assert result["status_counts"] == {"END_AS_START": 1}
    assert result["sample_ids"]["END_AS_START"] == [1]
    assert result["database_mutated"] is False
    assert result["write_eligibility_assessed"] is False


def test_source_outside_date_and_secondary_field_are_not_write_evidence():
    # Legacy scalar 25 March is not a constituent of 11-12 March period.
    rows = [_source(13, "11-12/03/2016", submitted="25/03/2016")]
    outcome = [_db(13, "2016-03-25")]
    result = analyze(rows, outcome)
    assert result["status_counts"] == {"OTHER_START_END_NULL": 1}
    assert result["other_scalar_relation"]["AFTER_SOURCE_END"] == 1
    assert result["secondary_source_date_matches"] == {
        "OTHER_START_END_NULL:MATCH_SUBMITTED_AT": 1
    }
    assert result["write_eligibility_assessed"] is False


def test_missing_source_legacy_id_is_counted_without_inventing_case():
    result = analyze([_source(41, "20-21/10/2011"),
                      _source(42, "")], [_db(41, "2011-10-20")])
    assert result["status_counts"] == {"START_ONLY": 1}
    assert result["source_state_counts"] == {"SOURCE_NOT_IN_DATABASE:MISSING": 1}


def test_single_day_and_multi_visit_never_forced_into_range():
    result = analyze([
        _source(1, "27/08/2016"),
        _source(2, "20/10/2011; 23-24/10/2011"),
    ], [_db(1, "2016-08-27", "2016-08-27"), _db(2)])
    assert result["status_counts"] == {"EXACT": 1, "MULTI_VISIT_NO_SCALAR": 1}
    result = analyze([_source(2, "20/10/2011; 23-24/10/2011")],
                     [_db(2, "2011-10-20")])
    assert result["status_counts"] == {"MULTI_VISIT_SCALAR_REVIEW": 1}


@pytest.mark.parametrize("rows", [
    [_db(1), _db(1)],
    [_db(99)],
    [_db(None)],
])
def test_mismatched_and_duplicate_owner_records_fail_closed(rows):
    with pytest.raises(ValueError):
        analyze([_source(1, "26-27/08/2016")], rows)


def test_date_parse_and_read_only_query_guards(monkeypatch):
    assert "BEGIN TRANSACTION READ ONLY" in SQL
    assert "transaction_read_only" in SQL
    assert "ROLLBACK;" in SQL
    from types import SimpleNamespace
    from tools import audit_inspection_period_scalar_morphology as audit
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=0,
                               stdout='READ_ONLY_CONFIRMED\n[{"id":1,"start":null,"end":null}]\n',
                               stderr="")
    monkeypatch.setattr(audit.subprocess, "run", fake_run)
    assert fetch_rehearsal_rows() == [{"id": 1, "start": None, "end": None}]
    assert len(calls) == 1
    assert "--tunnel-through-iap" in calls[0][0]
    assert "BEGIN TRANSACTION READ ONLY" in calls[0][1]["input"]

    def unsafe_run(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stdout='BLOCKED\\n[]\\n', stderr="")
    monkeypatch.setattr(audit.subprocess, "run", unsafe_run)
    with pytest.raises(RuntimeError, match="read-only"):
        fetch_rehearsal_rows()


def test_120_case_calendar_diagnostics_are_descriptive_not_repairs():
    # 13: scalar 25 Mar, actual visit 11-12 Mar, delta +13.
    # 32: scalar 12 Sep, actual visit 17-18 Aug, delta +25.
    # A deliberately negative example establishes before-source classification.
    result = analyze([
        _source(13, "11-12/03/2016"),
        _source(32, "17-18/08/2016"),
        _source(44, "20-21/11/2016"),
    ], [
        _db(13, "2016-03-25"),
        _db(32, "2016-09-12"),
        _db(44, "2016-11-10"),
    ])
    assert result["status_counts"] == {"OTHER_START_END_NULL": 3}
    assert result["other_scalar_relation"] == {
        "AFTER_SOURCE_END": 2, "BEFORE_SOURCE_START": 1
    }
    assert result["other_scalar_delta_days_from_source_end"] == {
        "-11": 1, "13": 1, "25": 1
    }
    assert result["other_scalar_calendar_relationships"]["SAME_END_YEAR"] == 3
    assert result["write_eligibility_assessed"] is False
    assert result["database_mutated"] is False


def test_calendar_swap_is_only_diagnostic_and_never_repair():
    result = analyze([_source(7, "05-06/04/2016")],
                     [_db(7, "2016-06-04")])
    assert result["status_counts"] == {"OTHER_START_END_NULL": 1}
    assert result["other_scalar_calendar_relationships"]["POSSIBLE_DAY_MONTH_SWAP"] == 1
    assert result["write_eligibility_assessed"] is False


def test_outlier_bands_partition_positive_and_negative_deltas():
    result = analyze([
        _source(1, "01-02/01/2020"),
        _source(2, "01-02/01/2020"),
        _source(3, "01-02/01/2020"),
        _source(4, "01-02/01/2020"),
        _source(5, "01-02/01/2020"),
    ], [
        _db(1, "2020-01-03"),
        _db(2, "2020-01-10"),
        _db(3, "2020-02-15"),
        _db(4, "2021-01-03"),
        _db(5, "2019-09-01"),
    ])
    assert result["status_counts"] == {"OTHER_START_END_NULL": 5}
    assert result["other_scalar_delta_bands"] == {
        "1_TO_7_DAYS": 1,
        "8_TO_31_DAYS": 1,
        "32_TO_90_DAYS": 1,
        "91_TO_365_DAYS": 1,
        "OVER_365_DAYS": 1,
    }
    assert result["other_scalar_outlier_ids"] == {
        "91_TO_365_DAYS": [5],
        "OVER_365_DAYS": [4],
    }
    assert result["write_eligibility_assessed"] is False
    assert result["database_mutated"] is False


def test_stored_period_state_is_reported_but_never_inferred():
    rows = [_db(1, "2020-01-03"), _db(2, "2020-01-05")]
    rows[0]["state"] = "KNOWN"
    rows[1]["state"] = "PENDING_INPUT"
    result = analyze([
        _source(1, "01-02/01/2020"),
        _source(2, "01-02/01/2020"),
    ], rows)
    assert result["morphology_by_stored_period_state"] == {
        "OTHER_START_END_NULL:KNOWN": 1,
        "OTHER_START_END_NULL:PENDING_INPUT": 1,
    }
