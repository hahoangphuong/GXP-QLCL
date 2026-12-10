"""Conservative canonical inspection grade conversion for legacy db.ktra.

Only standalone A/B/C/D (case-insensitive) or standalone 1/2/3/4 are
grades. Free-text outcomes such as Đạt, Kh. Đạt, Khắc phục and strings
like 'Khắc phục (Mức độ 2)' are preserved verbatim. No write side-effects.
"""
from __future__ import annotations

GRADE_MAP = {
    "A": "A", "B": "B", "C": "C", "D": "D",
    "1": "A", "2": "B", "3": "C", "4": "D",
}


def normalize_legacy_inspection_grade(value: str | int | None) -> str | None:
    if value is None:
        return None
    # Do not convert booleans into numeric grades.
    if isinstance(value, bool):
        raise TypeError("Boolean cannot represent a legacy inspection grade")
    if not isinstance(value, (str, int)):
        raise TypeError("Unexpected type for legacy inspection grade")
    original = str(value)
    token = original.strip()
    canonical = GRADE_MAP.get(token.upper())
    return canonical if canonical is not None else original
