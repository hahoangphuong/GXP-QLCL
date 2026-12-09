"""V64 read-only parity inventory: six independent db.ktra business facts.

Compare the V1 snapshot to canonical rehearsal without repairing historical
records. A divergence is an audit signal, NOT proof of an importer bug: later
authorized operator edits may explain it. No source strings, IDs or dates
are emitted. Primary documents and VBA live state are outside this proof.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from backend.app.domain.phase2_import import normalize_row, parse_dt, parse_date
from backend.app.domain.inspection_periods import (
    InspectionPeriodSourceState, parse_legacy_inspection_periods,
)
from tools.audit_legacy_minutes_cohort_readonly import site_fk_provenance, classify_owner as classify_minutes_owner
from tools.audit_legacy_case_parity_readonly import (
    database_url_from_runtime_file, REHEARSAL_DB, REQUIRED_REVISION,
)

FACT_OWNERS = {
    "submitted_on": "case_application.submitted_on",
    "assessed_on": "case_assessment.assessed_on",
    "assessment_result": "case_assessment.assessment_result",
    "inspection_visits": "inspection_outcome+inspection_period_segment",
    "decision_reference": "inspection_outcome.decision_reference",
    "outcome_result": "inspection_outcome.outcome_result",
}
SOURCE_KEYS = {
    "submitted_on": "submitted_at",
    "assessed_on": "assessed_at",
    "assessment_result": "assessment_result",
    "inspection_visits": "inspected_at",
    "decision_reference": "decision_reference",
    "outcome_result": "outcome_result",
}
ROW_OWNER = {
    "submitted_on": "application_id",
    "assessed_on": "assessment_id",
    "assessment_result": "assessment_id",
    "inspection_visits": "outcome_id",
    "decision_reference": "outcome_id",
    "outcome_result": "outcome_id",
}


def _present(v: Any) -> bool:
    return v is not None and bool(str(v).strip())


def _date_stamp(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    if isinstance(v, str):
        # No parsing of unsupported DB expressions; only real ISO dates.
        try:
            return date.fromisoformat(v[:10]).isoformat()
        except ValueError:
            return None
    return None


def classify_unparsed_minutes_shape(raw: Any) -> str:
    """Syntax-only triage, never interpret a historical B. bản as a date."""
    if type(raw) is not str or not raw.strip():
        raise ValueError("BLOCKED=V84_UNPARSED_SOURCE_SHAPE")
    token = raw.strip()
    if token in {"-", "???", "\\"}:
        return "SENTINEL"
    if re.search(r"\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}", token):
        return "DATE_LIKE_SYNTAX_UNRESOLVED"
    if any(char.isdigit() for char in token):
        return "OTHER_DIGIT_BEARING_TEXT"
    if any(char.isalpha() for char in token):
        return "ALPHABETIC_TEXT"
    return "OTHER_SYMBOLIC_TEXT"


def classify_minutes_sentinel(raw: Any) -> str:
    """Closed vocabulary from the existing BBKT parser; no date inference."""
    if type(raw) is not str:
        raise ValueError("BLOCKED=V85_SENTINEL_TYPE")
    token = raw.strip()
    sentinel = {"-": "DASH", "???": "QUESTION_MARKS", "\\": "BACKSLASH"}
    if token not in sentinel:
        raise ValueError("BLOCKED=V85_NOT_SENTINEL")
    return sentinel[token]


def classify_date(source: str | None, canonical: Any) -> str:
    """Source date is parsed by the importer owner, never by an ad-hoc rule."""
    expected = parse_dt(source or "")
    if expected is None and _present(source) and str(source).strip() != "-":
        return "SOURCE_DATE_UNPARSED"
    observed = _date_stamp(canonical)
    if expected is None:
        return "EMPTY_BOTH" if observed is None and not _present(canonical) else "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"
    if observed is None:
        return "SOURCE_PRESENT_TARGET_EMPTY"
    return "EXACT_DATE" if observed == expected.date().isoformat() else "DATE_DIFFERENT_REVIEW"


def classify_text(source: str | None, canonical: Any) -> str:
    """Strict importer string semantics; no guessing aliases/translations."""
    expected = source or None
    actual = canonical or None
    if expected == actual:
        return "EXACT_TEXT" if _present(expected) else "EMPTY_BOTH"
    if not _present(expected):
        return "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"
    if not _present(actual):
        return "SOURCE_PRESENT_TARGET_EMPTY"
    return "TEXT_DIFFERENT_REVIEW"


def classify_visits(source: str | None, owner: dict, segments: list[dict]) -> str:
    parsed = parse_legacy_inspection_periods(source)
    source_state = parsed.state.value
    canonical_state = str(owner.get("inspection_period_state") or "")
    state_missing = not canonical_state
    if canonical_state and canonical_state != source_state:
        return "VISIT_STATE_DIFFERENT_REVIEW"
    if parsed.state != InspectionPeriodSourceState.KNOWN:
        if segments or _present(owner.get("inspected_on")) or _present(owner.get("inspected_to_on")):
            return "VISIT_UNPARSED_TARGET_DATES_REVIEW"
        return ("VISIT_CANONICAL_STATE_MISSING_NO_DATES" if state_missing
                else "VISIT_SOURCE_NONKNOWN_STATE_PRESERVED")
    if not segments:
        # Distinguish absent child records from disagreeing child records.
        # Legacy scalar dates may still exist in inspection_outcome; their
        # presence is not evidence of materialized or human-approved segments.
        has_scalar = (_present(owner.get("inspected_on"))
                      or _present(owner.get("inspected_to_on")))
        if state_missing:
            return ("VISIT_LEGACY_SCALAR_ONLY_REVIEW" if has_scalar
                    else "VISIT_CANONICAL_UNMATERIALIZED_REVIEW")
        return ("VISIT_SEGMENTS_MISSING_WITH_SCALAR_REVIEW" if has_scalar
                else "VISIT_SEGMENTS_MISSING_REVIEW")
    if len(segments) != len(parsed.segments):
        return "VISIT_SEGMENT_COUNT_DIFFERENT"
    for real, expected in zip(segments, parsed.segments):
        if (real["ordinal"] != expected.ordinal
                or _date_stamp(real["started_on"]) != expected.started_on.isoformat()
                or _date_stamp(real["ended_on"]) != expected.ended_on.isoformat()):
            return "VISIT_SEGMENT_CONTENT_DIFFERENT"
    if len(parsed.segments) == 1:
        seg = parsed.segments[0]
        if (_date_stamp(owner.get("inspected_on")) != seg.started_on.isoformat()
                or _date_stamp(owner.get("inspected_to_on")) != seg.ended_on.isoformat()):
            return "VISIT_SINGLETON_SCALAR_DIFFERENT"
    elif _present(owner.get("inspected_on")) or _present(owner.get("inspected_to_on")):
        return "VISIT_MULTISEGMENT_SCALAR_PRESENT_REVIEW"
    return "VISIT_CANONICAL_STATE_MISSING_SEGMENTS_EXACT" if state_missing else "VISIT_EXACT"


def classify_legacy_scalar_evidence(source: str | None, owner: dict, segments: list[dict]) -> str | None:
    """Compare historical scalar dates with source segments without approving child data.

    This aggregate-only diagnostic does not imply a historical backfill.
    For multi-period source cells, any scalar projection is ambiguous and is
    deliberately never called exact, even if it resembles one source segment.
    """
    parsed = parse_legacy_inspection_periods(source)
    if parsed.state != InspectionPeriodSourceState.KNOWN:
        return None
    if segments:
        return "CHILD_SEGMENTS_PRESENT"
    start_raw = owner.get("inspected_on")
    end_raw = owner.get("inspected_to_on")
    has_start = _present(start_raw)
    has_end = _present(end_raw)
    if not has_start and not has_end:
        return "NO_SCALARS"
    start = _date_stamp(start_raw) if has_start else None
    end = _date_stamp(end_raw) if has_end else None
    if (has_start and start is None) or (has_end and end is None):
        return "SCALAR_DATE_INVALID_REVIEW"
    if len(parsed.segments) != 1:
        return "MULTI_SOURCE_SCALAR_AMBIGUOUS_REVIEW"
    expected = parsed.segments[0]
    expected_start = expected.started_on.isoformat()
    expected_end = expected.ended_on.isoformat()
    if has_start and has_end:
        return ("SINGLE_BOTH_EXACT" if start == expected_start and end == expected_end
                else "SINGLE_BOTH_DIFFERENT_REVIEW")
    if has_start:
        return ("SINGLE_START_ONLY_EXACT" if start == expected_start
                else "SINGLE_START_ONLY_DIFFERENT_REVIEW")
    return ("SINGLE_END_ONLY_EXACT" if end == expected_end
            else "SINGLE_END_ONLY_DIFFERENT_REVIEW")


def classify_scalar_start_discrepancy(source: str | None, owner: dict, segments: list[dict]) -> str | None:
    """Coarse, privacy-preserving causes for source-vs-scalar start differences.

    Only source-known singleton with start-only target is in scope. No Case IDs,
    actual dates, individual deltas, or potentially identifiable values escape.
    """
    if classify_legacy_scalar_evidence(source, owner, segments) != "SINGLE_START_ONLY_DIFFERENT_REVIEW":
        return None
    parsed = parse_legacy_inspection_periods(source)
    expected = parsed.segments[0]
    actual_stamp = _date_stamp(owner.get("inspected_on"))
    if actual_stamp is None:
        return "INVALID_TARGET_DATE"
    actual = date.fromisoformat(actual_stamp)
    start = expected.started_on
    end = expected.ended_on
    if actual == end:
        return "EQUALS_SOURCE_END"
    if actual.month == start.day and actual.day == start.month and actual.year == start.year:
        return "DAY_MONTH_SWAPPED"
    delta = (actual - start).days
    if delta > 0:
        direction = "AFTER"
    else:
        direction = "BEFORE"
    distance = abs(delta)
    if distance <= 7:
        band = "1_TO_7_DAYS"
    elif distance <= 31:
        band = "8_TO_31_DAYS"
    elif distance <= 366:
        band = "32_TO_366_DAYS"
    else:
        band = "OVER_366_DAYS"
    return direction + "_" + band


def classify_legacy_source_granularity(source: str | None) -> str | None:
    """Separate source one-day from range cases without disclosing the cell."""
    parsed = parse_legacy_inspection_periods(source)
    if parsed.state != InspectionPeriodSourceState.KNOWN:
        return None
    if len(parsed.segments) != 1:
        return "MULTI_PERIOD"
    segment = parsed.segments[0]
    return "SINGLE_DAY" if segment.started_on == segment.ended_on else "SINGLE_RANGE"


def _classify_discrepancy_shape(source: str | None, owner: dict, segments: list[dict]) -> str | None:
    """Cross-tab mismatch against source date granularity; totals are bounded."""
    cause = classify_scalar_start_discrepancy(source, owner, segments)
    if cause is None:
        return None
    kind = classify_legacy_source_granularity(source)
    if kind not in {"SINGLE_DAY", "SINGLE_RANGE"}:
        raise ValueError("BLOCKED=V69_SOURCE_GRANULARITY")
    return kind + "_" + cause


def classify_v92_visit_recovery_barrier(source: str | None, owner: dict, segments: list[dict]) -> str:
    """Read-only triage; never a migration instruction or an inferred date envelope."""
    parsed = parse_legacy_inspection_periods(source)
    if parsed.state != InspectionPeriodSourceState.KNOWN:
        return "SOURCE_NOT_KNOWN"
    if owner.get("outcome_id") is None:
        return "OWNER_MISSING_PROTECT"
    if segments:
        return "SEGMENTS_ALREADY_PRESENT_PROTECT"
    if not parsed.segments:
        raise ValueError("BLOCKED=V92_KNOWN_WITHOUT_SEGMENTS")
    if len(parsed.segments) > 1:
        # No scalar may replace an ordered multi-visit source sequence.
        return "MULTI_VISIT_REVIEW_NO_ENVELOPE"
    scalar = classify_legacy_scalar_evidence(source, owner, segments)
    if scalar == "SINGLE_BOTH_EXACT":
        return "SINGLE_BOTH_SCALARS_EXACT_REVIEW_PROVENANCE"
    if scalar in {"SINGLE_START_ONLY_EXACT", "SINGLE_END_ONLY_EXACT"}:
        return "SINGLE_PARTIAL_SCALAR_EXACT_REVIEW_PROVENANCE"
    if scalar == "NO_SCALARS":
        return "SINGLE_NO_SCALARS_REVIEW_PROVENANCE"
    return "SINGLE_SCALAR_DIFFERENT_PROTECT"


def classify_v93_scalar_mismatch(source: str | None, owner: dict, segments: list[dict]) -> str | None:
    """Disjoint causes for V92 SINGLE_SCALAR_DIFFERENT_PROTECT, not edit proof.

    Compare both source boundaries independently. A day/month swap is only a
    syntax-shaped coincidence; do not reinterpret or mutate historical dates.
    """
    if classify_v92_visit_recovery_barrier(source, owner, segments) != "SINGLE_SCALAR_DIFFERENT_PROTECT":
        return None
    parsed = parse_legacy_inspection_periods(source)
    if parsed.state != InspectionPeriodSourceState.KNOWN or len(parsed.segments) != 1 or segments:
        raise ValueError("BLOCKED=V93_SOURCE_SHAPE")
    expected = parsed.segments[0]
    start_raw, end_raw = owner.get("inspected_on"), owner.get("inspected_to_on")
    has_start, has_end = _present(start_raw), _present(end_raw)
    start_stamp = _date_stamp(start_raw) if has_start else None
    end_stamp = _date_stamp(end_raw) if has_end else None
    if (has_start and start_stamp is None) or (has_end and end_stamp is None):
        return "INVALID_TARGET_SCALAR_REVIEW"
    start = date.fromisoformat(start_stamp) if start_stamp else None
    end = date.fromisoformat(end_stamp) if end_stamp else None
    if start is None and end is None:
        raise ValueError("BLOCKED=V93_NO_SCALAR_FOR_MISMATCH")
    if start is not None and end is not None and start > end:
        return "TARGET_SCALAR_REVERSED_PROTECT"
    if (start == expected.ended_on and start != expected.started_on
            and (end is None or end == expected.ended_on)):
        return "START_EQUALS_SOURCE_END_REVIEW"
    if (end == expected.started_on and end != expected.ended_on
            and (start is None or start == expected.started_on)):
        return "END_EQUALS_SOURCE_START_REVIEW"
    def swapped(observed: date | None, expected_date: date) -> bool:
        return bool(
            observed is not None
            and expected_date.day <= 12
            and expected_date.month <= 12
            and expected_date.day != expected_date.month
            and observed.year == expected_date.year
            and observed.month == expected_date.day
            and observed.day == expected_date.month
        )
    if (swapped(start, expected.started_on) and (end is None or end == expected.ended_on)
            or swapped(end, expected.ended_on) and (start is None or start == expected.started_on)):
        return "DAY_MONTH_TRANSPOSE_REVIEW"
    if start is not None and end is not None:
        if start == expected.started_on and end != expected.ended_on:
            return "END_ONLY_DIFFERENT_PROTECT"
        if end == expected.ended_on and start != expected.started_on:
            return "START_ONLY_DIFFERENT_PROTECT"
        return "BOTH_BOUNDARIES_DIFFERENT_PROTECT"
    observed, source_bound = (
        (start, expected.started_on) if start is not None
        else (end, expected.ended_on)
    )
    distance = abs((observed - source_bound).days)
    if distance <= 7:
        band = "1_TO_7"
    elif distance <= 31:
        band = "8_TO_31"
    elif distance <= 366:
        band = "32_TO_366"
    else:
        band = "OVER_366"
    return ("START" if start is not None else "END") + "_ONLY_OFFSET_" + band + "_DAYS_PROTECT"


def classify_v94_source_end_coincidence(source: str | None, owner: dict, segments: list[dict]) -> str | None:
    """Characterize V93 end-date coincidence, not importer attribution.

    Bounds are counts/duration bands only. row_version is a version hint,
    not an immutable edit trail; a single version does not prove no edits.
    """
    if classify_v93_scalar_mismatch(source, owner, segments) != "START_EQUALS_SOURCE_END_REVIEW":
        return None
    parsed = parse_legacy_inspection_periods(source)
    if parsed.state != InspectionPeriodSourceState.KNOWN or len(parsed.segments) != 1:
        raise ValueError("BLOCKED=V94_NOT_SINGLE_KNOWN")
    expected = parsed.segments[0]
    days = (expected.ended_on - expected.started_on).days
    if days <= 0:
        raise ValueError("BLOCKED=V94_END_COINCIDENCE_NOT_RANGE")
    if days == 1:
        band = "1_DAY"
    elif days <= 3:
        band = "2_TO_3_DAYS"
    elif days <= 7:
        band = "4_TO_7_DAYS"
    elif days <= 31:
        band = "8_TO_31_DAYS"
    else:
        band = "OVER_31_DAYS"
    end_scalar = "END_SCALAR_PRESENT" if _present(owner.get("inspected_to_on")) else "END_SCALAR_ABSENT"
    version = owner.get("outcome_row_version")
    if version is None:
        version_band = "VERSION_NOT_LOADED"
    elif type(version) is not int or version < 1:
        raise ValueError("BLOCKED=V94_ROW_VERSION_SHAPE")
    elif version == 1:
        version_band = "VERSION_1_NOT_EDIT_PROOF"
    else:
        version_band = "VERSION_GT1_NOT_FIELD_PROOF"
    return band + "__" + end_scalar + "__" + version_band


def classify_v95_end_coincidence_write_footprint(
    source: str | None, owner: dict, segments: list[dict],
) -> str | None:
    """Only structural row-version/timestamp footprint, never an edit record.

    Timestamp equality does not prove lack of edits and a later timestamp
    cannot identify the field, actor, operation or actual deployed importer.
    """
    if classify_v94_source_end_coincidence(source, owner, segments) is None:
        return None
    created = owner.get("outcome_created_at")
    updated = owner.get("outcome_updated_at")
    version = owner.get("outcome_row_version")
    if created is None or updated is None:
        time_band = "TIMESTAMP_NOT_LOADED"
    elif not isinstance(created, datetime) or not isinstance(updated, datetime):
        raise ValueError("BLOCKED=V95_TIMESTAMP_TYPE")
    elif (created.tzinfo is None) != (updated.tzinfo is None):
        raise ValueError("BLOCKED=V95_TIMESTAMP_TIMEZONE")
    elif updated < created:
        time_band = "UPDATED_BEFORE_CREATED_REVIEW"
    elif updated == created:
        time_band = "SAME_TIMESTAMP_NOT_EDIT_PROOF"
    else:
        elapsed = updated - created
        if elapsed.days == 0:
            time_band = "UPDATED_LATER_UNDER_1_DAY"
        elif elapsed.days <= 7:
            time_band = "UPDATED_LATER_1_TO_7_DAYS"
        elif elapsed.days <= 31:
            time_band = "UPDATED_LATER_8_TO_31_DAYS"
        else:
            time_band = "UPDATED_LATER_OVER_31_DAYS"
    if version is None:
        version_band = "VERSION_NOT_LOADED"
    elif type(version) is not int or version < 1:
        raise ValueError("BLOCKED=V95_VERSION_SHAPE")
    elif version == 1:
        version_band = "VERSION_1_NOT_PROVEN_UNCHANGED"
    elif version == 2:
        version_band = "VERSION_2_NOT_FIELD_PROOF"
    elif version <= 5:
        version_band = "VERSION_3_TO_5_NOT_FIELD_PROOF"
    else:
        version_band = "VERSION_GT5_NOT_FIELD_PROOF"
    return version_band + "__" + time_band


def classify_v96_timestamp_window(owner: dict) -> tuple[str, str, str, str] | None:
    """Canonical UTC hour/day keys used ONLY for aggregate concentration proof.

    Callers must never expose keys, timestamps or case-level membership.
    """
    from datetime import timezone
    created = owner.get("outcome_created_at")
    updated = owner.get("outcome_updated_at")
    if created is None and updated is None:
        return None  # Synthetic caller omitted database timestamps.
    if not isinstance(created, datetime) or not isinstance(updated, datetime):
        raise ValueError("BLOCKED=V96_TIMESTAMP_PARTIAL_OR_INVALID")
    if created.tzinfo is None or created.utcoffset() is None:
        raise ValueError("BLOCKED=V96_CREATED_TIMEZONE")
    if updated.tzinfo is None or updated.utcoffset() is None:
        raise ValueError("BLOCKED=V96_UPDATED_TIMEZONE")
    created = created.astimezone(timezone.utc)
    updated = updated.astimezone(timezone.utc)
    return (
        created.strftime("%Y-%m-%d-%H"),
        created.strftime("%Y-%m-%d"),
        updated.strftime("%Y-%m-%d-%H"),
        updated.strftime("%Y-%m-%d"),
    )


def summarize_v96_timestamp_windows(windows: list[tuple[str, str, str, str]]) -> dict:
    """No date label is emitted; report support and maximum occupancy only."""
    if not windows:
        return {"cases": 0, "created_days": 0, "updated_days": 0,
                "created_hours": 0, "updated_hours": 0,
                "max_created_same_day": 0, "max_updated_same_day": 0,
                "max_created_same_hour": 0, "max_updated_same_hour": 0,
                "max_same_created_updated_day_pairs": 0,
                "max_same_created_updated_hour_pairs": 0}
    counters = [Counter(values) for values in zip(*windows)]
    day_pairs = Counter((x[1], x[3]) for x in windows)
    hour_pairs = Counter((x[0], x[2]) for x in windows)
    return {
        "cases": len(windows),
        "created_hours": len(counters[0]),
        "created_days": len(counters[1]),
        "updated_hours": len(counters[2]),
        "updated_days": len(counters[3]),
        "max_created_same_hour": max(counters[0].values()),
        "max_created_same_day": max(counters[1].values()),
        "max_updated_same_hour": max(counters[2].values()),
        "max_updated_same_day": max(counters[3].values()),
        "max_same_created_updated_day_pairs": max(day_pairs.values()),
        "max_same_created_updated_hour_pairs": max(hour_pairs.values()),
    }


def classify_v97_historic_expression(source: dict, owner: dict) -> tuple[str, str]:
    """Compare observed scalar against 09-Sep-2026 bbkt-first code expression.

    Does not establish that a particular build executed or prove the Excel
    source cells are identical to those used in the historical import.
    """
    bbkt = parse_date(source.get("bbkt_reference", ""))
    inspected = parse_date(source.get("inspected_at", ""))
    historical = bbkt or inspected
    observed_stamp = _date_stamp(owner.get("inspected_on"))
    if historical is None:
        match_class = "HISTORIC_EXPRESSION_NULL"
    elif observed_stamp is None:
        match_class = "OBSERVED_START_NULL"
    elif observed_stamp == historical.isoformat():
        match_class = "HISTORIC_EXPRESSION_MATCH"
    else:
        match_class = "HISTORIC_EXPRESSION_DIFFERENT"
    parsed = parse_legacy_inspection_periods(source.get("inspected_at"))
    if parsed.state == InspectionPeriodSourceState.KNOWN and len(parsed.segments) == 1:
        end = parsed.segments[0].ended_on
        bbkt_relation = ("BBKT_EQUALS_SOURCE_END" if bbkt == end
                         else "BBKT_PARSED_OTHER" if bbkt is not None
                         else "BBKT_NOT_PARSEABLE")
    else:
        bbkt_relation = "SOURCE_NOT_SINGLE_KNOWN"
    return match_class, bbkt_relation


def classify_v98_documentary_review_context(source: dict, owner: dict) -> str:
    """Presence-only triage; neither metadata nor BBKT dates authenticate visits.

    A recorded decision and stored minutes are document *pointers*, not a
    verified primary signed inspection record. This cannot approve any repair.
    """
    decision_count = owner.get("recorded_decision_count")
    minutes_count = owner.get("minutes_child_count")
    if (type(decision_count) is not int or decision_count < 0
            or type(minutes_count) is not int or minutes_count < 0):
        raise ValueError("BLOCKED=V98_REVIEW_POINTER_COUNTS")
    decision = "RECORDED_DECISION_POINTER" if decision_count else (
        "SOURCE_DECISION_REFERENCE_ONLY" if _present(source.get("decision_reference"))
        else "NO_DECISION_REFERENCE_OBSERVED"
    )
    minutes = "STORED_MINUTES_POINTER" if minutes_count else (
        "SOURCE_BBKT_VALUE_ONLY" if _present(source.get("bbkt_reference"))
        else "NO_BBKT_VALUE_OBSERVED"
    )
    return decision + "__" + minutes


def classify_v99_minutes_coverage(
    source: dict, owner: dict, minutes_children: list[dict] | None,
) -> str:
    """Presence/date alignment only: child minutes dates are NOT visit proof."""
    source_parse = parse_legacy_inspection_periods(source.get("inspected_at"))
    if source_parse.state != InspectionPeriodSourceState.KNOWN or len(source_parse.segments) != 1:
        raise ValueError("BLOCKED=V99_SOURCE_VISIT_SHAPE")
    expected_end = source_parse.segments[0].ended_on
    count = owner.get("minutes_child_count")
    if type(count) is not int or count < 0:
        raise ValueError("BLOCKED=V99_MINUTES_COUNT")
    if minutes_children is None:
        return "MINUTES_CHILDREN_NOT_LOADED"
    if len(minutes_children) != count:
        raise ValueError("BLOCKED=V99_MINUTES_CHILD_COUNT_DRIFT")
    if not minutes_children:
        return "NO_STORED_MINUTES_CHILDREN"
    ordinals = [item.get("ordinal") for item in minutes_children]
    if (any(type(x) is not int or x < 1 for x in ordinals)
            or len(set(ordinals)) != len(ordinals)):
        raise ValueError("BLOCKED=V99_MINUTES_ORDINAL")
    dates = []
    for child in minutes_children:
        day = child.get("recorded_on")
        if not isinstance(day, date) or isinstance(day, datetime):
            raise ValueError("BLOCKED=V99_MINUTES_DATE")
        dates.append(day)
    if expected_end in dates:
        return "SOURCE_END_EQUALS_STORED_MINUTES_DATE_NOT_VISIT_PROOF"
    if all(day < expected_end for day in dates):
        return "STORED_MINUTES_ALL_BEFORE_SOURCE_END_REVIEW"
    if all(day > expected_end for day in dates):
        return "STORED_MINUTES_ALL_AFTER_SOURCE_END_REVIEW"
    return "STORED_MINUTES_BRACKET_SOURCE_END_REVIEW"


def classify_v99_review_priority(mismatch_cause: str, owner: dict) -> str:
    """A sorting aid only; no Case becomes authorized or validated."""
    decisions = owner.get("recorded_decision_count")
    if type(decisions) is not int or decisions < 0:
        raise ValueError("BLOCKED=V99_DECISION_COUNT")
    if not decisions:
        return "P1_NO_RECORDED_DECISION"
    if mismatch_cause == "START_EQUALS_SOURCE_END_REVIEW":
        return "P3_END_AS_START_WITH_DECISION"
    if mismatch_cause.startswith("START_ONLY_OFFSET_"):
        return "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"
    raise ValueError("BLOCKED=V99_UNKNOWN_MISMATCH")


def classify_v100_document_traceability(
    owner: dict, minutes_children: list[dict] | None,
) -> str:
    """Metadata-only traceability: no binary, signature or visit authentication."""
    decision_count = owner.get("recorded_decision_count")
    binding_count = owner.get("recorded_decision_document_binding_count")
    minutes_count = owner.get("minutes_child_count")
    if any(type(n) is not int or n < 0 for n in
           (decision_count, binding_count, minutes_count)):
        raise ValueError("BLOCKED=V100_DOCUMENT_COUNT")
    if binding_count > decision_count:
        raise ValueError("BLOCKED=V100_BINDING_DECISION_COUNT")
    if binding_count:
        decision_class = ("ALL_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY"
                          if binding_count == decision_count
                          else "SOME_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY")
    elif decision_count:
        decision_class = "RECORDED_DECISION_NO_ISSUED_VERSION_BINDING"
    else:
        decision_class = "NO_RECORDED_DECISION"
    if minutes_children is None:
        minutes_class = "MINUTES_CHILDREN_NOT_LOADED"
    elif len(minutes_children) != minutes_count:
        raise ValueError("BLOCKED=V100_MINUTES_COUNT_DRIFT")
    elif not minutes_children:
        minutes_class = "NO_MINUTES_CHILD"
    else:
        for child in minutes_children:
            if (not isinstance(child.get("precision"), str)
                    or not child["precision"].strip()
                    or not isinstance(child.get("source_format"), str)
                    or not child["source_format"].strip()):
                raise ValueError("BLOCKED=V100_MINUTES_SOURCE_METADATA")
        minutes_class = "MINUTES_SOURCE_METADATA_ONLY_NOT_ORIGINAL_DOCUMENT"
    return decision_class + "__" + minutes_class


def classify_v101_storage_locator_evidence(owner: dict) -> str:
    """Only DB locator metadata; no NAS lookup, binary inspection or absence proof."""
    names = ("v101_case_storage_binding_count", "v101_case_document_count",
             "v101_case_document_version_count", "v101_case_version_locator_count",
             "v101_case_version_checksum_count", "v101_storage_resolution_count")
    if any(owner.get(k) is None for k in names):
        return "STORAGE_METADATA_NOT_LOADED"
    for k in names:
        n = owner[k]
        if type(n) is not int or n < 0:
            raise ValueError("BLOCKED=V101_STORAGE_METADATA_COUNT")
    binding, docs, versions, located, checked, probes = (owner[k] for k in names)
    if (located > versions or checked > versions or
            (versions and not docs)):
        raise ValueError("BLOCKED=V101_STORAGE_RELATIONSHIP")
    if binding:
        folder = "CASE_FOLDER_BINDING_METADATA"
    elif probes:
        folder = "LOOKUP_ATTEMPT_METADATA_NO_BINDING"
    else:
        folder = "NO_CASE_FOLDER_LOCATOR_OBSERVED"
    if located:
        doc = "CASE_DOCUMENT_VERSION_LOCATOR_METADATA"
    elif versions:
        doc = "CASE_DOCUMENT_VERSION_WITHOUT_EXACT_LOCATOR"
    elif docs:
        doc = "CASE_DOCUMENT_WITHOUT_VERSION"
    else:
        doc = "NO_CASE_DOCUMENT_ROW_OBSERVED"
    return folder + "__" + doc


def source_cases(snapshot: dict) -> dict[int, dict]:
    """Reuse V63 FK proof to scope the 1,496 Case cohort."""
    sheets = snapshot.get("sheets", snapshot)
    fk = site_fk_provenance(snapshot)
    result = {}
    for raw in sheets["db.ktra"]:
        ident = str(raw.get("ID") or "").strip()
        if not ident:
            continue
        number = int(ident)
        if fk[number] != "SOURCE_SITE_FK_PRESENT_IN_V1":
            continue
        if number in result:
            raise ValueError("BLOCKED=V64_SOURCE_DUPLICATE")
        result[number] = normalize_row(raw)
    if len(result) != 1496:
        raise ValueError("BLOCKED=V64_FROZEN_COHORT_DRIFT")
    return result


def audit_fields(source: dict[int, dict], rows: list[dict], segments: list[dict], minutes_children: list[dict] | None = None, audit_footprints: dict[str, int] | None = None, case_audit_footprints: dict[str, int] | None = None, workbook_marker_count: int | None = None, case_event_metadata: dict[str, dict[str, int]] | None = None, inspection_event_counts: dict[str, int] | None = None) -> dict:
    """Cross-owner audit with explicit cardinality guards and aggregate output."""
    if audit_footprints is not None and any(
        type(value) is not int or value < 0 for value in audit_footprints.values()
    ):
        raise ValueError("BLOCKED=V88_FOOTPRINT_SHAPE")
    if case_audit_footprints is not None and any(
        type(value) is not int or value < 0 for value in case_audit_footprints.values()
    ):
        raise ValueError("BLOCKED=V90_CASE_FOOTPRINT_SHAPE")
    if workbook_marker_count is not None and (
        type(workbook_marker_count) is not int or workbook_marker_count < 0
    ):
        raise ValueError("BLOCKED=V90_WORKBOOK_MARKER_SHAPE")
    if case_event_metadata is not None:
        for info in case_event_metadata.values():
            if (not isinstance(info, dict) or set(info) != {
                "events", "case_typed", "change_fields", "old_new_both",
            } or any(type(v) is not int or v < 0 for v in info.values())
                    or any(info[key] > info["events"] for key in (
                        "case_typed", "change_fields", "old_new_both",
                    ))):
                raise ValueError("BLOCKED=V91_CASE_EVENT_METADATA_SHAPE")
    if inspection_event_counts is not None and any(
        type(v) is not int or v < 0 for v in inspection_event_counts.values()
    ):
        raise ValueError("BLOCKED=V91_INSPECTION_EVENT_SHAPE")
    by_case: dict[int, list[dict]] = defaultdict(list)
    outcomes = set()
    for record in rows:
        ident = record["legacy_id"]
        if ident in source:
            by_case[ident].append(record)
            if record.get("outcome_id") is not None:
                outcomes.add(record["outcome_id"])
    child_map: dict[Any, list[dict]] = defaultdict(list)
    for rec in segments:
        if rec["outcome_id"] not in outcomes:
            raise ValueError("BLOCKED=V64_ORPHAN_SEGMENT")
        child_map[rec["outcome_id"]].append(rec)
    for group in child_map.values():
        group.sort(key=lambda r: (r["ordinal"] is None, r["ordinal"] or 0))
    counts: dict[str, Counter[str]] = {field: Counter() for field in FACT_OWNERS}
    visit_state_source = Counter()
    visit_state_canonical = Counter()
    visit_storage_shapes = Counter()
    visit_scalar_evidence = Counter()
    visit_start_discrepancy = Counter()
    text_source_kind_by_field = {name: Counter() for name in
        ("assessment_result", "decision_reference", "outcome_result")}
    alternate_owner_matches = {name: Counter() for name in text_source_kind_by_field}
    misplaced_assessment_overlap = Counter()
    # Cross-tab the two suspected historical importer patterns; only counts.
    visit_assessment_provenance = Counter()
    final_evaluation_overlap = Counter()
    cross_owner_joint_evidence = Counter()  # disjoint 2x2; never authorizes migration
    owner_target_provenance = Counter()  # disjoint target-state diagnostics
    owner_evidence_by_visit_storage = Counter()  # disjoint cross-owner / visit source matrix
    owner_audit_footprint_matrix = Counter()  # event existence, NOT edit provenance
    audit_scope_reconciliation = Counter()  # case-scope vs owner-scope footprints
    case_event_metadata_matrix = Counter()  # event structural hints, never field proof
    inspection_event_matrix = Counter()  # business event, not write-audit proof
    case_event_metadata_counts = Counter()  # event counts across unique Case owners
    recovery_barrier_matrix = Counter()  # disjoint human-review queue, NEVER write eligibility
    v92_visit_barriers = Counter()  # disjoint visit restoration review gates
    v92_text_visit_joint = Counter()  # cross with V89 owner recovery queue
    v93_scalar_mismatch = Counter()  # disjoint exact V92 mismatch partition
    v93_mismatch_owner_cross = Counter()  # relate V93 causes to text owner gates
    v94_end_coincidence = Counter()  # only V93 source-end matches, not proof
    v95_write_footprint = Counter()  # structural timestamps/row versions, NOT edits
    v96_coincidence_windows: list[tuple[str, str, str, str]] = []
    v96_offset_control_windows: list[tuple[str, str, str, str]] = []
    v97_expression_cohorts = Counter()
    v97_bbkt_source_end = Counter()
    v98_review_pointers = Counter()  # document references, NOT verified originals
    v98_group_review_pointers = Counter()
    v99_minutes_coverage = Counter()
    v99_priority = Counter()
    v99_priority_minutes_cross = Counter()
    v100_document_traceability = Counter()
    v100_priority_traceability = Counter()
    v101_storage_locator = Counter()
    v101_priority_storage = Counter()
    v96_unloaded_windows = Counter()
    decision_reference_plan_scope = Counter()
    decision_plan_reference_profile = Counter()
    decision_recorded_source_profile = Counter()
    decision_document_provenance_matrix = Counter()
    decision_raw_source_profile = Counter()
    decision_projection_integrity = Counter()
    decision_projection_difference_dimensions = Counter()
    decision_raw_source_projection_cross = Counter()
    decision_all_case_source_record_profile = Counter()
    decision_exact_without_record_plan_evidence = Counter()
    decision_no_record_visit_assessment_matrix = Counter()
    decision_no_record_minutes_evidence = Counter()
    decision_no_record_missing_minutes_source = Counter()
    decision_missing_minutes_child_integrity = Counter()
    decision_no_record_full_minutes_integrity = Counter()
    decision_unparsed_minutes_source_shapes = Counter()
    decision_sentinel_minutes_integrity = Counter()
    minute_child_map: dict[Any, list[dict]] = defaultdict(list)
    if minutes_children is not None:
        for minute_child in minutes_children:
            if minute_child.get("outcome_id") is None:
                raise ValueError("BLOCKED=V82_CHILD_OWNER_MISSING")
            minute_child_map[minute_child["outcome_id"]].append(minute_child)
        for group in minute_child_map.values():
            group.sort(key=lambda r: (r.get("ordinal") is None, r.get("ordinal") or 0))
    # Do not treat case_application.dossier_reference as independent evidence:
    # the prospective importer populates it from the same db.ktra Q. định cell.
    alternative_columns = {
        "assessment_result": ("outcome_result",),
        "decision_reference": ("plan_decision_references",),
        "outcome_result": ("assessment_result", "final_evaluation"),
    }
    owner_discrepancies = Counter()
    for ident, row in source.items():
        matches = by_case.get(ident, [])
        if len(matches) != 1:
            owner_discrepancies["CANONICAL_CASE_MISSING" if not matches else "CANONICAL_CASE_DUPLICATE"] += 1
            # Preserve the source cohort count even when a canonical owner is
            # missing/duplicated. Do not infer any source-field cross match.
            visit_assessment_provenance["CASE_OWNER_NOT_UNIQUE"] += 1
            cross_owner_joint_evidence["CASE_OWNER_NOT_UNIQUE"] += 1
            owner_target_provenance["CASE_OWNER_NOT_UNIQUE"] += 1
            owner_evidence_by_visit_storage["CASE_OWNER_NOT_UNIQUE"] += 1
            owner_audit_footprint_matrix["CASE_OWNER_NOT_UNIQUE"] += 1
            audit_scope_reconciliation["CASE_OWNER_NOT_UNIQUE"] += 1
            case_event_metadata_matrix["CASE_OWNER_NOT_UNIQUE"] += 1
            inspection_event_matrix["CASE_OWNER_NOT_UNIQUE"] += 1
            recovery_barrier_matrix["BLOCKED_CASE_OWNER_NOT_UNIQUE"] += 1
            v92_visit_barriers["CASE_OWNER_NOT_UNIQUE"] += 1
            v92_text_visit_joint["BLOCKED_CASE_OWNER_NOT_UNIQUE__CASE_OWNER_NOT_UNIQUE"] += 1
            decision_all_case_source_record_profile["CASE_OWNER_NOT_UNIQUE"] += 1
            for field in counts:
                counts[field]["CASE_OWNER_NOT_UNIQUE"] += 1
            continue
        canonical = matches[0]
        # V77: whole-cohort, disjoint owner/reference/record profile.
        # The preexisting V73-V76 detailed diagnostics cover only the
        # 1,220 source-present/primary-target-empty subcohort.
        owner_ref = classify_text(row.get("decision_reference"), canonical.get("decision_reference"))
        if owner_ref not in {
            "EMPTY_BOTH", "EXACT_TEXT", "SOURCE_PRESENT_TARGET_EMPTY",
            "SOURCE_EMPTY_TARGET_PRESENT_REVIEW", "TEXT_DIFFERENT_REVIEW",
        }:
            raise ValueError("BLOCKED=V77_SOURCE_OWNER_CLASS")
        record_count = canonical.get("recorded_decision_count")
        if type(record_count) is not int or record_count < 0:
            raise ValueError("BLOCKED=V73_RECORDED_DECISION_COUNT")
        record_band = "NONE" if record_count == 0 else "ONE" if record_count == 1 else "MULTIPLE"
        decision_all_case_source_record_profile[owner_ref + "__" + record_band] += 1
        # V78: source and compatibility outcome field agree but no persisted
        # InspectionDecision. Identify only which independent plan atoms exist;
        # no plan value is elevated into proof of a recorded or issued decision.
        if owner_ref == "EXACT_TEXT" and record_count == 0:
            plan_refs = canonical.get("plan_decision_references")
            if plan_refs is None:
                plan_refs = []
            if not isinstance(plan_refs, (list, tuple)):
                raise ValueError("BLOCKED=V78_PLAN_REFERENCE_SHAPE")
            if any(not isinstance(item, str) for item in plan_refs):
                raise ValueError("BLOCKED=V78_PLAN_REFERENCE_TYPE")
            plan_refs = [item for item in plan_refs if item.strip()]
            source_decision = row.get("decision_reference")
            if source_decision in plan_refs:
                plan_category = "PLAN_REFERENCE_EXACT"
            elif plan_refs:
                plan_category = "PLAN_REFERENCE_DIFFERENT"
            else:
                plan_category = "PLAN_REFERENCE_ABSENT"
            raw = canonical.get("plan_decision_legacy_raw")
            if _present(raw) and raw == source_decision:
                raw_category = "PLAN_RAW_EXACT"
            elif _present(raw):
                raw_category = "PLAN_RAW_DIFFERENT"
            else:
                raw_category = "PLAN_RAW_ABSENT"
            date_category = (
                "PLAN_DATE_PRESENT" if _date_stamp(canonical.get("plan_decision_date"))
                else "PLAN_DATE_ABSENT"
            )
            decision_exact_without_record_plan_evidence[
                plan_category + "__" + raw_category + "__" + date_category
            ] += 1
        source_visit_state = parse_legacy_inspection_periods(row.get("inspected_at")).state.value
        actual_visit_state = canonical.get("inspection_period_state")
        visit_state_source[source_visit_state] += 1
        allowed_states = {state.value for state in InspectionPeriodSourceState}
        canonical_bucket = (
            "NULL" if not actual_visit_state
            else str(actual_visit_state) if str(actual_visit_state) in allowed_states
            else "UNKNOWN_STATE"
        )
        visit_state_canonical[canonical_bucket] += 1
        # Aggregate-only storage diagnostics: never export Case IDs or dates.
        visit_cohort = "SOURCE_VISIT_NOT_KNOWN"
        if source_visit_state == InspectionPeriodSourceState.KNOWN.value:
            child_segments = child_map[canonical["outcome_id"]] if canonical.get("outcome_id") is not None else []
            scalar_kind = classify_legacy_scalar_evidence(row.get("inspected_at"), canonical, child_segments)
            if scalar_kind is None:
                raise ValueError("BLOCKED=V68_SCALAR_CLASSIFICATION_MISSING")
            visit_scalar_evidence[scalar_kind] += 1
            discrepancy = _classify_discrepancy_shape(row.get("inspected_at"), canonical, child_segments)
            if discrepancy is not None:
                visit_start_discrepancy[discrepancy] += 1
            visit_cohort = (
                "SCALAR_EQUALS_SOURCE_END"
                if discrepancy == "SINGLE_RANGE_EQUALS_SOURCE_END"
                else "OTHER_SCALAR_START_MISMATCH"
                if scalar_kind == "SINGLE_START_ONLY_DIFFERENT_REVIEW"
                else "NO_START_MISMATCH"
            )
            has_start = _present(canonical.get("inspected_on"))
            has_end = _present(canonical.get("inspected_to_on"))
            if child_segments:
                visit_storage_shapes["SEGMENTS_PRESENT"] += 1
            elif has_start and has_end:
                visit_storage_shapes["NO_SEGMENTS_BOTH_SCALARS"] += 1
            elif has_start or has_end:
                visit_storage_shapes["NO_SEGMENTS_PARTIAL_SCALAR"] += 1
            else:
                visit_storage_shapes["NO_SEGMENTS_NO_SCALARS"] += 1
        # Historical mapping diagnostic: classify where source Kết quả equals
        # alternate outcome_result, separately from source Đ. giá's own owner.
        # All dimensions are aggregate-only; no owner substitution is approved.
        source_assessment = row.get("assessment_result")
        assessment_candidate = (
            canonical.get("assessment_id") is not None
            and canonical.get("outcome_id") is not None
            and _present(source_assessment)
            and not _present(canonical.get("assessment_result"))
            and canonical.get("outcome_result") == source_assessment
        )
        if assessment_candidate:
            observed_outcome_class = classify_text(
                row.get("outcome_result"), canonical.get("outcome_result")
            )
            misplaced_assessment_overlap[observed_outcome_class] += 1
        visit_assessment_provenance[
            visit_cohort + "__" + ("ASSESSMENT_ALTERNATE_OWNER" if assessment_candidate
                                  else "NO_ASSESSMENT_ALTERNATE_OWNER")
        ] += 1
        # V79: only two Case cohorts without an InspectionDecision source.
        # Aggregate visit and assessment clues are triage, not legal issuance
        # evidence. No raw source facts or identifiers leave this audit.
        if owner_ref in {"EXACT_TEXT", "EMPTY_BOTH"} and record_count == 0:
            # V83: complete BBKT source-bound integrity across all 276 cases
            # without a persisted QDKT. Only claim proof when source-ordered
            # children were actually fetched from the protected transaction.
            if minutes_children is not None:
                minute_owner = canonical.get("outcome_id")
                children = minute_child_map.get(minute_owner, [])
                actual_count = canonical.get("minutes_child_count")
                if type(actual_count) is not int or actual_count < 0:
                    raise ValueError("BLOCKED=V83_MINUTES_CHILD_COUNT")
                if len(children) != actual_count:
                    # Preserve the V82 fail-closed contract for rows already
                    # classified as source-present/primary-BBKT-absent.
                    missing_scalar = (
                        _present(row.get("bbkt_reference"))
                        and not _present(canonical.get("bbkt_reference"))
                    )
                    raise ValueError(
                        "BLOCKED=V82_CHILD_COUNT_DISAGREEMENT" if missing_scalar
                        else "BLOCKED=V83_CHILD_COUNT_DISAGREEMENT"
                    )
                minute_status = classify_minutes_owner(
                    row.get("bbkt_reference"), canonical, children
                )
                decision_no_record_full_minutes_integrity[
                    owner_ref + "__" + minute_status
                ] += 1
                if minute_status == "SOURCE_UNPARSED_RAW_PRESERVED":
                    shape = classify_unparsed_minutes_shape(row.get("bbkt_reference"))
                    decision_unparsed_minutes_source_shapes[
                        owner_ref + "__" + shape
                    ] += 1
                    if shape == "SENTINEL":
                        sentinel = classify_minutes_sentinel(row.get("bbkt_reference"))
                        # No synthetic minute timestamp. A raw-preserved source
                        # sentinel must not acquire structured child/date state.
                        sentinel_class = (
                            "NO_MINUTES_DATE_OR_CHILD"
                            if not children and not _present(canonical.get("minutes_recorded_on"))
                            else "STRUCTURED_MINUTES_PRESENT_REVIEW"
                        )
                        decision_sentinel_minutes_integrity[
                            owner_ref + "__" + sentinel + "__" + sentinel_class
                        ] += 1
            decision_no_record_visit_assessment_matrix[
                owner_ref + "__" + visit_cohort + "__"
                + ("ASSESSMENT_ALTERNATE_OWNER" if assessment_candidate
                   else "NO_ASSESSMENT_ALTERNATE_OWNER")
            ] += 1
            # V80: original B. bản and its compatibility scalar are only
            # minutes-reference evidence, not proof of signed QDKT.
            minutes_class = classify_text(row.get("bbkt_reference"),
                                          canonical.get("bbkt_reference"))
            decision_no_record_minutes_evidence[owner_ref + "__" + minutes_class] += 1
            if minutes_class == "SOURCE_PRESENT_TARGET_EMPTY":
                legacy_minutes = row.get("bbkt_reference")
                alternate_raw = canonical.get("minutes_legacy_raw")
                if _present(alternate_raw) and alternate_raw == legacy_minutes:
                    raw_class = "ALTERNATE_RAW_EXACT"
                elif _present(alternate_raw):
                    raw_class = "ALTERNATE_RAW_DIFFERENT"
                else:
                    raw_class = "ALTERNATE_RAW_ABSENT"
                minute_rows = canonical.get("minutes_child_count")
                if type(minute_rows) is not int or minute_rows < 0:
                    raise ValueError("BLOCKED=V81_MINUTES_CHILD_COUNT")
                count_class = ("ZERO_CHILD" if minute_rows == 0 else
                               "ONE_CHILD" if minute_rows == 1 else "MULTIPLE_CHILD")
                decision_no_record_missing_minutes_source[
                    owner_ref + "__" + raw_class + "__" + count_class
                ] += 1
                if minutes_children is None:
                    child_proof = "CHILD_PROOF_NOT_LOADED"
                else:
                    record_owner = canonical.get("outcome_id")
                    children = minute_child_map.get(record_owner, [])
                    if len(children) != minute_rows:
                        raise ValueError("BLOCKED=V82_CHILD_COUNT_DISAGREEMENT")
                    child_proof = classify_minutes_owner(
                        legacy_minutes, canonical, children
                    )
                decision_missing_minutes_child_integrity[
                    owner_ref + "__" + child_proof
                ] += 1
        # Keep final evaluation as an alternate-owner coincidence only.
        # Never interpret it as an issued/accepted outcome.
        legacy_outcome = row.get("outcome_result")
        final_evaluation_candidate = (
            canonical.get("outcome_id") is not None
            and _present(legacy_outcome)
            and classify_text(legacy_outcome, canonical.get("outcome_result"))
                not in {"EXACT_TEXT", "EMPTY_BOTH"}
            and canonical.get("final_evaluation") == legacy_outcome
        )
        if final_evaluation_candidate:
            final_evaluation_overlap[
                classify_text(legacy_outcome, canonical.get("outcome_result"))
            ] += 1
        # These independent source fields can overlap within one Case.
        # Equality is evidence for review, not proof of importer provenance.
        overlap_class = (
            ("ASSESSMENT_IN_OUTCOME" if assessment_candidate else "ASSESSMENT_NOT_IN_OUTCOME")
            + "__" + ("GRADE_IN_FINAL" if final_evaluation_candidate else "GRADE_NOT_IN_FINAL")
        )
        cross_owner_joint_evidence[overlap_class] += 1
        # The primary owner may be empty or hold a different value. This
        # distinction must survive triage: a populated owner could represent
        # a legitimate post-import edit and must never be overwritten.
        assessment_target = (
            "CHILD_MISSING" if canonical.get("assessment_id") is None
            else classify_text(source_assessment, canonical.get("assessment_result"))
        )
        grade_target = (
            "CHILD_MISSING" if canonical.get("outcome_id") is None
            else classify_text(legacy_outcome, canonical.get("outcome_result"))
        )
        if assessment_candidate and assessment_target != "SOURCE_PRESENT_TARGET_EMPTY":
            raise ValueError("BLOCKED=V87_ASSESSMENT_TARGET_CONTRADICTION")
        if final_evaluation_candidate and grade_target not in {
            "SOURCE_PRESENT_TARGET_EMPTY", "TEXT_DIFFERENT_REVIEW",
        }:
            raise ValueError("BLOCKED=V87_GRADE_TARGET_CONTRADICTION")
        owner_target_provenance[
            overlap_class + "__ASSESSMENT_" + assessment_target
            + "__GRADE_" + grade_target
        ] += 1
        # Independent visit-storage evidence differentiates likely importer
        # storage legacy from segment materialization. Never use it to infer
        # a reviewed/approved visit period or provenance of manual changes.
        if source_visit_state != InspectionPeriodSourceState.KNOWN.value:
            visit_storage = "SOURCE_VISIT_NOT_KNOWN"
        else:
            child_segments = child_map[canonical["outcome_id"]] if canonical.get("outcome_id") is not None else []
            if child_segments:
                visit_storage = "SEGMENTS_PRESENT"
            elif _present(canonical.get("inspected_on")) and _present(canonical.get("inspected_to_on")):
                visit_storage = "NO_SEGMENTS_BOTH_SCALARS"
            elif _present(canonical.get("inspected_on")) or _present(canonical.get("inspected_to_on")):
                visit_storage = "NO_SEGMENTS_PARTIAL_SCALAR"
            else:
                visit_storage = "NO_SEGMENTS_NO_SCALARS"
        owner_evidence_by_visit_storage[overlap_class + "__" + visit_storage] += 1
        # A matching audit_event entity_id is only a footprint. Neither
        # existence nor absence proves which field was edited, by whom,
        # or whether a past importer or current operator owns the value.
        if audit_footprints is None:
            assessment_audit = outcome_audit = "NOT_QUERIED"
        else:
            assessment_id = canonical.get("assessment_id")
            outcome_id = canonical.get("outcome_id")
            assessment_audit = (
                "CHILD_MISSING" if assessment_id is None
                else "EVENT_PRESENT" if audit_footprints.get(str(assessment_id), 0) > 0
                else "NO_EVENT_OBSERVED"
            )
            outcome_audit = (
                "CHILD_MISSING" if outcome_id is None
                else "EVENT_PRESENT" if audit_footprints.get(str(outcome_id), 0) > 0
                else "NO_EVENT_OBSERVED"
            )
        owner_audit_footprint_matrix[
            overlap_class + "__ASSESSMENT_" + assessment_audit
            + "__OUTCOME_" + outcome_audit
        ] += 1
        # Case-level events are NOT field-level write provenance. The legacy
        # importer emitted one workbook event rather than per-child events.
        if case_audit_footprints is None:
            case_event = "CASE_NOT_QUERIED"
        elif canonical.get("case_id") is None:
            case_event = "CASE_ID_MISSING"
        elif case_audit_footprints.get(str(canonical["case_id"]), 0) > 0:
            case_event = "CASE_EVENT_PRESENT"
        else:
            case_event = "NO_CASE_EVENT_OBSERVED"
        child_event = (
            "CHILD_EVENT_PRESENT"
            if assessment_audit == "EVENT_PRESENT" or outcome_audit == "EVENT_PRESENT"
            else "NO_CHILD_EVENT_OBSERVED"
            if assessment_audit != "NOT_QUERIED" and outcome_audit != "NOT_QUERIED"
            else "CHILD_NOT_QUERIED"
        )
        audit_scope_reconciliation[overlap_class + "__" + case_event + "__" + child_event] += 1
        if case_event_metadata is None:
            metadata_kind = "METADATA_NOT_QUERIED"
        elif canonical.get("case_id") is None:
            metadata_kind = "CASE_ID_MISSING"
        else:
            detail = case_event_metadata.get(str(canonical["case_id"]), {
                "events": 0, "case_typed": 0, "change_fields": 0,
                "old_new_both": 0,
            })
            expected_events = (
                case_audit_footprints.get(str(canonical["case_id"]), 0)
                if case_audit_footprints is not None else None
            )
            if expected_events is not None and detail["events"] != expected_events:
                raise ValueError("BLOCKED=V91_CASE_EVENT_CARDINALITY")
            case_event_metadata_counts["TOTAL"] += detail["events"]
            case_event_metadata_counts["CASE_TYPED"] += detail["case_typed"]
            case_event_metadata_counts["CHANGED_FIELDS_NONEMPTY"] += detail["change_fields"]
            case_event_metadata_counts["OLD_NEW_BOTH_NONEMPTY"] += detail["old_new_both"]
            if detail["events"] == 0:
                metadata_kind = "NO_CASE_EVENT_OBSERVED"
            elif detail["case_typed"] != detail["events"]:
                metadata_kind = "NON_CASE_ENTITY_TYPE_REVIEW"
            elif detail["change_fields"] == 0 and detail["old_new_both"] == 0:
                metadata_kind = "CASE_TYPED_NO_FIELD_METADATA"
            else:
                metadata_kind = "CASE_TYPED_METADATA_PRESENT_REVIEW"
        # The event's changed-fields metadata may be incomplete, synthetic or
        # unrelated to the target field. No historical repair authorization.
        case_event_metadata_matrix[overlap_class + "__" + metadata_kind] += 1
        # inspection_event is a timeline/business event. The importer creates
        # events from source dates, so their presence cannot prove an operator
        # edited assessment_result or outcome_result after import.
        if inspection_event_counts is None:
            timeline_kind = "NOT_QUERIED"
        elif canonical.get("case_id") is None:
            timeline_kind = "CASE_ID_MISSING"
        elif inspection_event_counts.get(str(canonical["case_id"]), 0) > 0:
            timeline_kind = "BUSINESS_EVENT_PRESENT"
        else:
            timeline_kind = "NO_BUSINESS_EVENT_OBSERVED"
        inspection_event_matrix[overlap_class + "__" + timeline_kind] += 1
        # V89: disjoint REVIEW queues, not a historical UPDATE candidate.
        # A populated correct owner is protected even when final_evaluation
        # contains identical source text. No event absence establishes edit
        # history, and no source snapshot equality proves the source version.
        if assessment_candidate:
            assessment_gate = "ASSESSMENT_EMPTY_REVIEW_PROVENANCE"
        else:
            assessment_gate = "NO_ASSESSMENT_ALTERNATE_SIGNAL"
        if final_evaluation_candidate and grade_target == "SOURCE_PRESENT_TARGET_EMPTY":
            grade_gate = "GRADE_EMPTY_REVIEW_PROVENANCE"
        elif final_evaluation_candidate:
            grade_gate = "GRADE_POPULATED_PROTECT_CURRENT"
        else:
            grade_gate = "NO_GRADE_ALTERNATE_SIGNAL"
        recovery_barrier_matrix[assessment_gate + "__" + grade_gate] += 1
        visit_review = classify_v92_visit_recovery_barrier(
            row.get("inspected_at"), canonical,
            child_map[canonical["outcome_id"]] if canonical.get("outcome_id") is not None else [],
        )
        v92_visit_barriers[visit_review] += 1
        v92_text_visit_joint[assessment_gate + "__" + grade_gate + "__" + visit_review] += 1
        mismatch = classify_v93_scalar_mismatch(
            row.get("inspected_at"), canonical,
            child_map[canonical["outcome_id"]] if canonical.get("outcome_id") is not None else [],
        )
        if visit_review == "SINGLE_SCALAR_DIFFERENT_PROTECT":
            if mismatch is None:
                raise ValueError("BLOCKED=V93_MISSING_MISMATCH_CLASS")
            v93_scalar_mismatch[mismatch] += 1
            v93_mismatch_owner_cross[assessment_gate + "__" + grade_gate + "__" + mismatch] += 1
        elif mismatch is not None:
            raise ValueError("BLOCKED=V93_OUT_OF_SCOPE_MISMATCH")
        end_coincidence = classify_v94_source_end_coincidence(
            row.get("inspected_at"), canonical,
            child_map[canonical["outcome_id"]] if canonical.get("outcome_id") is not None else [],
        )
        if mismatch == "START_EQUALS_SOURCE_END_REVIEW":
            if end_coincidence is None:
                raise ValueError("BLOCKED=V94_END_COINCIDENCE_MISSING")
            v94_end_coincidence[end_coincidence] += 1
            write_footprint = classify_v95_end_coincidence_write_footprint(
                row.get("inspected_at"), canonical,
                child_map[canonical["outcome_id"]] if canonical.get("outcome_id") is not None else [],
            )
            if write_footprint is None:
                raise ValueError("BLOCKED=V95_FOOTPRINT_MISSING")
            v95_write_footprint[write_footprint] += 1
            window = classify_v96_timestamp_window(canonical)
            if window is None:
                v96_unloaded_windows["COINCIDENCE"] += 1
            else:
                v96_coincidence_windows.append(window)
        elif end_coincidence is not None:
            raise ValueError("BLOCKED=V94_OUT_OF_SCOPE")
        if mismatch is not None:
            expression_relation, bbkt_relation = classify_v97_historic_expression(row, canonical)
            v97_expression_cohorts[mismatch + "__" + expression_relation] += 1
            review_context = classify_v98_documentary_review_context(row, canonical)
            v98_review_pointers[review_context] += 1
            v98_group_review_pointers[mismatch + "__" + review_context] += 1
            child_records = (minute_child_map[canonical["outcome_id"]]
                             if minutes_children is not None and canonical.get("outcome_id") is not None
                             else None)
            minutes_class = classify_v99_minutes_coverage(row, canonical, child_records)
            priority = classify_v99_review_priority(mismatch, canonical)
            v99_minutes_coverage[minutes_class] += 1
            v99_priority[priority] += 1
            v99_priority_minutes_cross[priority + "__" + minutes_class] += 1
            traceability = classify_v100_document_traceability(canonical, child_records)
            v100_document_traceability[traceability] += 1
            v100_priority_traceability[priority + "__" + traceability] += 1
            storage = classify_v101_storage_locator_evidence(canonical)
            v101_storage_locator[storage] += 1
            v101_priority_storage[priority + "__" + storage] += 1
            if mismatch == "START_EQUALS_SOURCE_END_REVIEW":
                v97_bbkt_source_end[bbkt_relation] += 1
        if mismatch is not None and mismatch.startswith("START_ONLY_OFFSET_"):
            window = classify_v96_timestamp_window(canonical)
            if window is None:
                v96_unloaded_windows["OFFSET_CONTROL"] += 1
            else:
                v96_offset_control_windows.append(window)
        # No claim of issued status from the presence of a plan reference.
        if (canonical.get("outcome_id") is not None
                and _present(row.get("decision_reference"))
                and not _present(canonical.get("decision_reference"))):
            refs = canonical.get("plan_decision_references")
            if refs is None:
                refs = []
            if not isinstance(refs, (list, tuple)):
                raise ValueError("BLOCKED=V71_PLAN_REFERENCE_SHAPE")
            # SQL aggregate can contain blank strings: these are not legal
            # references. Preserve the original list for diagnosis only.
            if any(not isinstance(item, str) for item in refs):
                raise ValueError("BLOCKED=V72_PLAN_REFERENCE_TYPE")
            refs = [item for item in refs if item.strip()]
            reference = row.get("decision_reference")
            exact = reference in refs
            if exact:
                decision_reference_plan_scope["REFERENCE_MATCH_ONLY"] += 1
            elif refs:
                decision_reference_plan_scope["OTHER_PLAN_REFERENCES_ONLY"] += 1
            else:
                decision_reference_plan_scope["NO_NONEMPTY_PLAN_REFERENCE"] += 1
            # The raw legal references remain undisclosed and unmodified.
            # Trimmed-string coincidence is merely a review signal, not an
            # acceptance rule or proof that the plans were issued.
            if exact:
                comparison = "EXACT_STRING_ONLY"
            elif any(isinstance(item, str) and item.strip() == str(reference).strip()
                     for item in refs):
                comparison = "TRIM_ONLY_REVIEW"
            else:
                comparison = "NO_REFERENCE_MATCH_REVIEW"
            number = len(refs)
            band = ("ZERO" if number == 0 else "ONE" if number == 1
                    else "TWO" if number == 2 else "THREE_OR_MORE")
            decision_plan_reference_profile[band + "__" + comparison] += 1
            # The plan reference is a projection; source-ordered inspection
            # decisions require separately persisted decision records.
            recorded = canonical.get("recorded_decision_references")
            if recorded is None:
                recorded = []
            if not isinstance(recorded, (list, tuple)):
                raise ValueError("BLOCKED=V73_RECORDED_DECISION_SHAPE")
            if any(not isinstance(item, str) or not item.strip() for item in recorded):
                raise ValueError("BLOCKED=V73_RECORDED_DECISION_REFERENCE")
            recorded_count = canonical.get("recorded_decision_count")
            if type(recorded_count) is not int or recorded_count < 0:
                raise ValueError("BLOCKED=V73_RECORDED_DECISION_COUNT")
            if len(recorded) > recorded_count:
                raise ValueError("BLOCKED=V73_RECORDED_DECISION_CARDINALITY")
            record_band = ("ZERO" if recorded_count == 0
                           else "ONE" if recorded_count == 1
                           else "MULTIPLE")
            if reference in recorded:
                record_cmp = "SOURCE_STRING_RECORDED_REVIEW"
            elif recorded_count:
                record_cmp = "OTHER_DECISION_SOURCE_RECORDED_REVIEW"
            else:
                record_cmp = "NO_RECORDED_DECISION_SOURCE"
            decision_recorded_source_profile[record_band + "__" + record_cmp] += 1
            # Layered evidence: plan projection, recorded source-ordered
            # decision, and exact PDF-version binding are distinct.
            # Even binding metadata cannot certify a signature or issuance.
            binding_count = canonical.get("recorded_decision_document_binding_count")
            if type(binding_count) is not int or binding_count < 0:
                raise ValueError("BLOCKED=V74_DOCUMENT_BINDING_COUNT")
            if binding_count > recorded_count:
                raise ValueError("BLOCKED=V74_DOCUMENT_BINDING_CARDINALITY")
            projection_match = (
                "PLAN_MATCHES_RECORDED_STRING"
                if recorded_count and any(value in recorded for value in refs)
                else "PLAN_DIFFERS_FROM_RECORDED_STRING"
                if recorded_count and refs
                else "NO_PLAN_REFERENCE" if not refs
                else "NO_RECORDED_DECISION"
            )
            document_kind = (
                "NO_PDF_BINDING" if binding_count == 0 else
                "ALL_DECISIONS_PDF_BOUND_METADATA_ONLY"
                if binding_count == recorded_count else "SOME_DECISIONS_PDF_BOUND_METADATA_ONLY"
            )
            decision_document_provenance_matrix[
                record_band + "__" + projection_match + "__" + document_kind
            ] += 1
            # V75: compare the exact legacy source cell with persisted raw
            # decision source and plan's projection, never infer a reference
            # or legal issuance from arbitrary substrings.
            if recorded_count == 1:
                recorded_raw = canonical.get("single_recorded_decision_legacy_raw")
                plan_raw = canonical.get("plan_decision_legacy_raw")
                recorded_date = canonical.get("single_recorded_decision_date")
                plan_date = canonical.get("plan_decision_date")
                if (_present(recorded_raw) and recorded_raw == reference):
                    raw_cohort = "SOURCE_EQUALS_RECORDED_RAW"
                elif (_present(plan_raw) and plan_raw == reference):
                    raw_cohort = "SOURCE_EQUALS_PLAN_RAW_ONLY"
                else:
                    raw_cohort = "SOURCE_NOT_EQUAL_TO_RECORDED_OR_PLAN_RAW"
                decision_raw_source_profile[raw_cohort] += 1
                source_reference = recorded[0] if len(recorded) == 1 else None
                projection_ok = (
                    source_reference is not None
                    and len(refs) == 1
                    and refs[0] == source_reference
                    and _present(recorded_raw)
                    and plan_raw == recorded_raw
                    and _date_stamp(recorded_date) is not None
                    and _date_stamp(plan_date) == _date_stamp(recorded_date)
                )
                decision_projection_integrity[
                    "FULL_REFERENCE_DATE_RAW_MATCH" if projection_ok
                    else "INCOMPLETE_OR_DIFFERENT_PROJECTION_REVIEW"
                ] += 1
                # V76: narrow exception to independent projection dimensions,
                # without Case identifiers, date values or decision strings.
                reference_equal = (
                    source_reference is not None and len(refs) == 1
                    and refs[0] == source_reference
                )
                raw_equal = (_present(recorded_raw) and plan_raw == recorded_raw)
                date_equal = (_date_stamp(recorded_date) is not None
                              and _date_stamp(plan_date) == _date_stamp(recorded_date))
                if not projection_ok:
                    dimension = (
                        ("REFERENCE_OK" if reference_equal else "REFERENCE_DIFFERENT")
                        + "__" + ("RAW_OK" if raw_equal else "RAW_DIFFERENT")
                        + "__" + ("DATE_OK" if date_equal else "DATE_DIFFERENT")
                    )
                    decision_projection_difference_dimensions[dimension] += 1
                decision_raw_source_projection_cross[
                    raw_cohort + "__" + (
                        "FULL_PROJECTION" if projection_ok else "PROJECTION_REVIEW"
                    )
                ] += 1
            else:
                decision_raw_source_profile["NON_SINGLE_DECISION_NOT_COMPARED"] += 1
                decision_projection_integrity["NON_SINGLE_DECISION_NOT_COMPARED"] += 1
        for field, counter in counts.items():
            owner_key = ROW_OWNER[field]
            if canonical.get(owner_key) is None:
                counter["CHILD_OWNER_MISSING"] += 1
                continue
            value = row.get(SOURCE_KEYS[field])
            if field in text_source_kind_by_field:
                source_kind = ("EMPTY" if not _present(value)
                               else "DASH_SENTINEL" if str(value).strip() == "-"
                               else "PRESENT_OTHER")
                text_source_kind_by_field[field][source_kind] += 1
            if field in {"submitted_on", "assessed_on"}:
                result = classify_date(value, canonical.get(field))
            elif field == "inspection_visits":
                result = classify_visits(value, canonical, child_map[canonical["outcome_id"]])
            else:
                result = classify_text(value, canonical.get(field))
            counter[result] += 1
            if (field in alternate_owner_matches and _present(value)
                    and result not in {"EXACT_TEXT", "EMPTY_BOTH"}):
                for alternative in alternative_columns[field]:
                    candidate = canonical.get(alternative)
                    if alternative == "plan_decision_references":
                        # One Case may have several decisions; no arbitrary selection.
                        matched = isinstance(candidate, (list, tuple)) and value in candidate
                    else:
                        matched = candidate == value
                    if matched:
                        alternate_owner_matches[field][alternative] += 1
    if any(sum(c.values()) != len(source) for c in counts.values()):
        raise ValueError("BLOCKED=V64_CLASSIFICATION_SCOPE")
    if sum(visit_storage_shapes.values()) != visit_state_source.get(InspectionPeriodSourceState.KNOWN.value, 0):
        raise ValueError("BLOCKED=V67_VISIT_STORAGE_SCOPE")
    if sum(visit_scalar_evidence.values()) != sum(visit_storage_shapes.values()):
        raise ValueError("BLOCKED=V68_SCALAR_EVIDENCE_SCOPE")
    if sum(visit_start_discrepancy.values()) != visit_scalar_evidence.get(
        "SINGLE_START_ONLY_DIFFERENT_REVIEW", 0
    ):
        raise ValueError("BLOCKED=V69_START_DIFFERENCE_SCOPE")
    if sum(misplaced_assessment_overlap.values()) != alternate_owner_matches[
        "assessment_result"
    ].get("outcome_result", 0):
        raise ValueError("BLOCKED=V70_ASSESSMENT_OVERLAP_SCOPE")
    if sum(visit_assessment_provenance.values()) != len(source):
        raise ValueError("BLOCKED=V71_CROSS_COHORT_SCOPE")
    if sum(v for k, v in visit_assessment_provenance.items()
           if k.endswith("__ASSESSMENT_ALTERNATE_OWNER")) != sum(
               misplaced_assessment_overlap.values()
           ):
        raise ValueError("BLOCKED=V71_ASSESSMENT_CROSS_COHORT")
    if sum(v for k, v in visit_assessment_provenance.items()
           if k.startswith("SCALAR_EQUALS_SOURCE_END__")) != visit_start_discrepancy.get(
               "SINGLE_RANGE_EQUALS_SOURCE_END", 0
           ):
        raise ValueError("BLOCKED=V71_END_DATE_CROSS_COHORT")
    if sum(final_evaluation_overlap.values()) != alternate_owner_matches[
        "outcome_result"
    ].get("final_evaluation", 0):
        raise ValueError("BLOCKED=V71_FINAL_EVALUATION_SCOPE")
    if sum(cross_owner_joint_evidence.values()) != len(source):
        raise ValueError("BLOCKED=V86_JOINT_SCOPE")
    if sum(owner_target_provenance.values()) != len(source):
        raise ValueError("BLOCKED=V87_TARGET_SCOPE")
    if sum(owner_evidence_by_visit_storage.values()) != len(source):
        raise ValueError("BLOCKED=V87_VISIT_SCOPE")
    if sum(owner_audit_footprint_matrix.values()) != len(source):
        raise ValueError("BLOCKED=V88_FOOTPRINT_SCOPE")
    if sum(audit_scope_reconciliation.values()) != len(source):
        raise ValueError("BLOCKED=V90_AUDIT_SCOPE")
    if sum(case_event_metadata_matrix.values()) != len(source):
        raise ValueError("BLOCKED=V91_METADATA_SCOPE")
    if sum(inspection_event_matrix.values()) != len(source):
        raise ValueError("BLOCKED=V91_INSPECTION_EVENT_SCOPE")
    if sum(recovery_barrier_matrix.values()) != len(source):
        raise ValueError("BLOCKED=V89_REVIEW_QUEUE_SCOPE")
    if sum(v92_visit_barriers.values()) != len(source):
        raise ValueError("BLOCKED=V92_VISIT_QUEUE_SCOPE")
    if sum(v92_text_visit_joint.values()) != len(source):
        raise ValueError("BLOCKED=V92_CROSS_QUEUE_SCOPE")
    if sum(v93_scalar_mismatch.values()) != v92_visit_barriers.get(
        "SINGLE_SCALAR_DIFFERENT_PROTECT", 0
    ):
        raise ValueError("BLOCKED=V93_MISMATCH_SCOPE")
    if sum(v93_mismatch_owner_cross.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V93_MISMATCH_CROSS_SCOPE")
    if sum(v94_end_coincidence.values()) != v93_scalar_mismatch.get(
        "START_EQUALS_SOURCE_END_REVIEW", 0
    ):
        raise ValueError("BLOCKED=V94_END_COINCIDENCE_SCOPE")
    if sum(v95_write_footprint.values()) != sum(v94_end_coincidence.values()):
        raise ValueError("BLOCKED=V95_FOOTPRINT_SCOPE")
    if sum(v101_storage_locator.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V101_STORAGE_SCOPE")
    if sum(v101_priority_storage.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V101_PRIORITY_SCOPE")
    for storage, n in v101_storage_locator.items():
        if sum(v for k, v in v101_priority_storage.items()
               if k.endswith("__" + storage)) != n:
            raise ValueError("BLOCKED=V101_STORAGE_MARGINAL")
    for priority, n in v99_priority.items():
        if sum(v for k, v in v101_priority_storage.items()
               if k.startswith(priority + "__")) != n:
            raise ValueError("BLOCKED=V101_PRIORITY_MARGINAL")
    if sum(v100_document_traceability.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V100_TRACEABILITY_SCOPE")
    if sum(v100_priority_traceability.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V100_PRIORITY_TRACEABILITY_SCOPE")
    for trace, n in v100_document_traceability.items():
        if sum(v for k, v in v100_priority_traceability.items()
               if k.endswith("__" + trace)) != n:
            raise ValueError("BLOCKED=V100_TRACEABILITY_MARGINAL")
    for priority, n in v99_priority.items():
        if sum(v for k, v in v100_priority_traceability.items()
               if k.startswith(priority + "__")) != n:
            raise ValueError("BLOCKED=V100_PRIORITY_MARGINAL")
    if sum(v99_minutes_coverage.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V99_MINUTES_SCOPE")
    if sum(v99_priority.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V99_PRIORITY_SCOPE")
    if sum(v99_priority_minutes_cross.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V99_PRIORITY_MINUTES_SCOPE")
    for priority, n in v99_priority.items():
        if sum(v for k, v in v99_priority_minutes_cross.items()
               if k.startswith(priority + "__")) != n:
            raise ValueError("BLOCKED=V99_PRIORITY_MARGINAL")
    for coverage, n in v99_minutes_coverage.items():
        if sum(v for k, v in v99_priority_minutes_cross.items()
               if k.endswith("__" + coverage)) != n:
            raise ValueError("BLOCKED=V99_MINUTES_MARGINAL")
    if sum(v98_review_pointers.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V98_REVIEW_SCOPE")
    if sum(v98_group_review_pointers.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V98_REVIEW_CROSS_SCOPE")
    for context, total in v98_review_pointers.items():
        if sum(v for key, v in v98_group_review_pointers.items()
               if key.endswith("__" + context)) != total:
            raise ValueError("BLOCKED=V98_POINTER_MARGINAL")
    for cause, total in v93_scalar_mismatch.items():
        if sum(v for key, v in v98_group_review_pointers.items()
               if key.startswith(cause + "__")) != total:
            raise ValueError("BLOCKED=V98_CAUSE_MARGINAL")
    if sum(v97_expression_cohorts.values()) != sum(v93_scalar_mismatch.values()):
        raise ValueError("BLOCKED=V97_EXPRESSION_SCOPE")
    if sum(v97_bbkt_source_end.values()) != v93_scalar_mismatch.get(
        "START_EQUALS_SOURCE_END_REVIEW", 0
    ):
        raise ValueError("BLOCKED=V97_BBKT_SCOPE")
    for mismatch_cause, expected in v93_scalar_mismatch.items():
        if sum(v for name, v in v97_expression_cohorts.items()
               if name.startswith(mismatch_cause + "__")) != expected:
            raise ValueError("BLOCKED=V97_MISMATCH_CAUSE_MARGINAL")
    if len(v96_coincidence_windows) + v96_unloaded_windows["COINCIDENCE"] != sum(v94_end_coincidence.values()):
        raise ValueError("BLOCKED=V96_COINCIDENCE_SCOPE")
    if len(v96_offset_control_windows) + v96_unloaded_windows["OFFSET_CONTROL"] != sum(
        count for key, count in v93_scalar_mismatch.items()
        if key.startswith("START_ONLY_OFFSET_")
    ):
        raise ValueError("BLOCKED=V96_CONTROL_SCOPE")
    for cause, count in v93_scalar_mismatch.items():
        if sum(value for key, value in v93_mismatch_owner_cross.items()
               if key.endswith("__" + cause)) != count:
            raise ValueError("BLOCKED=V93_CAUSE_MARGINAL")
    for owner_group, total in recovery_barrier_matrix.items():
        expected = v92_text_visit_joint.get(
            owner_group + "__SINGLE_SCALAR_DIFFERENT_PROTECT", 0
        )
        if sum(value for key, value in v93_mismatch_owner_cross.items()
               if key.startswith(owner_group + "__")) != expected:
            raise ValueError("BLOCKED=V93_OWNER_MARGINAL")
    for review_cohort, total in recovery_barrier_matrix.items():
        if sum(n for k, n in v92_text_visit_joint.items()
               if k.startswith(review_cohort + "__")) != total:
            raise ValueError("BLOCKED=V92_TEXT_MARGINAL")
    for visit_cohort, total in v92_visit_barriers.items():
        if sum(n for k, n in v92_text_visit_joint.items()
               if k.endswith("__" + visit_cohort)) != total:
            raise ValueError("BLOCKED=V92_VISIT_MARGINAL")
    if sum(n for k, n in v92_visit_barriers.items()
           if k not in {"CASE_OWNER_NOT_UNIQUE", "SOURCE_NOT_KNOWN"}) != visit_state_source.get(
               InspectionPeriodSourceState.KNOWN.value, 0
           ):
        raise ValueError("BLOCKED=V92_KNOWN_SOURCE_MARGINAL")
    for cohort, total in cross_owner_joint_evidence.items():
        if sum(n for name, n in owner_target_provenance.items()
               if name == cohort or name.startswith(cohort + "__")) != total:
            raise ValueError("BLOCKED=V87_TARGET_MARGINAL")
        if sum(n for name, n in owner_evidence_by_visit_storage.items()
               if name == cohort or name.startswith(cohort + "__")) != total:
            raise ValueError("BLOCKED=V87_VISIT_MARGINAL")
        if sum(n for name, n in owner_audit_footprint_matrix.items()
               if name == cohort or name.startswith(cohort + "__")) != total:
            raise ValueError("BLOCKED=V88_FOOTPRINT_MARGINAL")
        if sum(n for name, n in audit_scope_reconciliation.items()
               if name == cohort or name.startswith(cohort + "__")) != total:
            raise ValueError("BLOCKED=V90_AUDIT_SCOPE_MARGINAL")
        if sum(n for name, n in case_event_metadata_matrix.items()
               if name == cohort or name.startswith(cohort + "__")) != total:
            raise ValueError("BLOCKED=V91_METADATA_MARGINAL")
        if sum(n for name, n in inspection_event_matrix.items()
               if name == cohort or name.startswith(cohort + "__")) != total:
            raise ValueError("BLOCKED=V91_INSPECTION_EVENT_MARGINAL")
    if sum(n for k, n in recovery_barrier_matrix.items()
           if k.startswith("ASSESSMENT_EMPTY_REVIEW_PROVENANCE__")) != sum(
               misplaced_assessment_overlap.values()
           ):
        raise ValueError("BLOCKED=V89_ASSESSMENT_REVIEW_MARGINAL")
    if sum(n for k, n in recovery_barrier_matrix.items()
           if k.endswith("__GRADE_EMPTY_REVIEW_PROVENANCE")
           or k.endswith("__GRADE_POPULATED_PROTECT_CURRENT")) != sum(
               final_evaluation_overlap.values()
           ):
        raise ValueError("BLOCKED=V89_GRADE_REVIEW_MARGINAL")
    for storage, total in visit_storage_shapes.items():
        if sum(n for name, n in owner_evidence_by_visit_storage.items()
               if name.endswith("__" + storage)) != total:
            raise ValueError("BLOCKED=V87_STORAGE_MARGINAL")
    if sum(v for k, v in cross_owner_joint_evidence.items()
           if k.startswith("ASSESSMENT_IN_OUTCOME__")) != sum(misplaced_assessment_overlap.values()):
        raise ValueError("BLOCKED=V86_ASSESSMENT_JOINT_MARGINAL")
    if sum(v for k, v in cross_owner_joint_evidence.items()
           if k.endswith("__GRADE_IN_FINAL")) != sum(final_evaluation_overlap.values()):
        raise ValueError("BLOCKED=V86_GRADE_JOINT_MARGINAL")
    if sum(decision_reference_plan_scope.values()) != counts[
        "decision_reference"
    ].get("SOURCE_PRESENT_TARGET_EMPTY", 0):
        raise ValueError("BLOCKED=V71_PLAN_REFERENCE_SCOPE")
    if sum(decision_plan_reference_profile.values()) != sum(
        decision_reference_plan_scope.values()
    ):
        raise ValueError("BLOCKED=V72_PLAN_REFERENCE_PROFILE_SCOPE")
    if sum(decision_recorded_source_profile.values()) != sum(
        decision_reference_plan_scope.values()
    ):
        raise ValueError("BLOCKED=V73_RECORDED_DECISION_PROFILE_SCOPE")
    if sum(decision_document_provenance_matrix.values()) != sum(
        decision_recorded_source_profile.values()
    ):
        raise ValueError("BLOCKED=V74_DOCUMENT_PROVENANCE_SCOPE")
    if sum(decision_raw_source_profile.values()) != sum(decision_recorded_source_profile.values()):
        raise ValueError("BLOCKED=V75_RAW_SOURCE_SCOPE")
    if sum(decision_projection_integrity.values()) != sum(decision_recorded_source_profile.values()):
        raise ValueError("BLOCKED=V75_PROJECTION_SCOPE")
    if sum(decision_projection_difference_dimensions.values()) != decision_projection_integrity.get(
        "INCOMPLETE_OR_DIFFERENT_PROJECTION_REVIEW", 0
    ):
        raise ValueError("BLOCKED=V76_PROJECTION_DIFFERENCE_SCOPE")
    if sum(decision_all_case_source_record_profile.values()) != len(source):
        raise ValueError("BLOCKED=V77_ALL_CASE_DECISION_SCOPE")
    if sum(decision_exact_without_record_plan_evidence.values()) != (
        decision_all_case_source_record_profile.get("EXACT_TEXT__NONE", 0)
    ):
        raise ValueError("BLOCKED=V78_EXACT_WITHOUT_RECORD_SCOPE")
    for cohort in ("EXACT_TEXT", "EMPTY_BOTH"):
        if minutes_children is not None and sum(
            value for key, value in decision_no_record_full_minutes_integrity.items()
            if key.startswith(cohort + "__")
        ) != decision_all_case_source_record_profile.get(cohort + "__NONE", 0):
            raise ValueError("BLOCKED=V83_FULL_MINUTES_COHORT")
        if minutes_children is not None and sum(
            value for key, value in decision_unparsed_minutes_source_shapes.items()
            if key.startswith(cohort + "__")
        ) != decision_no_record_full_minutes_integrity.get(
            cohort + "__SOURCE_UNPARSED_RAW_PRESERVED", 0
        ):
            raise ValueError("BLOCKED=V84_UNPARSED_MINUTES_SCOPE")
        if minutes_children is not None and sum(
            value for key, value in decision_sentinel_minutes_integrity.items()
            if key.startswith(cohort + "__")
        ) != decision_unparsed_minutes_source_shapes.get(cohort + "__SENTINEL", 0):
            raise ValueError("BLOCKED=V85_SENTINEL_SCOPE")
        expected_missing_minutes = decision_no_record_minutes_evidence.get(
            cohort + "__SOURCE_PRESENT_TARGET_EMPTY", 0
        )
        if sum(value for key, value in decision_missing_minutes_child_integrity.items()
               if key.startswith(cohort + "__")) != expected_missing_minutes:
            raise ValueError("BLOCKED=V82_CHILD_INTEGRITY_SCOPE")
        if sum(value for key, value in decision_no_record_missing_minutes_source.items()
               if key.startswith(cohort + "__")) != expected_missing_minutes:
            raise ValueError("BLOCKED=V81_MISSING_MINUTES_SOURCE_SCOPE")
        expected = decision_all_case_source_record_profile.get(cohort + "__NONE", 0)
        actual = sum(value for key, value in decision_no_record_visit_assessment_matrix.items()
                     if key.startswith(cohort + "__"))
        if actual != expected:
            raise ValueError("BLOCKED=V79_NO_RECORDED_DECISION_COHORT")
        if sum(value for key, value in decision_no_record_minutes_evidence.items()
               if key.startswith(cohort + "__")) != expected:
            raise ValueError("BLOCKED=V80_MINUTES_EVIDENCE_SCOPE")
    for owner_class, counts_per_class in counts.items():
        if owner_class != "decision_reference":
            continue
        for category, expected_count in counts_per_class.items():
            if sum(v for k, v in decision_all_case_source_record_profile.items()
                   if k == "CASE_OWNER_NOT_UNIQUE" and category == "CASE_OWNER_NOT_UNIQUE"
                   or k.startswith(category + "__")) != expected_count:
                raise ValueError("BLOCKED=V77_DECISION_OWNER_MARGINAL")
    if sum(decision_raw_source_projection_cross.values()) != sum(
        v for k, v in decision_projection_integrity.items()
        if k != "NON_SINGLE_DECISION_NOT_COMPARED"
    ):
        raise ValueError("BLOCKED=V76_SOURCE_PROJECTION_CROSS_SCOPE")
    for raw_cohort, total in decision_raw_source_profile.items():
        if raw_cohort != "NON_SINGLE_DECISION_NOT_COMPARED" and sum(
            n for k, n in decision_raw_source_projection_cross.items()
            if k.startswith(raw_cohort + "__")
        ) != total:
            raise ValueError("BLOCKED=V76_RAW_CROSS_MARGINAL")
    if sum(v for k, v in decision_plan_reference_profile.items()
           if k.endswith("__EXACT_STRING_ONLY")) != decision_reference_plan_scope.get(
               "REFERENCE_MATCH_ONLY", 0
           ):
        raise ValueError("BLOCKED=V72_PLAN_REFERENCE_EXACT_SCOPE")
    return {
        "status": "V64_BUSINESS_FACT_PARITY_READ_ONLY",
        "snapshot_case_scope": len(source),
        "source_owner_cardinality": dict(sorted(owner_discrepancies.items())),
        "field_owners": FACT_OWNERS,
        "field_classes": {f: dict(sorted(c.items())) for f, c in counts.items()},
        "visit_source_state_counts": dict(sorted(visit_state_source.items())),
        "visit_canonical_state_counts": dict(sorted(visit_state_canonical.items())),
        "visit_storage_shape_counts": dict(sorted(visit_storage_shapes.items())),
        "visit_scalar_source_comparison_counts": dict(sorted(visit_scalar_evidence.items())),
        "visit_start_discrepancy_bands": dict(sorted(visit_start_discrepancy.items())),
        "visit_materialization_class_counts": {
            "source_known_target_unmaterialized_review": counts["inspection_visits"].get(
                "VISIT_CANONICAL_UNMATERIALIZED_REVIEW", 0),
            "source_known_legacy_scalar_only_review": counts["inspection_visits"].get(
                "VISIT_LEGACY_SCALAR_ONLY_REVIEW", 0),
            "source_known_segments_different_review": (
                counts["inspection_visits"].get("VISIT_SEGMENT_COUNT_DIFFERENT", 0)
                + counts["inspection_visits"].get("VISIT_SEGMENT_CONTENT_DIFFERENT", 0)
            ),
        },
        "text_source_kind_counts": {
            f: dict(sorted(c.items())) for f, c in text_source_kind_by_field.items()
        },
        "source_equals_alternate_canonical_owner": {
            f: dict(sorted(c.items())) for f, c in alternate_owner_matches.items()
        },
        "assessment_misplacement_outcome_overlap": dict(sorted(misplaced_assessment_overlap.items())),
        "visit_assessment_provenance_matrix": dict(sorted(visit_assessment_provenance.items())),
        "final_evaluation_alternate_owner_classes": dict(sorted(final_evaluation_overlap.items())),
        "cross_owner_joint_evidence_disjoint": dict(sorted(cross_owner_joint_evidence.items())),
        "owner_target_provenance_disjoint": dict(sorted(owner_target_provenance.items())),
        "owner_evidence_by_visit_storage_disjoint": dict(sorted(owner_evidence_by_visit_storage.items())),
        "owner_audit_footprint_disjoint": dict(sorted(owner_audit_footprint_matrix.items())),
        "audit_scope_reconciliation_disjoint": dict(sorted(audit_scope_reconciliation.items())),
        "case_event_metadata_disjoint": dict(sorted(case_event_metadata_matrix.items())),
        "inspection_business_event_disjoint": dict(sorted(inspection_event_matrix.items())),
        "inspection_business_event_proves_edit_history": False,
        "case_event_metadata_aggregate": dict(sorted(case_event_metadata_counts.items())),
        "case_event_metadata_proves_field_history": False,
        "workbook_import_marker_events": workbook_marker_count,
        "workbook_marker_proves_field_level_provenance": False,
        "historical_recovery_review_barriers_disjoint": dict(sorted(recovery_barrier_matrix.items())),
        "v92_visit_recovery_barriers_disjoint": dict(sorted(v92_visit_barriers.items())),
        "v92_text_visit_review_cross_disjoint": dict(sorted(v92_text_visit_joint.items())),
        "v93_scalar_mismatch_disjoint": dict(sorted(v93_scalar_mismatch.items())),
        "v93_mismatch_owner_cross_disjoint": dict(sorted(v93_mismatch_owner_cross.items())),
        "v94_source_end_coincidence_disjoint": dict(sorted(v94_end_coincidence.items())),
        "v95_write_footprint_disjoint": dict(sorted(v95_write_footprint.items())),
        "v96_coincidence_window_concentration": summarize_v96_timestamp_windows(v96_coincidence_windows),
        "v96_offset_control_window_concentration": summarize_v96_timestamp_windows(v96_offset_control_windows),
        "v97_historic_import_expression_by_mismatch_disjoint": dict(sorted(v97_expression_cohorts.items())),
        "v97_bbkt_source_end_relation_disjoint": dict(sorted(v97_bbkt_source_end.items())),
        "v98_document_pointer_presence_disjoint": dict(sorted(v98_review_pointers.items())),
        "v99_minutes_source_end_alignment_disjoint": dict(sorted(v99_minutes_coverage.items())),
        "v100_document_traceability_disjoint": dict(sorted(v100_document_traceability.items())),
        "v101_case_storage_locator_evidence_disjoint": dict(sorted(v101_storage_locator.items())),
        "v101_priority_storage_locator_cross_disjoint": dict(sorted(v101_priority_storage.items())),
        "v101_external_storage_scanned": False,
        "v101_document_binaries_checked": False,
        "v101_absent_record_proves_document_missing": False,
        "v101_physical_paper_inventory_verified": False,
        "v100_priority_document_traceability_cross_disjoint": dict(sorted(v100_priority_traceability.items())),
        "v100_document_version_bytes_verified": False,
        "v100_document_signatures_verified": False,
        "v100_minute_visits_authenticated": False,
        "v100_legal_decision_issuance_verified": False,
        "v100_reviewer_adjudication_present": False,
        "v99_review_priority_disjoint": dict(sorted(v99_priority.items())),
        "v99_priority_minutes_cross_disjoint": dict(sorted(v99_priority_minutes_cross.items())),
        "v99_minutes_dates_prove_visit_dates": False,
        "v99_priority_is_business_approval": False,
        "v99_original_documents_verified": False,
        "v98_mismatch_document_pointer_cross_disjoint": dict(sorted(v98_group_review_pointers.items())),
        "v98_primary_document_authenticity_verified": False,
        "v98_human_adjudications_verified": False,
        "v98_execution_receipt_verified": False,
        "v98_migration_authorized": False,
        "v97_original_import_execution_sha_proven": False,
        "v97_source_at_original_write_proven": False,
        "v97_expression_match_authorizes_repair": False,
        "v96_timestamp_not_loaded": dict(sorted(v96_unloaded_windows.items())),
        "v96_concentrated_windows_prove_common_writer": False,
        "v96_historical_write_operation_proven": False,
        "v95_timestamps_prove_field_edit": False,
        "v95_qualified_importer_build_proven": False,
        "v94_end_coincidence_proves_importer_cause": False,
        "v94_row_version_proves_no_edits": False,
        "v93_mismatch_is_importer_proof": False,
        "v93_scalar_repair_authorized": False,
        "v92_source_version_equivalence_proven": False,
        "v92_review_queue_is_write_authorization": False,
        "historical_auto_recovery_eligible": 0,
        "historical_recovery_gate": "CLOSED_FIELD_LEVEL_PROVENANCE_AND_SOURCE_VERSION_UNPROVEN",
        "decision_reference_plan_scope": dict(sorted(decision_reference_plan_scope.items())),
        "decision_plan_reference_profile": dict(sorted(decision_plan_reference_profile.items())),
        "decision_recorded_source_profile": dict(sorted(decision_recorded_source_profile.items())),
        "decision_document_provenance_matrix": dict(sorted(decision_document_provenance_matrix.items())),
        "decision_raw_source_profile": dict(sorted(decision_raw_source_profile.items())),
        "decision_projection_integrity": dict(sorted(decision_projection_integrity.items())),
        "decision_projection_difference_dimensions": dict(
            sorted(decision_projection_difference_dimensions.items())
        ),
        "decision_raw_source_projection_cross": dict(
            sorted(decision_raw_source_projection_cross.items())
        ),
        "decision_all_case_source_record_profile": dict(
            sorted(decision_all_case_source_record_profile.items())
        ),
        "decision_exact_without_record_plan_evidence": dict(
            sorted(decision_exact_without_record_plan_evidence.items())
        ),
        "decision_no_record_visit_assessment_matrix": dict(
            sorted(decision_no_record_visit_assessment_matrix.items())
        ),
        "decision_no_record_minutes_evidence": dict(
            sorted(decision_no_record_minutes_evidence.items())
        ),
        "decision_no_record_missing_minutes_source": dict(
            sorted(decision_no_record_missing_minutes_source.items())
        ),
        "decision_missing_minutes_child_integrity": dict(
            sorted(decision_missing_minutes_child_integrity.items())
        ),
        "decision_no_record_full_minutes_integrity": dict(
            sorted(decision_no_record_full_minutes_integrity.items())
        ),
        "decision_unparsed_minutes_source_shapes": dict(
            sorted(decision_unparsed_minutes_source_shapes.items())
        ),
        "decision_sentinel_minutes_integrity": dict(
            sorted(decision_sentinel_minutes_integrity.items())
        ),
        "legacy_case_ids_exported": 0,
        "source_values_exported": False,
        "historical_edits_reviewed": False,
        "signed_documents_verified": False,
        "source_version_equivalence_proven": False,
        "historical_writes_authorized": 0,
        "database_writes": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    args = parser.parse_args()
    snapshot_path = args.snapshot.resolve()
    if snapshot_path.name != "legacy_snapshot.json" or snapshot_path.parent.name != "phase3c":
        raise ValueError("BLOCKED=V64_SNAPSHOT_PATH")
    raw = snapshot_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.snapshot_sha256:
        raise ValueError("BLOCKED=V64_SNAPSHOT_SHA")
    source = source_cases(json.loads(raw))
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool
    url = database_url_from_runtime_file("/etc/gxp/runtime.env")
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            conn.exec_driver_sql("SET LOCAL statement_timeout = '30000ms'")
            if conn.exec_driver_sql("SHOW transaction_read_only").scalar_one() != "on":
                raise ValueError("BLOCKED=V64_NOT_READONLY")
            if conn.exec_driver_sql("SELECT current_database()").scalar_one() != REHEARSAL_DB:
                raise ValueError("BLOCKED=V64_DATABASE")
            if conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() != REQUIRED_REVISION:
                raise ValueError("BLOCKED=V64_REVISION")
            rows = [dict(x) for x in conn.execute(text("""
                SELECT c.legacy_inspection_id AS legacy_id, c.id AS case_id,
                       a.id AS application_id, a.submitted_on AS submitted_on,
                       a.dossier_reference AS application_dossier_reference,
                       aa.id AS assessment_id, aa.assessed_on AS assessed_on,
                       aa.assessment_result AS assessment_result,
                       o.id AS outcome_id, o.row_version AS outcome_row_version,
                       o.created_at AS outcome_created_at,
                       o.updated_at AS outcome_updated_at,
                       o.inspected_on AS inspected_on,
                       o.inspected_to_on AS inspected_to_on,
                       o.inspection_period_state AS inspection_period_state,
                       o.decision_reference AS decision_reference,
                       o.bbkt_reference AS bbkt_reference,
                       o.minutes_legacy_raw AS minutes_legacy_raw,
                       o.minutes_recorded_on AS minutes_recorded_on,
                       mins.minutes_child_count AS minutes_child_count,
                       o.outcome_result AS outcome_result,
                       o.final_evaluation AS final_evaluation,
                       ip.decision_references AS plan_decision_references,
                       ip.plan_decision_date AS plan_decision_date,
                       ip.plan_decision_legacy_raw AS plan_decision_legacy_raw,
                       ids.decision_count AS recorded_decision_count,
                       ids.decision_references AS recorded_decision_references,
                       ids.single_recorded_decision_date AS single_recorded_decision_date,
                       ids.single_recorded_decision_legacy_raw AS single_recorded_decision_legacy_raw,
                       bd.document_binding_count AS recorded_decision_document_binding_count,
                       loc.case_storage_binding_count AS v101_case_storage_binding_count,
                       doc.case_document_count AS v101_case_document_count,
                       doc.case_document_version_count AS v101_case_document_version_count,
                       doc.case_version_locator_count AS v101_case_version_locator_count,
                       doc.case_version_checksum_count AS v101_case_version_checksum_count,
                       res.case_resolution_count AS v101_storage_resolution_count
                FROM "case" c
                LEFT JOIN case_application a ON a.case_id=c.id
                LEFT JOIN case_assessment aa ON aa.case_id=c.id
                LEFT JOIN inspection_outcome o ON o.case_id=c.id
                LEFT JOIN LATERAL (
                    SELECT array_remove(array_agg(DISTINCT p.decision_reference), NULL)
                           AS decision_references,
                           max(p.decision_date) AS plan_decision_date,
                           max(p.decision_legacy_raw) AS plan_decision_legacy_raw
                    FROM inspection_plan p WHERE p.case_id=c.id
                ) ip ON TRUE
                LEFT JOIN LATERAL (
                    SELECT count(d.id)::integer AS decision_count,
                           array_remove(array_agg(DISTINCT d.reference), NULL)
                               AS decision_references,
                           max(d.decision_on) AS single_recorded_decision_date,
                           max(d.legacy_raw) AS single_recorded_decision_legacy_raw
                    FROM inspection_plan p2
                    JOIN inspection_decision d ON d.inspection_plan_id=p2.id
                    WHERE p2.case_id=c.id
                ) ids ON TRUE
                LEFT JOIN LATERAL (
                    SELECT count(b.id)::integer AS document_binding_count
                    FROM inspection_plan p3
                    JOIN inspection_decision d3 ON d3.inspection_plan_id=p3.id
                    JOIN qdkt_issued_document_binding b
                      ON b.inspection_decision_id=d3.id
                    WHERE p3.case_id=c.id
                ) bd ON TRUE
                LEFT JOIN LATERAL (
                    SELECT count(sb.id)::integer AS case_storage_binding_count
                    FROM storage_binding sb WHERE sb.case_id=c.id
                ) loc ON TRUE
                LEFT JOIN LATERAL (
                    SELECT count(DISTINCT d.id)::integer AS case_document_count,
                           count(dv.id)::integer AS case_document_version_count,
                           count(dv.id) FILTER (
                               WHERE dv.storage_root IS NOT NULL
                                 AND dv.storage_relative_path IS NOT NULL
                           )::integer AS case_version_locator_count,
                           count(dv.id) FILTER (
                               WHERE dv.checksum_sha256 IS NOT NULL
                           )::integer AS case_version_checksum_count
                    FROM document d
                    LEFT JOIN document_variant v ON v.document_id=d.id
                    LEFT JOIN document_version dv ON dv.document_variant_id=v.id
                    WHERE d.case_id=c.id
                ) doc ON TRUE
                LEFT JOIN LATERAL (
                    SELECT count(sr.id)::integer AS case_resolution_count
                    FROM storage_resolution_log sr WHERE sr.case_id=c.id
                ) res ON TRUE
                LEFT JOIN LATERAL (
                    SELECT count(m.id)::integer AS minutes_child_count
                    FROM inspection_minutes_record m
                    WHERE m.inspection_outcome_id=o.id
                ) mins ON TRUE
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY c.legacy_inspection_id, c.id
                LIMIT 20001
            """)).mappings()]
            if len(rows) >= 20001:
                raise ValueError("BLOCKED=V64_CASE_LIMIT")
            segments = [dict(x) for x in conn.execute(text("""
                SELECT o.id AS outcome_id, p.ordinal, p.started_on, p.ended_on
                FROM inspection_period_segment p
                JOIN inspection_outcome o ON o.id=p.inspection_outcome_id
                JOIN "case" c ON c.id=o.case_id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY o.id, p.ordinal
                LIMIT 20001
            """)).mappings()]
            if len(segments) >= 20001:
                raise ValueError("BLOCKED=V64_SEGMENT_LIMIT")
            minutes_children = [dict(x) for x in conn.execute(text("""
                SELECT o.id AS outcome_id, m.ordinal, m.recorded_on,
                       m.recorded_time, m.legacy_raw, m.source_format, m.precision
                FROM inspection_minutes_record m
                JOIN inspection_outcome o ON o.id=m.inspection_outcome_id
                JOIN "case" c ON c.id=o.case_id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY o.id, m.ordinal
                LIMIT 20001
            """)).mappings()]
            if len(minutes_children) >= 20001:
                raise ValueError("BLOCKED=V82_MINUTES_CHILD_LIMIT")
            # Only the existence of an event for a persisted owner UUID is
            # observed; no audit payload, user ID, action, or private value
            # leaves the read-only transaction. This is NOT field-level
            # historical edit provenance or permission to update.
            audit_footprint_rows = [dict(x) for x in conn.execute(text("""
                WITH scoped_owners AS (
                    SELECT aa.id::text AS owner_id
                    FROM case_assessment aa
                    JOIN "case" c ON c.id=aa.case_id
                    WHERE c.legacy_inspection_id IS NOT NULL
                    UNION
                    SELECT o.id::text AS owner_id
                    FROM inspection_outcome o
                    JOIN "case" c ON c.id=o.case_id
                    WHERE c.legacy_inspection_id IS NOT NULL
                    UNION
                    SELECT c.id::text AS owner_id
                    FROM "case" c
                    WHERE c.legacy_inspection_id IS NOT NULL
                )
                SELECT e.entity_id, count(*)::integer AS event_count
                FROM audit_event e
                JOIN scoped_owners owner ON owner.owner_id=e.entity_id
                GROUP BY e.entity_id
                LIMIT 20001
            """)).mappings()]
            if len(audit_footprint_rows) >= 20001:
                raise ValueError("BLOCKED=V88_FOOTPRINT_LIMIT")
            footprints = {str(x["entity_id"]): x["event_count"] for x in audit_footprint_rows}
            # V91: inspect only boolean structural metadata of Case-scoped
            # audit events. Never export action, actor, payload or field values.
            case_metadata_rows = [dict(x) for x in conn.execute(text("""
                SELECT e.entity_id,
                       count(*)::integer AS events,
                       count(*) FILTER (WHERE lower(e.entity_type) = 'case')::integer
                           AS case_typed,
                       count(*) FILTER (
                           WHERE nullif(btrim(e.changed_fields_json), '') IS NOT NULL
                       )::integer AS change_fields,
                       count(*) FILTER (
                           WHERE nullif(btrim(e.old_values_json), '') IS NOT NULL
                             AND nullif(btrim(e.new_values_json), '') IS NOT NULL
                       )::integer AS old_new_both
                FROM audit_event e
                JOIN "case" c ON c.id::text=e.entity_id
                WHERE c.legacy_inspection_id IS NOT NULL
                GROUP BY e.entity_id
                LIMIT 20001
            """)).mappings()]
            if len(case_metadata_rows) >= 20001:
                raise ValueError("BLOCKED=V91_METADATA_LIMIT")
            metadata = {str(x["entity_id"]): {
                k: x[k] for k in ("events", "case_typed", "change_fields", "old_new_both")
            } for x in case_metadata_rows}
            # InspectionEvent is a separate business-event timeline, not
            # a change log. Export only scoped aggregate event cardinality.
            business_rows = [dict(x) for x in conn.execute(text("""
                SELECT ev.case_id::text AS case_id, count(*)::integer AS event_count
                FROM inspection_event ev
                JOIN "case" c ON c.id=ev.case_id
                WHERE c.legacy_inspection_id IS NOT NULL
                GROUP BY ev.case_id
                LIMIT 20001
            """)).mappings()]
            if len(business_rows) >= 20001:
                raise ValueError("BLOCKED=V91_BUSINESS_EVENT_LIMIT")
            business_events = {str(x["case_id"]): x["event_count"] for x in business_rows}
            marker_count = conn.execute(text("""
                SELECT count(*)::integer
                FROM audit_event e
                WHERE e.action = 'phase2_import_completed'
                  AND e.entity_type = 'legacy_workbook_snapshot'
                  AND e.entity_id = 'Danh sach Kiem tra GPs.xlsb'
            """)).scalar_one()
            result = audit_fields(
                source, rows, segments, minutes_children, footprints,
                case_audit_footprints=footprints, workbook_marker_count=marker_count,
                case_event_metadata=metadata, inspection_event_counts=business_events,
            )
            conn.rollback()
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        if isinstance(error, ValueError) and str(error).startswith("BLOCKED=V64_"):
            print(str(error))
        else:
            print("BLOCKED=V64_AUDIT_FAILED")
        raise SystemExit(2)
