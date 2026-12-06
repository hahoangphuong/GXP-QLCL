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
