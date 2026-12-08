"""Read-only parsing of explicit dates recorded in legacy `db.ktra.B. bản`.

A date written in a workbook cell is NOT an authenticated inspection minute.
This diagnostic never maps minutes dates to inspection-visit dates, modifies
canonical outcomes, or authorizes historical corrections. Parse full explicit
calendar dates only; ambiguous ranges and truncated expressions fail closed.
"""
from __future__ import annotations

from datetime import date, datetime
import re

_SINGLE = re.compile(
    r"(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})"
)
_SEPARATOR = re.compile(r"\s*(?:;|\r?\n|&|\bvà\b)\s*", flags=re.IGNORECASE)


def _full_calendar_date(raw: str) -> str | None:
    value = raw.strip()
    if not _SINGLE.fullmatch(value):
        return None
    try:
        if value[:4].isdigit() and value[4] == "-":
            return date.fromisoformat(value).isoformat()
        day, month, year = (int(p) for p in re.split(r"[/-]", value))
        return date(year, month, day).isoformat()
    except (ValueError, OverflowError):
        return None


def classify_minutes_text(value: object) -> dict:
    """Classify cell evidence without guessing dates from unknown patterns.

    Valid dates are retained in cell order; they are not sorted, deduplicated,
    collapsed into visit periods or silently used as reviewer conclusions.
    """
    if value is None or value == "":
        return {"source_value_present": False, "parse_class": "EMPTY",
                "explicit_dates": []}
    if isinstance(value, datetime):
        return {"source_value_present": True, "parse_class": "SINGLE_DATE_VALUE",
                "explicit_dates": [value.date().isoformat()]}
    if isinstance(value, date):
        return {"source_value_present": True, "parse_class": "SINGLE_DATE_VALUE",
                "explicit_dates": [value.isoformat()]}
    if type(value) is not str:
        return {"source_value_present": True, "parse_class": "UNSUPPORTED_VALUE",
                "explicit_dates": []}
    text = value.strip()
    if not text:
        return {"source_value_present": False, "parse_class": "EMPTY",
                "explicit_dates": []}
    # A date is recognized only if every segment is a complete explicit date.
    # Multi-day ranges such as 01-02/04/2014 and enumerations like
    # 20, 21, 25/01/2021 are NOT silently reinterpreted as dated minutes.
    clauses = _SEPARATOR.split(text)
    dates = [_full_calendar_date(clause) for clause in clauses]
    if any(day is None for day in dates):
        return {"source_value_present": True,
                "parse_class": "PRESENT_UNRESOLVED_EXPRESSION",
                "explicit_dates": []}
    return {
        "source_value_present": True,
        "parse_class": ("MULTI_DATE_TEXT" if len(dates) > 1 else "SINGLE_DATE_TEXT"),
        "explicit_dates": dates,
    }
