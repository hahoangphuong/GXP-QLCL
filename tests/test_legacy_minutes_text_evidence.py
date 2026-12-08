"""Regression on textual date formats observed in the supplied Excel source."""
from datetime import date, datetime
import pytest
from tools.legacy_minutes_text_evidence import classify_minutes_text


@pytest.mark.parametrize("value,expected", [
    ("21-06-2019; 15/02/2020", ["2019-06-21", "2020-02-15"]),
    ("09-12-2021 & 03/4/2024", ["2021-12-09", "2024-04-03"]),
    ("15-10-2022 và 02/8/2023", ["2022-10-15", "2023-08-02"]),
    ("03-11-2022 & 19/8/2024", ["2022-11-03", "2024-08-19"]),
    ("18-11-2022; 22-6-2023", ["2022-11-18", "2023-06-22"]),
    ("22-08-2023 & 15/08/2024", ["2023-08-22", "2024-08-15"]),
    ("31/12/2023; 01/01/2024", ["2023-12-31", "2024-01-01"]),
])
def test_multidate_minutes_text_keeps_all_dates_in_cell_order(value, expected):
    r = classify_minutes_text(value)
    assert r == {"source_value_present": True,
                 "parse_class": "MULTI_DATE_TEXT",
                 "explicit_dates": expected}


@pytest.mark.parametrize("value,day", [
    ("25/08/2019", "2019-08-25"),
    ("02/07/2014", "2014-07-02"),
    ("07/08/2014", "2014-08-07"),
    ("13/12/2013", "2013-12-13"),
    ("2024-10-28", "2024-10-28"),
])
def test_single_dates_in_workbook_are_not_visit_conclusions(value, day):
    assert classify_minutes_text(value) == {
        "source_value_present": True,
        "parse_class": "SINGLE_DATE_TEXT",
        "explicit_dates": [day]}


def test_date_and_datetime_values_supported_without_excel_serial_guess():
    assert classify_minutes_text(date(2019, 8, 25))["explicit_dates"] == ["2019-08-25"]
    assert classify_minutes_text(datetime(2019, 8, 25, 10, 30))["explicit_dates"] == ["2019-08-25"]


@pytest.mark.parametrize("value", [
    "20, 21, 25/01/2021", "01-02/04/2014", "03/9/2015, / 13/12/2013",
    "09/12/2021; 31/02/2024", "unknown; 01/01/2024",
    "2019-08-25 something else", "03/04/15", "19/08/2019 - 25/08/2019",
    "13/12/2013/2015", "2021-12-09\n2024-04-03", "13/12/2013; ",
])
def test_fail_closed_on_nonexplicit_or_partial_date_expressions(value):
    r = classify_minutes_text(value)
    assert r == {"source_value_present": True,
                 "parse_class": "PRESENT_UNRESOLVED_EXPRESSION",
                 "explicit_dates": []}


@pytest.mark.parametrize("value", [None, "", "  "])
def test_empty_is_distinct_from_unparsable(value):
    assert classify_minutes_text(value) == {
        "source_value_present": False, "parse_class": "EMPTY",
        "explicit_dates": []}


def test_do_not_invent_calendar_dates_from_excel_serial_or_external_objects():
    assert classify_minutes_text(43800) == {
        "source_value_present": True, "parse_class": "UNSUPPORTED_VALUE",
        "explicit_dates": []}


def test_all_recognized_dates_are_exactly_owned_by_the_shared_import_parser():
    from backend.app.domain.inspection_minutes_source import parse_source_minutes
    samples = [
        "21-06-2019; 15/02/2020", "09-12-2021 & 03/4/2024",
        "15-10-2022 và 02/8/2023", "13/12/2013", "2024-10-28",
        "broken; 13/12/2013",
    ]
    for sample in samples:
        owner = parse_source_minutes(sample)
        classified = classify_minutes_text(sample)
        assert classified["explicit_dates"] == [
            r["recorded_on"].isoformat() for r in owner
        ]


@pytest.mark.parametrize("value", ["-", "???", "\\"])
def test_known_missing_sentinels_are_not_claimed_as_dates(value):
    assert classify_minutes_text(value) == {
        "source_value_present": False, "parse_class": "MISSING_SENTINEL",
        "explicit_dates": []}


def test_trailing_newline_is_cell_whitespace_not_an_extra_date():
    assert classify_minutes_text("12/12/2024\n") == {
        "source_value_present": True,
        "parse_class": "SINGLE_DATE_TEXT",
        "explicit_dates": ["2024-12-12"],
    }
