"""Strict source-bound B. bản projection for prospective V1 import.

No date is extracted from prose or inferred from inspection periods.
Preserve the complete raw cell independently of parsed occurrences.
"""
from datetime import date, datetime
import re

_SPLIT = re.compile(r"\s*(?:;|&|\bvà\b)\s*", re.IGNORECASE)
_DMY = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})")
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})?)?")


def parse_source_minutes(value: str | None) -> list[dict]:
    """Return ordered complete date occurrences, or none for unresolved cells."""
    raw = (value or "").strip()
    if raw in {"", "-", "???", "\\"}:
        return []
    result = []
    for ordinal, clause in enumerate(_SPLIT.split(raw), start=1):
        token = clause.strip()
        try:
            dmy = _DMY.fullmatch(token)
            if dmy:
                day, month, year = map(int, dmy.groups())
                recorded_on = date(year, month, day)
                recorded_time = None
                precision = "DATE_ONLY"
                source_format = "DMY_DATE"
            elif _ISO.fullmatch(token):
                if len(token) == 10:
                    recorded_on = date.fromisoformat(token)
                    recorded_time = None
                    precision = "DATE_ONLY"
                    source_format = "ISO_DATE"
                else:
                    parsed = datetime.fromisoformat(token.replace("Z", "+00:00"))
                    recorded_on = parsed.date()
                    recorded_time = parsed.time()
                    precision = "DATE_TIME_LOCAL"
                    source_format = ("ISO_OFFSET_DATETIME" if parsed.tzinfo is not None
                                     else "ISO_LOCAL_DATETIME")
            else:
                return []
        except ValueError:
            return []
        result.append(dict(ordinal=ordinal, recorded_on=recorded_on,
                           recorded_time=recorded_time, precision=precision,
                           source_format=source_format, legacy_raw=token))
    return result
