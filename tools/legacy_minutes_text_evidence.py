"""Read-only classification of explicit minutes dates via the importer owner.

Never maintain an independent minutes date parser: prospective import already
uses backend.app.domain.inspection_minutes_source.parse_source_minutes.
These source cell dates are not signed-document verification or authority
to change historical inspection dates.
"""
from __future__ import annotations

from datetime import date, datetime
from backend.app.domain.inspection_minutes_source import parse_source_minutes


def classify_minutes_text(value: object) -> dict:
    """Report cell-level provenance without inventing or ordering visits."""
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
    raw = value.strip()
    if not raw:
        return {"source_value_present": False, "parse_class": "EMPTY",
                "explicit_dates": []}
    if raw in {"-", "???", "\\"}:
        return {"source_value_present": False, "parse_class": "MISSING_SENTINEL",
                "explicit_dates": []}
    records = parse_source_minutes(raw)
    if not records:
        return {"source_value_present": True,
                "parse_class": "PRESENT_UNRESOLVED_EXPRESSION",
                "explicit_dates": []}
    dates = [record["recorded_on"].isoformat() for record in records]
    return {"source_value_present": True,
            "parse_class": ("MULTI_DATE_TEXT" if len(dates) > 1 else "SINGLE_DATE_TEXT"),
            "explicit_dates": dates}
