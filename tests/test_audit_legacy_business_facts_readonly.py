"""V64 positive and negative proof of independent field owners (no DB writes)."""
from datetime import date, datetime
from copy import deepcopy
from collections import Counter
import json
from pathlib import Path

import pytest

from tools.audit_legacy_business_facts_readonly import (
    classify_date, classify_text, classify_visits, classify_legacy_scalar_evidence,
    classify_scalar_start_discrepancy, classify_legacy_source_granularity, audit_fields,
    source_cases, FACT_OWNERS, classify_v92_visit_recovery_barrier,
    classify_v93_scalar_mismatch,
    classify_v94_source_end_coincidence,
    classify_v95_end_coincidence_write_footprint,
    classify_v96_timestamp_window, summarize_v96_timestamp_windows,
    classify_v97_historic_expression,
    classify_v98_documentary_review_context,
    classify_v99_minutes_coverage, classify_v99_review_priority,
    classify_v100_document_traceability,
    classify_v101_storage_locator_evidence,
)


def source_row():
    return {
        "submitted_at": "2024-04-01",
        "assessed_at": "2024-04-03",
        "assessment_result": "Đạt",
        "inspected_at": "15-17/10/2025",
        "decision_reference": "QĐ-001",
        "outcome_result": "A",
    }


def canonical_row():
    return {
        "legacy_id": 1,
        "application_id": "a1",
        "assessment_id": "aa1",
        "outcome_id": "o1",
        "submitted_on": datetime(2024, 4, 1),
        "assessed_on": datetime(2024, 4, 3),
        "assessment_result": "Đạt",
        "inspected_on": date(2025, 10, 15),
        "inspected_to_on": date(2025, 10, 17),
        "inspection_period_state": "KNOWN",
        "decision_reference": "QĐ-001",
        "outcome_result": "A",
        "recorded_decision_count": 0,
        "recorded_decision_references": [],
        "recorded_decision_document_binding_count": 0,
        "bbkt_reference": None,
        "minutes_legacy_raw": None,
        "minutes_child_count": 0,
    }


def segments_single():
    return [{
        "outcome_id": "o1", "ordinal": 1,
        "started_on": date(2025, 10, 15),
        "ended_on": date(2025, 10, 17),
    }]


def test_v64_independent_owners_all_equal():
    result = audit_fields({1: source_row()}, [canonical_row()], segments_single())
    for field in FACT_OWNERS:
        expected = "VISIT_EXACT" if field == "inspection_visits" else (
            "EXACT_DATE" if field in {"submitted_on", "assessed_on"} else "EXACT_TEXT"
        )
        assert result["field_classes"][field] == {expected: 1}
    assert result["database_writes"] == 0


@pytest.mark.parametrize("field,expected", [
    ("submitted_on", "DATE_DIFFERENT_REVIEW"),
    ("assessed_on", "DATE_DIFFERENT_REVIEW"),
    ("assessment_result", "TEXT_DIFFERENT_REVIEW"),
    ("decision_reference", "TEXT_DIFFERENT_REVIEW"),
    ("outcome_result", "TEXT_DIFFERENT_REVIEW"),
])
def test_v64_one_owner_change_does_not_mask_other_fields(field, expected):
    row = canonical_row()
    row[field] = date(2024, 5, 1) if field in {"submitted_on", "assessed_on"} else "DIFFERENT"
    result = audit_fields({1: source_row()}, [row], segments_single())
    assert result["field_classes"][field] == {expected: 1}
    for other in FACT_OWNERS:
        if other != field:
            assert list(result["field_classes"][other].values()) == [1]
            assert expected not in result["field_classes"][other]


def test_v64_multivisit_not_collapsed_into_envelope():
    row = canonical_row()
    row.update(inspected_on=None, inspected_to_on=None)
    source = source_row()
    source["inspected_at"] = "15-17/10/2025; 21/11/2025"
    segments = segments_single() + [{
        "outcome_id": "o1", "ordinal": 2,
        "started_on": date(2025, 11, 21),
        "ended_on": date(2025, 11, 21),
    }]
    assert audit_fields({1: source}, [row], segments)["field_classes"]["inspection_visits"] == {"VISIT_EXACT": 1}
    row["inspected_on"] = date(2025, 10, 15)
    assert classify_visits(source["inspected_at"], row, segments) == "VISIT_MULTISEGMENT_SCALAR_PRESENT_REVIEW"


@pytest.mark.parametrize("mutate,expected", [
    (lambda o,s: s.pop(), "VISIT_SEGMENTS_MISSING_WITH_SCALAR_REVIEW"),
    (lambda o,s: s[0].update(ordinal=2), "VISIT_SEGMENT_CONTENT_DIFFERENT"),
    (lambda o,s: s[0].update(ended_on=date(2025, 10, 18)), "VISIT_SEGMENT_CONTENT_DIFFERENT"),
    (lambda o,s: o.update(inspection_period_state="MISSING"), "VISIT_STATE_DIFFERENT_REVIEW"),
    (lambda o,s: o.update(inspected_to_on=None), "VISIT_SINGLETON_SCALAR_DIFFERENT"),
])
def test_v64_fail_closed_visits(mutate, expected):
    row = canonical_row()
    segments = segments_single()
    mutate(row, segments)
    assert classify_visits(source_row()["inspected_at"], row, segments) == expected


def test_v64_missing_canonical_child_and_unknown_date_not_equal():
    row = canonical_row()
    row["assessment_id"] = None
    result = audit_fields({1: source_row()}, [row], segments_single())
    assert result["field_classes"]["assessment_result"] == {"CHILD_OWNER_MISSING": 1}
    assert result["field_classes"]["assessed_on"] == {"CHILD_OWNER_MISSING": 1}
    assert classify_date("unknown", None) == "SOURCE_DATE_UNPARSED"
    assert classify_date("-", None) == "EMPTY_BOTH"
    assert classify_date("", date(2024, 4, 1)) == "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"
    assert classify_text("", "Manual edit") == "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"


def test_v64_frozen_1496_scope_and_owner_separation():
    snap = json.loads(Path("artifacts/phase3c/legacy_snapshot.json").read_text(encoding="utf-8"))
    cases = source_cases(snap)
    assert len(cases) == 1496
    assert source_cases(snap)[1455].get("assessment_result") is not None
    assert "inspection_visits" in FACT_OWNERS
    assert FACT_OWNERS["assessment_result"] != FACT_OWNERS["outcome_result"]


def test_v64_owner_cardinality_and_orphan_segment_fences():
    src = {1: source_row()}
    rows = [canonical_row(), deepcopy(canonical_row())]
    result = audit_fields(src, rows, [])
    assert result["source_owner_cardinality"] == {"CANONICAL_CASE_DUPLICATE": 1}
    assert result["visit_assessment_provenance_matrix"] == {"CASE_OWNER_NOT_UNIQUE": 1}
    for count in result["field_classes"].values():
        assert count == {"CASE_OWNER_NOT_UNIQUE": 1}
    with pytest.raises(ValueError, match="V64_ORPHAN_SEGMENT"):
        audit_fields(src, [canonical_row()], [{"outcome_id": "other", "ordinal": 1}])


def test_v65_missing_canonical_period_state_does_not_mask_child_integrity():
    owner = canonical_row()
    owner["inspection_period_state"] = None
    assert classify_visits(source_row()["inspected_at"], owner, segments_single()) == (
        "VISIT_CANONICAL_STATE_MISSING_SEGMENTS_EXACT"
    )
    assert classify_visits(source_row()["inspected_at"], owner, []) == (
        "VISIT_LEGACY_SCALAR_ONLY_REVIEW"
    )
    owner.update(inspected_on=None, inspected_to_on=None)
    assert classify_visits(source_row()["inspected_at"], owner, []) == (
        "VISIT_CANONICAL_UNMATERIALIZED_REVIEW"
    )
    owner["inspected_to_on"] = date(2025, 10, 18)
    assert classify_visits(source_row()["inspected_at"], owner, segments_single()) == (
        "VISIT_SINGLETON_SCALAR_DIFFERENT"
    )


def test_v65_missing_canonical_period_state_without_dates_distinct_from_source():
    row = canonical_row()
    row.update(inspection_period_state=None, inspected_on=None, inspected_to_on=None)
    assert classify_visits("", row, []) == "VISIT_CANONICAL_STATE_MISSING_NO_DATES"
    row["inspected_on"] = date(2024, 1, 1)
    assert classify_visits("", row, []) == "VISIT_UNPARSED_TARGET_DATES_REVIEW"


def test_v65_owner_provenance_summary_never_emits_source_strings():
    source = source_row()
    source["assessment_result"] = "-"
    result = audit_fields({1: source}, [canonical_row()], segments_single())
    assert result["text_source_kind_counts"]["assessment_result"] == {"DASH_SENTINEL": 1}
    assert result["visit_source_state_counts"] == {"KNOWN": 1}
    assert result["visit_canonical_state_counts"] == {"KNOWN": 1}
    assert result["source_values_exported"] is False



def test_v65_cross_owner_occurrence_is_only_diagnostic_not_mapping():
    source = source_row()
    row = canonical_row()
    row.update(
        assessment_result=None,
        outcome_result="Đạt",
        decision_reference=None,
        application_dossier_reference="QĐ-001",
        plan_decision_references=["QĐ-OTHER", "QĐ-001"],
        final_evaluation="A",
    )
    report = audit_fields({1: source}, [row], segments_single())
    assert report["field_classes"]["assessment_result"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert report["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert report["field_classes"]["outcome_result"] == {
        "TEXT_DIFFERENT_REVIEW": 1
    }
    assert report["source_equals_alternate_canonical_owner"] == {
        "assessment_result": {"outcome_result": 1},
        "decision_reference": {"plan_decision_references": 1},
        "outcome_result": {"final_evaluation": 1},
    }
    assert report["historical_writes_authorized"] == 0


def test_v65_identical_primary_owner_is_not_counted_as_alternate_evidence():
    report = audit_fields({1: source_row()}, [canonical_row()], segments_single())
    assert report["source_equals_alternate_canonical_owner"] == {
        "assessment_result": {},
        "decision_reference": {},
        "outcome_result": {},
    }


def test_v66_missing_visit_is_unmaterialized_review_not_accepted():
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=None, inspected_to_on=None)
    report = audit_fields({1: source_row()}, [owner], [])
    assert report["field_classes"]["inspection_visits"] == {
        "VISIT_CANONICAL_UNMATERIALIZED_REVIEW": 1
    }
    assert report["visit_materialization_class_counts"] == {
        "source_known_target_unmaterialized_review": 1,
        "source_known_legacy_scalar_only_review": 0,
        "source_known_segments_different_review": 0,
    }
    assert report["historical_writes_authorized"] == 0
    assert report["database_writes"] == 0


def test_v66_partial_or_conflicting_segments_stay_different_not_unmaterialized():
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=None, inspected_to_on=None)
    source = source_row()
    source["inspected_at"] = "15-17/10/2025; 21/11/2025"
    report = audit_fields({1: source}, [owner], segments_single())
    assert report["field_classes"]["inspection_visits"] == {
        "VISIT_SEGMENT_COUNT_DIFFERENT": 1
    }
    assert report["visit_materialization_class_counts"] == {
        "source_known_target_unmaterialized_review": 0,
        "source_known_legacy_scalar_only_review": 0,
        "source_known_segments_different_review": 1,
    }


def test_v66_multiple_plan_decisions_do_not_create_owner_duplicate_or_auto_match():
    source = source_row()
    owner = canonical_row()
    owner.update(decision_reference=None, plan_decision_references=["QĐ-OTHER", "QĐ-001"])
    result = audit_fields({1: source}, [owner], segments_single())
    assert result["source_owner_cardinality"] == {}
    assert result["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert result["source_equals_alternate_canonical_owner"]["decision_reference"] == {
        "plan_decision_references": 1
    }
    owner["plan_decision_references"] = ["QĐ-OTHER", "QĐ-ANOTHER"]
    negative = audit_fields({1: source}, [owner], segments_single())
    assert negative["source_equals_alternate_canonical_owner"]["decision_reference"] == {}


def test_v66_plan_decision_reference_string_fails_closed_not_fake_membership():
    owner = canonical_row()
    owner.update(decision_reference=None, plan_decision_references="QĐ-001")
    with pytest.raises(ValueError, match="BLOCKED=V71_PLAN_REFERENCE_SHAPE"):
        audit_fields({1: source_row()}, [owner], segments_single())


def test_v66_dossier_reference_duplicate_is_not_independent_decision_evidence():
    row = canonical_row()
    row.update(decision_reference=None, application_dossier_reference="QĐ-001", plan_decision_references=[])
    report = audit_fields({1: source_row()}, [row], segments_single())
    assert report["field_classes"]["decision_reference"] == {"SOURCE_PRESENT_TARGET_EMPTY": 1}
    assert report["source_equals_alternate_canonical_owner"]["decision_reference"] == {}
    assert report["historical_writes_authorized"] == 0


@pytest.mark.parametrize("start,end,expected_storage", [
    (date(2025, 10, 15), date(2025, 10, 17), "NO_SEGMENTS_BOTH_SCALARS"),
    (date(2025, 10, 15), None, "NO_SEGMENTS_PARTIAL_SCALAR"),
    (None, None, "NO_SEGMENTS_NO_SCALARS"),
])
def test_v67_no_segments_with_legacy_scalar_shapes(start, end, expected_storage):
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=start, inspected_to_on=end)
    report = audit_fields({1: source_row()}, [owner], [])
    expected = ("VISIT_CANONICAL_UNMATERIALIZED_REVIEW" if start is None
                else "VISIT_LEGACY_SCALAR_ONLY_REVIEW")
    assert report["field_classes"]["inspection_visits"] == {expected: 1}
    assert report["visit_storage_shape_counts"] == {expected_storage: 1}
    assert report["database_writes"] == 0


def test_v67_scalar_only_is_not_accepted_even_when_scalar_dates_match():
    owner = canonical_row()
    owner.update(inspection_period_state=None)
    assert classify_visits(source_row()["inspected_at"], owner, []) == (
        "VISIT_LEGACY_SCALAR_ONLY_REVIEW"
    )


def test_v67_known_state_still_does_not_equate_scalar_to_child_segment():
    owner = canonical_row()
    assert classify_visits(source_row()["inspected_at"], owner, []) == (
        "VISIT_SEGMENTS_MISSING_WITH_SCALAR_REVIEW"
    )
    owner.update(inspected_on=None, inspected_to_on=None)
    assert classify_visits(source_row()["inspected_at"], owner, []) == (
        "VISIT_SEGMENTS_MISSING_REVIEW"
    )


def test_v67_partial_child_materialization_keeps_real_count_mismatch():
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=None, inspected_to_on=None)
    source = source_row()
    source["inspected_at"] = "15-17/10/2025; 21/11/2025"
    report = audit_fields({1: source}, [owner], segments_single())
    assert report["visit_storage_shape_counts"] == {"SEGMENTS_PRESENT": 1}
    assert report["field_classes"]["inspection_visits"] == {
        "VISIT_SEGMENT_COUNT_DIFFERENT": 1
    }


@pytest.mark.parametrize("source,start,end,expected", [
    ("15-17/10/2025", date(2025,10,15), date(2025,10,17), "SINGLE_BOTH_EXACT"),
    ("15-17/10/2025", date(2025,10,15), None, "SINGLE_START_ONLY_EXACT"),
    ("15-17/10/2025", None, date(2025,10,17), "SINGLE_END_ONLY_EXACT"),
    ("15-17/10/2025", date(2025,10,16), None, "SINGLE_START_ONLY_DIFFERENT_REVIEW"),
    ("15-17/10/2025", None, date(2025,10,16), "SINGLE_END_ONLY_DIFFERENT_REVIEW"),
    ("15-17/10/2025", date(2025,10,15), date(2025,10,18), "SINGLE_BOTH_DIFFERENT_REVIEW"),
    ("15-17/10/2025", None, None, "NO_SCALARS"),
    ("15-17/10/2025; 21/11/2025", date(2025,10,15), None, "MULTI_SOURCE_SCALAR_AMBIGUOUS_REVIEW"),
    ("15-17/10/2025; 21/11/2025", date(2025,10,15), date(2025,10,17), "MULTI_SOURCE_SCALAR_AMBIGUOUS_REVIEW"),
    ("15-17/10/2025", "not-a-date", None, "SCALAR_DATE_INVALID_REVIEW"),
])
def test_v68_scalar_source_comparison_positive_negative(source, start, end, expected):
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=start, inspected_to_on=end)
    assert classify_legacy_scalar_evidence(source, owner, []) == expected


def test_v68_no_scalar_source_comparison_for_nonknown_source():
    assert classify_legacy_scalar_evidence("", canonical_row(), []) is None


def test_v68_child_segments_are_not_inferred_from_matching_scalar_dates():
    owner = canonical_row()
    assert classify_legacy_scalar_evidence(source_row()["inspected_at"], owner, segments_single()) == "CHILD_SEGMENTS_PRESENT"
    result = audit_fields({1: source_row()}, [owner], [])
    assert result["field_classes"]["inspection_visits"] == {
        "VISIT_SEGMENTS_MISSING_WITH_SCALAR_REVIEW": 1
    }
    assert result["visit_scalar_source_comparison_counts"] == {"SINGLE_BOTH_EXACT": 1}
    assert result["database_writes"] == 0


def test_v68_multivisit_cohort_still_requires_human_validation():
    source = source_row()
    source["inspected_at"] = "15-17/10/2025; 21/11/2025"
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=date(2025,10,15), inspected_to_on=None)
    report = audit_fields({1: source}, [owner], [])
    assert report["visit_scalar_source_comparison_counts"] == {
        "MULTI_SOURCE_SCALAR_AMBIGUOUS_REVIEW": 1
    }
    assert report["field_classes"]["inspection_visits"] == {"VISIT_LEGACY_SCALAR_ONLY_REVIEW": 1}


@pytest.mark.parametrize("source,scalar,expected", [
    ("15-17/10/2025", date(2025, 10, 17), "EQUALS_SOURCE_END"),
    ("15-17/10/2025", date(2025, 10, 16), "AFTER_1_TO_7_DAYS"),
    ("15-17/10/2025", date(2025, 10, 14), "BEFORE_1_TO_7_DAYS"),
    ("15-17/10/2025", date(2025, 9, 30), "BEFORE_8_TO_31_DAYS"),
    ("15-17/10/2025", date(2025, 11, 20), "AFTER_32_TO_366_DAYS"),
    ("15-17/10/2025", date(2024, 8, 1), "BEFORE_OVER_366_DAYS"),
    ("03/10/2025", date(2025, 3, 10), "DAY_MONTH_SWAPPED"),
])
def test_v69_start_discrepancy_bands(source, scalar, expected):
    owner = canonical_row()
    owner.update(inspected_on=scalar, inspected_to_on=None)
    assert classify_scalar_start_discrepancy(source, owner, []) == expected


def test_v69_no_diagnostic_for_matching_or_multivisit():
    owner = canonical_row()
    owner.update(inspected_on=date(2025,10,15), inspected_to_on=None)
    assert classify_scalar_start_discrepancy(source_row()["inspected_at"], owner, []) is None
    assert classify_scalar_start_discrepancy("15-17/10/2025; 21/11/2025", owner, []) is None
    assert classify_scalar_start_discrepancy("15-17/10/2025", owner, segments_single()) is None
    assert classify_legacy_source_granularity("15-17/10/2025") == "SINGLE_RANGE"
    assert classify_legacy_source_granularity("15/10/2025") == "SINGLE_DAY"
    assert classify_legacy_source_granularity("15/10/2025; 21/11/2025") == "MULTI_PERIOD"


def test_v69_mismatch_bands_sum_matches_different_only():
    source = source_row()
    owner = canonical_row()
    owner.update(inspection_period_state=None, inspected_on=date(2025,10,17), inspected_to_on=None)
    report = audit_fields({1: source}, [owner], [])
    assert report["visit_scalar_source_comparison_counts"] == {
        "SINGLE_START_ONLY_DIFFERENT_REVIEW": 1
    }
    assert report["visit_start_discrepancy_bands"] == {
        "SINGLE_RANGE_EQUALS_SOURCE_END": 1
    }
    assert report["database_writes"] == 0
    owner["inspected_on"] = date(2025,10,15)
    matching = audit_fields({1: source}, [owner], [])
    assert matching["visit_start_discrepancy_bands"] == {}


@pytest.mark.parametrize("source_outcome,expected_class", [
    ("A", "TEXT_DIFFERENT_REVIEW"),
    ("Đạt", "EXACT_TEXT"),
    ("", "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"),
])
def test_v70_assessment_wrong_owner_cohort_cross_tab_without_auto_accept(
    source_outcome, expected_class
):
    source = source_row()
    source["outcome_result"] = source_outcome
    canonical = canonical_row()
    canonical.update(assessment_result=None, outcome_result="Đạt")
    result = audit_fields({1: source}, [canonical], segments_single())
    assert result["assessment_misplacement_outcome_overlap"] == {expected_class: 1}
    assert result["field_classes"]["assessment_result"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert result["source_equals_alternate_canonical_owner"]["assessment_result"] == {
        "outcome_result": 1
    }
    assert result["database_writes"] == 0
    assert result["historical_writes_authorized"] == 0


def test_v70_no_misplacement_overlap_when_correct_owner_populated():
    result = audit_fields({1: source_row()}, [canonical_row()], segments_single())
    assert result["assessment_misplacement_outcome_overlap"] == {}


def test_v71_end_date_and_wrong_owner_cohort_intersection_is_not_double_counted():
    source = source_row()
    canonical = canonical_row()
    canonical.update(
        inspected_on=date(2025, 10, 17), inspected_to_on=None,
        inspection_period_state=None, assessment_result=None,
        outcome_result="Đạt",
    )
    report = audit_fields({1: source}, [canonical], [])
    assert report["visit_assessment_provenance_matrix"] == {
        "SCALAR_EQUALS_SOURCE_END__ASSESSMENT_ALTERNATE_OWNER": 1,
    }
    assert report["visit_start_discrepancy_bands"] == {
        "SINGLE_RANGE_EQUALS_SOURCE_END": 1,
    }
    assert report["assessment_misplacement_outcome_overlap"] == {
        "TEXT_DIFFERENT_REVIEW": 1,
    }
    assert report["field_classes"]["assessment_result"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1,
    }
    assert report["database_writes"] == 0
    assert report["historical_writes_authorized"] == 0


def test_v71_independent_owner_change_does_not_mask_end_date_pattern():
    source = source_row()
    canonical = canonical_row()
    canonical.update(
        inspected_on=date(2025, 10, 17), inspected_to_on=None,
        inspection_period_state=None,
    )
    report = audit_fields({1: source}, [canonical], [])
    assert report["visit_assessment_provenance_matrix"] == {
        "SCALAR_EQUALS_SOURCE_END__NO_ASSESSMENT_ALTERNATE_OWNER": 1,
    }
    assert report["assessment_misplacement_outcome_overlap"] == {}


def test_v71_wrong_owner_does_not_imply_end_date_projection():
    canonical = canonical_row()
    canonical.update(
        inspected_on=date(2025, 10, 15), inspected_to_on=None,
        inspection_period_state=None, assessment_result=None,
        outcome_result="Đạt",
    )
    report = audit_fields({1: source_row()}, [canonical], [])
    assert report["visit_assessment_provenance_matrix"] == {
        "NO_START_MISMATCH__ASSESSMENT_ALTERNATE_OWNER": 1,
    }


def test_v71_nonknown_source_stays_outside_known_visit_cohort():
    source = source_row()
    source["inspected_at"] = "-"
    canonical = canonical_row()
    canonical.update(inspected_on=None, inspected_to_on=None, inspection_period_state=None)
    report = audit_fields({1: source}, [canonical], [])
    assert report["visit_assessment_provenance_matrix"] == {
        "SOURCE_VISIT_NOT_KNOWN__NO_ASSESSMENT_ALTERNATE_OWNER": 1
    }
    assert report["visit_start_discrepancy_bands"] == {}


@pytest.mark.parametrize("refs,expected", [
    ([], "NO_NONEMPTY_PLAN_REFERENCE"),
    (["QĐ-OTHER"], "OTHER_PLAN_REFERENCES_ONLY"),
    (["QĐ-001", "QĐ-OTHER"], "REFERENCE_MATCH_ONLY"),
])
def test_v71_decision_plan_reference_shape_is_evidence_only(refs, expected):
    canonical = canonical_row()
    canonical.update(decision_reference=None, plan_decision_references=refs)
    result = audit_fields({1: source_row()}, [canonical], segments_single())
    assert result["decision_reference_plan_scope"] == {expected: 1}
    assert result["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert result["historical_writes_authorized"] == 0


def test_v71_decision_plan_scope_does_not_count_normal_reference():
    result = audit_fields({1: source_row()}, [canonical_row()], segments_single())
    assert result["decision_reference_plan_scope"] == {}


def test_v71_final_evaluation_cross_tab_is_not_auto_canonical_match():
    source = source_row()
    canonical = canonical_row()
    canonical.update(outcome_result="Đạt", final_evaluation="A")
    result = audit_fields({1: source}, [canonical], segments_single())
    assert result["final_evaluation_alternate_owner_classes"] == {
        "TEXT_DIFFERENT_REVIEW": 1
    }
    assert result["field_classes"]["outcome_result"] == {
        "TEXT_DIFFERENT_REVIEW": 1
    }
    assert result["database_writes"] == 0


def test_v71_final_evaluation_coincidence_requires_distinct_owner():
    source = source_row()
    canonical = canonical_row()
    canonical.update(outcome_result="A", final_evaluation="A")
    result = audit_fields({1: source}, [canonical], segments_single())
    assert result["final_evaluation_alternate_owner_classes"] == {}
    assert result["field_classes"]["outcome_result"] == {"EXACT_TEXT": 1}


@pytest.mark.parametrize("refs,expected_profile,expected_scope", [
    ([], "ZERO__NO_REFERENCE_MATCH_REVIEW", "NO_NONEMPTY_PLAN_REFERENCE"),
    (["OTHER"], "ONE__NO_REFERENCE_MATCH_REVIEW", "OTHER_PLAN_REFERENCES_ONLY"),
    (["QĐ-001"], "ONE__EXACT_STRING_ONLY", "REFERENCE_MATCH_ONLY"),
    ([" QĐ-001 "], "ONE__TRIM_ONLY_REVIEW", "OTHER_PLAN_REFERENCES_ONLY"),
    (["OTHER", "QĐ-001"], "TWO__EXACT_STRING_ONLY", "REFERENCE_MATCH_ONLY"),
    (["OTHER", " QĐ-001 "], "TWO__TRIM_ONLY_REVIEW", "OTHER_PLAN_REFERENCES_ONLY"),
    (["A", "B", "C"], "THREE_OR_MORE__NO_REFERENCE_MATCH_REVIEW",
     "OTHER_PLAN_REFERENCES_ONLY"),
])
def test_v72_plan_reference_profile_does_not_auto_equate_formatted_text(
    refs, expected_profile, expected_scope
):
    canonical = canonical_row()
    canonical.update(decision_reference=None, plan_decision_references=refs)
    result = audit_fields({1: source_row()}, [canonical], segments_single())
    assert result["decision_plan_reference_profile"] == {expected_profile: 1}
    assert result["decision_reference_plan_scope"] == {expected_scope: 1}
    assert result["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert result["historical_writes_authorized"] == 0
    assert result["database_writes"] == 0


def test_v72_canonical_decision_exact_does_not_enter_missing_owner_profile():
    report = audit_fields({1: source_row()}, [canonical_row()], segments_single())
    assert report["decision_plan_reference_profile"] == {}
    assert report["decision_reference_plan_scope"] == {}


def test_v72_non_string_plan_reference_fails_closed():
    row = canonical_row()
    row.update(decision_reference=None, plan_decision_references=[123])
    with pytest.raises(ValueError, match="BLOCKED=V72_PLAN_REFERENCE_TYPE"):
        audit_fields({1: source_row()}, [row], segments_single())


@pytest.mark.parametrize("refs", [
    [""], ["  "], ["", "  "],
])
def test_v72_blank_plan_reference_does_not_count_as_issued_or_nonempty(refs):
    row = canonical_row()
    row.update(decision_reference=None, plan_decision_references=refs)
    report = audit_fields({1: source_row()}, [row], segments_single())
    assert report["decision_reference_plan_scope"] == {
        "NO_NONEMPTY_PLAN_REFERENCE": 1
    }
    assert report["decision_plan_reference_profile"] == {
        "ZERO__NO_REFERENCE_MATCH_REVIEW": 1
    }
    assert report["historical_writes_authorized"] == 0


@pytest.mark.parametrize("record_count,references,expected", [
    (0, [], "ZERO__NO_RECORDED_DECISION_SOURCE"),
    (1, ["OTHER"], "ONE__OTHER_DECISION_SOURCE_RECORDED_REVIEW"),
    (1, ["QĐ-001"], "ONE__SOURCE_STRING_RECORDED_REVIEW"),
    (2, ["OTHER", "QĐ-001"], "MULTIPLE__SOURCE_STRING_RECORDED_REVIEW"),
    (3, ["OTHER", "ALSO_OTHER"], "MULTIPLE__OTHER_DECISION_SOURCE_RECORDED_REVIEW"),
])
def test_v73_decision_source_rows_are_distinct_from_plan_projection(
    record_count, references, expected
):
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["OTHER_PLAN_PROJECTION"],
        recorded_decision_count=record_count,
        recorded_decision_references=references,
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_recorded_source_profile"] == {expected: 1}
    assert report["decision_plan_reference_profile"] == {
        "ONE__NO_REFERENCE_MATCH_REVIEW": 1
    }
    assert report["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert report["historical_writes_authorized"] == 0


@pytest.mark.parametrize("count,references,error", [
    (None, [], "BLOCKED=V73_RECORDED_DECISION_COUNT"),
    (-1, [], "BLOCKED=V73_RECORDED_DECISION_COUNT"),
    (1, ["A", "B"], "BLOCKED=V73_RECORDED_DECISION_CARDINALITY"),
    (1, [""], "BLOCKED=V73_RECORDED_DECISION_REFERENCE"),
    (1, [3], "BLOCKED=V73_RECORDED_DECISION_REFERENCE"),
    (1, "QĐ-001", "BLOCKED=V73_RECORDED_DECISION_SHAPE"),
])
def test_v73_recorded_decision_source_malformed_fails_closed(count,references,error):
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["OTHER"],
        recorded_decision_count=count,
        recorded_decision_references=references,
    )
    with pytest.raises(ValueError, match=error):
        audit_fields({1: source_row()}, [canonical], segments_single())


def test_v73_recorded_decision_not_inferred_from_plan_reference():
    canonical = canonical_row()
    canonical.update(decision_reference=None, plan_decision_references=["QĐ-001"])
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_reference_plan_scope"] == {"REFERENCE_MATCH_ONLY":1}
    assert report["decision_recorded_source_profile"] == {
        "ZERO__NO_RECORDED_DECISION_SOURCE": 1
    }


@pytest.mark.parametrize("record_count,refs,plan_refs,binding_count,expected", [
    (0, [], ["OTHER"], 0,
     "ZERO__NO_RECORDED_DECISION__NO_PDF_BINDING"),
    (1, ["OTHER"], ["OTHER"], 0,
     "ONE__PLAN_MATCHES_RECORDED_STRING__NO_PDF_BINDING"),
    (1, ["OTHER"], ["DIFFERENT"], 0,
     "ONE__PLAN_DIFFERS_FROM_RECORDED_STRING__NO_PDF_BINDING"),
    (1, ["OTHER"], ["OTHER"], 1,
     "ONE__PLAN_MATCHES_RECORDED_STRING__ALL_DECISIONS_PDF_BOUND_METADATA_ONLY"),
    (2, ["A", "B"], ["B"], 1,
     "MULTIPLE__PLAN_MATCHES_RECORDED_STRING__SOME_DECISIONS_PDF_BOUND_METADATA_ONLY"),
    (2, ["A", "B"], ["C"], 2,
     "MULTIPLE__PLAN_DIFFERS_FROM_RECORDED_STRING__ALL_DECISIONS_PDF_BOUND_METADATA_ONLY"),
])
def test_v74_decision_projection_document_binding_layers(
    record_count, refs, plan_refs, binding_count, expected
):
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        recorded_decision_count=record_count,
        recorded_decision_references=refs,
        plan_decision_references=plan_refs,
        recorded_decision_document_binding_count=binding_count,
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_document_provenance_matrix"] == {expected: 1}
    assert report["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert report["historical_writes_authorized"] == 0


@pytest.mark.parametrize("record_count,binding_count,expected", [
    (0, 1, "BLOCKED=V74_DOCUMENT_BINDING_CARDINALITY"),
    (1, 2, "BLOCKED=V74_DOCUMENT_BINDING_CARDINALITY"),
    (1, None, "BLOCKED=V74_DOCUMENT_BINDING_COUNT"),
    (1, -1, "BLOCKED=V74_DOCUMENT_BINDING_COUNT"),
    (1, True, "BLOCKED=V74_DOCUMENT_BINDING_COUNT"),
])
def test_v74_invalid_document_binding_counts_fail_closed(
    record_count, binding_count, expected
):
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        recorded_decision_count=record_count,
        recorded_decision_references=["OTHER"] if record_count else [],
        plan_decision_references=["OTHER"],
        recorded_decision_document_binding_count=binding_count,
    )
    with pytest.raises(ValueError, match=expected):
        audit_fields({1: source_row()}, [canonical], segments_single())


def test_v74_plan_reference_does_not_imply_persisted_document_binding():
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        recorded_decision_count=1,
        recorded_decision_references=["OTHER"],
        plan_decision_references=["OTHER"],
        recorded_decision_document_binding_count=0,
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_document_provenance_matrix"] == {
        "ONE__PLAN_MATCHES_RECORDED_STRING__NO_PDF_BINDING": 1
    }
    assert report["database_writes"] == 0


@pytest.mark.parametrize("recorded_raw,plan_raw,expected_raw", [
    ("QĐ-001", "QĐ-001", "SOURCE_EQUALS_RECORDED_RAW"),
    ("OTHER SOURCE", "QĐ-001", "SOURCE_EQUALS_PLAN_RAW_ONLY"),
    ("OTHER SOURCE", "OTHER SOURCE", "SOURCE_NOT_EQUAL_TO_RECORDED_OR_PLAN_RAW"),
    (None, None, "SOURCE_NOT_EQUAL_TO_RECORDED_OR_PLAN_RAW"),
])
def test_v75_source_qdkt_raw_must_be_exact_and_never_inferred(
    recorded_raw, plan_raw, expected_raw
):
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["REC-1"],
        recorded_decision_count=1,
        recorded_decision_references=["REC-1"],
        recorded_decision_document_binding_count=0,
        single_recorded_decision_date=date(2025, 10, 1),
        plan_decision_date=date(2025, 10, 1),
        single_recorded_decision_legacy_raw=recorded_raw,
        plan_decision_legacy_raw=plan_raw,
    )
    result = audit_fields({1: source_row()}, [canonical], segments_single())
    assert result["decision_raw_source_profile"] == {expected_raw: 1}
    assert result["field_classes"]["decision_reference"] == {
        "SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert result["historical_writes_authorized"] == 0


def test_v75_full_plan_projection_requires_reference_date_and_raw_identity():
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["REC-1"],
        recorded_decision_count=1,
        recorded_decision_references=["REC-1"],
        recorded_decision_document_binding_count=0,
        single_recorded_decision_date=date(2025, 10, 1),
        plan_decision_date=date(2025, 10, 1),
        single_recorded_decision_legacy_raw="SOURCE RAW",
        plan_decision_legacy_raw="SOURCE RAW",
    )
    matched = audit_fields({1: source_row()}, [canonical], segments_single())
    assert matched["decision_projection_integrity"] == {
        "FULL_REFERENCE_DATE_RAW_MATCH": 1
    }
    canonical["plan_decision_date"] = date(2025, 10, 2)
    mismatch = audit_fields({1: source_row()}, [canonical], segments_single())
    assert mismatch["decision_projection_integrity"] == {
        "INCOMPLETE_OR_DIFFERENT_PROJECTION_REVIEW": 1
    }
    canonical["plan_decision_date"] = date(2025, 10, 1)
    canonical["plan_decision_legacy_raw"] = "OTHER RAW"
    changed_raw = audit_fields({1: source_row()}, [canonical], segments_single())
    assert changed_raw["decision_projection_integrity"] == {
        "INCOMPLETE_OR_DIFFERENT_PROJECTION_REVIEW": 1
    }


def test_v75_plan_projection_not_proven_from_reference_alone():
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["REC-1"],
        recorded_decision_count=1,
        recorded_decision_references=["REC-1"],
        recorded_decision_document_binding_count=0,
        single_recorded_decision_date=date(2025, 10, 1),
        plan_decision_date=None,
        single_recorded_decision_legacy_raw="SOURCE RAW",
        plan_decision_legacy_raw="SOURCE RAW",
    )
    result = audit_fields({1: source_row()}, [canonical], segments_single())
    assert result["decision_projection_integrity"] == {
        "INCOMPLETE_OR_DIFFERENT_PROJECTION_REVIEW": 1
    }
    assert result["database_writes"] == 0


@pytest.mark.parametrize("mutations,expected_dimensions", [
    ({}, {}),
    ({"plan_decision_legacy_raw": "OTHER"},
     {"REFERENCE_OK__RAW_DIFFERENT__DATE_OK": 1}),
    ({"plan_decision_date": date(2025, 10, 2)},
     {"REFERENCE_OK__RAW_OK__DATE_DIFFERENT": 1}),
    ({"plan_decision_references": ["WRONG"]},
     {"REFERENCE_DIFFERENT__RAW_OK__DATE_OK": 1}),
])
def test_v76_projection_exception_dimensions_do_not_mask_good_owners(
    mutations, expected_dimensions
):
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["REC-1"],
        recorded_decision_count=1,
        recorded_decision_references=["REC-1"],
        recorded_decision_document_binding_count=0,
        single_recorded_decision_date=date(2025, 10, 1),
        plan_decision_date=date(2025, 10, 1),
        single_recorded_decision_legacy_raw="QĐ-001",
        plan_decision_legacy_raw="QĐ-001",
    )
    canonical.update(mutations)
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_projection_difference_dimensions"] == expected_dimensions
    assert report["decision_raw_source_projection_cross"] == {
        "SOURCE_EQUALS_RECORDED_RAW__" +
        ("FULL_PROJECTION" if not mutations else "PROJECTION_REVIEW"): 1
    }
    assert report["database_writes"] == 0


def test_v76_plan_raw_only_exception_is_distinct_from_original_decision_source():
    canonical = canonical_row()
    canonical.update(
        decision_reference=None,
        plan_decision_references=["REC-1"],
        recorded_decision_count=1,
        recorded_decision_references=["REC-1"],
        recorded_decision_document_binding_count=0,
        single_recorded_decision_date=date(2025, 10, 1),
        plan_decision_date=date(2025, 10, 1),
        single_recorded_decision_legacy_raw="NON_ORIGINAL_RAW",
        plan_decision_legacy_raw="QĐ-001",
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_raw_source_profile"] == {
        "SOURCE_EQUALS_PLAN_RAW_ONLY": 1
    }
    assert report["decision_projection_difference_dimensions"] == {
        "REFERENCE_OK__RAW_DIFFERENT__DATE_OK": 1
    }
    assert report["decision_raw_source_projection_cross"] == {
        "SOURCE_EQUALS_PLAN_RAW_ONLY__PROJECTION_REVIEW": 1
    }
    assert report["historical_writes_authorized"] == 0


@pytest.mark.parametrize("legacy,canonical_reference,record_count,record_refs,expected", [
    ("QĐ-001", "QĐ-001", 0, [], "EXACT_TEXT__NONE"),
    ("QĐ-001", "QĐ-001", 1, ["QĐ-001"], "EXACT_TEXT__ONE"),
    ("QĐ-001", None, 0, [], "SOURCE_PRESENT_TARGET_EMPTY__NONE"),
    ("QĐ-001", None, 1, ["OTHER"], "SOURCE_PRESENT_TARGET_EMPTY__ONE"),
    ("QĐ-001", "OTHER", 2, ["A", "B"], "TEXT_DIFFERENT_REVIEW__MULTIPLE"),
    ("", None, 0, [], "EMPTY_BOTH__NONE"),
    ("", "OTHER", 1, ["OTHER"], "SOURCE_EMPTY_TARGET_PRESENT_REVIEW__ONE"),
])
def test_v77_whole_cohort_decision_owner_and_record_count(
    legacy, canonical_reference, record_count, record_refs, expected
):
    source = source_row()
    source["decision_reference"] = legacy
    canonical = canonical_row()
    canonical.update(
        decision_reference=canonical_reference,
        recorded_decision_count=record_count,
        recorded_decision_references=record_refs,
        recorded_decision_document_binding_count=0,
    )
    report = audit_fields({1: source}, [canonical], segments_single())
    assert report["decision_all_case_source_record_profile"] == {expected: 1}
    assert report["database_writes"] == 0


def test_v77_duplicate_case_owner_record_class_is_explicit_not_a_match():
    source = source_row()
    owner = canonical_row()
    report = audit_fields({1: source}, [owner, deepcopy(owner)], [])
    assert report["decision_all_case_source_record_profile"] == {
        "CASE_OWNER_NOT_UNIQUE": 1
    }
    assert report["source_owner_cardinality"] == {
        "CANONICAL_CASE_DUPLICATE": 1
    }


def test_v77_unknown_record_cardinality_fails_closed_even_without_source_decision():
    source = source_row()
    source["decision_reference"] = ""
    canonical = canonical_row()
    canonical["recorded_decision_count"] = None
    with pytest.raises(ValueError, match="BLOCKED=V73_RECORDED_DECISION_COUNT"):
        audit_fields({1: source}, [canonical], segments_single())


@pytest.mark.parametrize("plan_refs,plan_raw,plan_date,expected", [
    ([], None, None,
     "PLAN_REFERENCE_ABSENT__PLAN_RAW_ABSENT__PLAN_DATE_ABSENT"),
    (["QĐ-001"], "QĐ-001", date(2025, 10, 1),
     "PLAN_REFERENCE_EXACT__PLAN_RAW_EXACT__PLAN_DATE_PRESENT"),
    (["OTHER"], "OTHER RAW", date(2025, 10, 1),
     "PLAN_REFERENCE_DIFFERENT__PLAN_RAW_DIFFERENT__PLAN_DATE_PRESENT"),
    (["QĐ-001"], None, None,
     "PLAN_REFERENCE_EXACT__PLAN_RAW_ABSENT__PLAN_DATE_ABSENT"),
    (["  "], "", None,
     "PLAN_REFERENCE_ABSENT__PLAN_RAW_ABSENT__PLAN_DATE_ABSENT"),
])
def test_v78_exact_source_outcome_reference_without_decision_source_is_review_only(
    plan_refs, plan_raw, plan_date, expected
):
    canonical = canonical_row()
    canonical.update(
        decision_reference="QĐ-001",
        plan_decision_references=plan_refs,
        plan_decision_legacy_raw=plan_raw,
        plan_decision_date=plan_date,
        recorded_decision_count=0,
        recorded_decision_references=[],
        recorded_decision_document_binding_count=0,
    )
    result = audit_fields({1: source_row()}, [canonical], segments_single())
    assert result["decision_all_case_source_record_profile"] == {
        "EXACT_TEXT__NONE": 1
    }
    assert result["decision_exact_without_record_plan_evidence"] == {expected: 1}
    assert result["database_writes"] == 0
    assert result["historical_writes_authorized"] == 0


@pytest.mark.parametrize("bad_refs,blocked", [
    ("QĐ-001", "BLOCKED=V78_PLAN_REFERENCE_SHAPE"),
    ([42], "BLOCKED=V78_PLAN_REFERENCE_TYPE"),
])
def test_v78_exact_without_record_rejects_malformed_plan_reference_shapes(bad_refs, blocked):
    canonical = canonical_row()
    canonical.update(
        decision_reference="QĐ-001",
        plan_decision_references=bad_refs,
        recorded_decision_count=0,
    )
    with pytest.raises(ValueError, match=blocked):
        audit_fields({1: source_row()}, [canonical], segments_single())


def test_v78_matching_source_but_recorded_decision_is_not_in_95_case_cohort():
    canonical = canonical_row()
    canonical.update(
        decision_reference="QĐ-001",
        recorded_decision_count=1,
        recorded_decision_references=["QĐ-001"],
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_exact_without_record_plan_evidence"] == {}
    assert report["decision_all_case_source_record_profile"] == {
        "EXACT_TEXT__ONE": 1
    }


@pytest.mark.parametrize("decision_source,expected_prefix", [
    ("QĐ-001", "EXACT_TEXT"),
    ("", "EMPTY_BOTH"),
])
@pytest.mark.parametrize("visit_source,expected_visit", [
    ("15-17/10/2025", "NO_START_MISMATCH"),
    ("-", "SOURCE_VISIT_NOT_KNOWN"),
])
def test_v79_unrecorded_decision_visit_evidence_is_triage_only(
    decision_source, expected_prefix, visit_source, expected_visit
):
    source = source_row()
    source["decision_reference"] = decision_source
    source["inspected_at"] = visit_source
    canonical = canonical_row()
    canonical.update(
        decision_reference=decision_source or None,
        recorded_decision_count=0,
        recorded_decision_references=[],
        recorded_decision_document_binding_count=0,
        inspected_on=date(2025, 10, 15) if visit_source != "-" else None,
        inspected_to_on=date(2025, 10, 17) if visit_source != "-" else None,
        inspection_period_state="KNOWN" if visit_source != "-" else None,
    )
    report = audit_fields({1: source}, [canonical],
        segments_single() if visit_source != "-" else [])
    assert report["decision_no_record_visit_assessment_matrix"] == {
        expected_prefix + "__" + expected_visit +
        "__NO_ASSESSMENT_ALTERNATE_OWNER": 1
    }
    assert report["decision_all_case_source_record_profile"] == {
        expected_prefix + "__NONE": 1
    }
    assert report["database_writes"] == 0


def test_v79_alternate_assessment_does_not_fabricate_qdkt_record():
    canonical = canonical_row()
    canonical.update(
        decision_reference="QĐ-001", assessment_result=None,
        outcome_result="Đạt",
        recorded_decision_count=0,
        recorded_decision_references=[],
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_no_record_visit_assessment_matrix"] == {
        "EXACT_TEXT__NO_START_MISMATCH__ASSESSMENT_ALTERNATE_OWNER": 1
    }
    assert report["decision_recorded_source_profile"] == {}
    assert report["historical_writes_authorized"] == 0


def test_v79_canonical_owner_duplicate_not_treated_as_no_decision_proof():
    owner = canonical_row()
    report = audit_fields({1: source_row()}, [owner, deepcopy(owner)], [])
    assert report["decision_no_record_visit_assessment_matrix"] == {}
    assert report["decision_all_case_source_record_profile"] == {
        "CASE_OWNER_NOT_UNIQUE": 1
    }


@pytest.mark.parametrize("decision_ref,source_minutes,target_minutes,expected_class", [
    ("QĐ-001", None, None, "EMPTY_BOTH"),
    ("QĐ-001", "BBKT-1", "BBKT-1", "EXACT_TEXT"),
    ("QĐ-001", "BBKT-1", None, "SOURCE_PRESENT_TARGET_EMPTY"),
    ("QĐ-001", None, "BBKT-1", "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"),
    ("QĐ-001", "BBKT-1", "BBKT-2", "TEXT_DIFFERENT_REVIEW"),
    ("", "BBKT-1", "BBKT-1", "EXACT_TEXT"),
    ("", None, "BBKT-1", "SOURCE_EMPTY_TARGET_PRESENT_REVIEW"),
])
def test_v80_unrecorded_qdkt_minutes_evidence_is_not_issuance(
    decision_ref, source_minutes, target_minutes, expected_class
):
    source = source_row()
    source["decision_reference"] = decision_ref
    source["bbkt_reference"] = source_minutes
    canonical = canonical_row()
    canonical.update(
        decision_reference=decision_ref or None,
        recorded_decision_count=0,
        recorded_decision_references=[],
        bbkt_reference=target_minutes,
    )
    report = audit_fields({1: source}, [canonical], segments_single())
    cohort = "EXACT_TEXT" if decision_ref else "EMPTY_BOTH"
    assert report["decision_no_record_minutes_evidence"] == {
        cohort + "__" + expected_class: 1
    }
    assert report["decision_all_case_source_record_profile"] == {
        cohort + "__NONE": 1
    }
    assert report["historical_writes_authorized"] == 0
    assert report["database_writes"] == 0


def test_v80_decision_recorded_excludes_minutes_evidence_review():
    source = source_row()
    source["bbkt_reference"] = "BBKT-1"
    canonical = canonical_row()
    canonical.update(
        decision_reference="QĐ-001",
        bbkt_reference="BBKT-1",
        recorded_decision_count=1,
        recorded_decision_references=["QĐ-001"],
    )
    report = audit_fields({1: source}, [canonical], segments_single())
    assert report["decision_no_record_minutes_evidence"] == {}
    assert report["decision_all_case_source_record_profile"] == {
        "EXACT_TEXT__ONE": 1
    }


def test_v80_case_owner_not_unique_does_not_borrow_minutes_evidence():
    owner = canonical_row()
    source = source_row()
    source["bbkt_reference"] = "BBKT-1"
    report = audit_fields({1: source}, [owner, deepcopy(owner)], [])
    assert report["decision_no_record_minutes_evidence"] == {}
    assert report["source_owner_cardinality"] == {"CANONICAL_CASE_DUPLICATE": 1}


@pytest.mark.parametrize("decision_ref,alternate_raw,child_count,expected", [
    ("QĐ-001", None, 0, "EXACT_TEXT__ALTERNATE_RAW_ABSENT__ZERO_CHILD"),
    ("QĐ-001", "BBKT-1", 1, "EXACT_TEXT__ALTERNATE_RAW_EXACT__ONE_CHILD"),
    ("QĐ-001", "OTHER", 2, "EXACT_TEXT__ALTERNATE_RAW_DIFFERENT__MULTIPLE_CHILD"),
    ("", "BBKT-1", 0, "EMPTY_BOTH__ALTERNATE_RAW_EXACT__ZERO_CHILD"),
])
def test_v81_missing_bbkt_scalar_uses_independent_raw_and_minutes_child_count(
    decision_ref, alternate_raw, child_count, expected
):
    src = source_row()
    src.update(decision_reference=decision_ref, bbkt_reference="BBKT-1")
    owner = canonical_row()
    owner.update(
        decision_reference=decision_ref or None,
        recorded_decision_count=0,
        recorded_decision_references=[],
        bbkt_reference=None,
        minutes_legacy_raw=alternate_raw,
        minutes_child_count=child_count,
    )
    result = audit_fields({1: src}, [owner], segments_single())
    assert result["decision_no_record_missing_minutes_source"] == {expected: 1}
    assert result["decision_no_record_minutes_evidence"] == {
        ("EXACT_TEXT" if decision_ref else "EMPTY_BOTH") +
        "__SOURCE_PRESENT_TARGET_EMPTY": 1
    }
    assert result["database_writes"] == 0
    assert result["historical_writes_authorized"] == 0


@pytest.mark.parametrize("bad", [None, -1, True, "1"])
def test_v81_bad_minutes_child_cardinality_fails_closed(bad):
    src = source_row()
    src["bbkt_reference"] = "BBKT-1"
    owner = canonical_row()
    owner.update(
        decision_reference="QĐ-001", bbkt_reference=None,
        recorded_decision_count=0, minutes_child_count=bad,
    )
    with pytest.raises(ValueError, match="BLOCKED=V81_MINUTES_CHILD_COUNT"):
        audit_fields({1: src}, [owner], segments_single())


def test_v81_minutes_child_does_not_imply_decision_or_issued_minutes():
    src = source_row()
    src["bbkt_reference"] = "BBKT-1"
    owner = canonical_row()
    owner.update(
        decision_reference="QĐ-001", bbkt_reference="BBKT-1",
        minutes_child_count=2, recorded_decision_count=0,
    )
    result = audit_fields({1: src}, [owner], segments_single())
    assert result["decision_no_record_missing_minutes_source"] == {}
    assert result["decision_all_case_source_record_profile"] == {
        "EXACT_TEXT__NONE": 1
    }


def test_v82_source_minutes_child_full_provenance_without_bbkt_scalar():
    src = source_row()
    src.update(decision_reference="QĐ-001", bbkt_reference="15/10/2025")
    owner = canonical_row()
    owner.update(
        decision_reference="QĐ-001",
        bbkt_reference=None,
        minutes_legacy_raw="15/10/2025",
        minutes_recorded_on=date(2025, 10, 15),
        minutes_child_count=1,
        recorded_decision_count=0,
    )
    children = [{
        "outcome_id": "o1", "ordinal": 1,
        "recorded_on": date(2025, 10, 15), "recorded_time": None,
        "legacy_raw": "15/10/2025", "precision": "DATE_ONLY",
        "source_format": "DMY_DATE",
    }]
    report = audit_fields({1: src}, [owner], segments_single(), children)
    assert report["decision_missing_minutes_child_integrity"] == {
        "EXACT_TEXT__EXACT_SOURCE_PRESERVED": 1
    }
    assert report["decision_no_record_missing_minutes_source"] == {
        "EXACT_TEXT__ALTERNATE_RAW_EXACT__ONE_CHILD": 1
    }
    assert report["database_writes"] == 0
    assert report["historical_writes_authorized"] == 0


def test_v82_minutes_child_wrong_source_content_never_claims_exact():
    src = source_row()
    src.update(decision_reference="", bbkt_reference="15/10/2025")
    owner = canonical_row()
    owner.update(
        decision_reference=None, bbkt_reference=None,
        minutes_legacy_raw="15/10/2025",
        minutes_recorded_on=date(2025, 10, 15),
        minutes_child_count=1,
        recorded_decision_count=0,
    )
    children = [{
        "outcome_id": "o1", "ordinal": 1,
        "recorded_on": date(2025, 10, 16), "recorded_time": None,
        "legacy_raw": "16/10/2025", "precision": "DATE_ONLY",
        "source_format": "DMY_DATE",
    }]
    report = audit_fields({1: src}, [owner], segments_single(), children)
    assert report["decision_missing_minutes_child_integrity"] == {
        "EMPTY_BOTH__CHILD_CONTENT_OR_ORDER_MISMATCH": 1
    }
    assert report["historical_writes_authorized"] == 0


def test_v82_minutes_child_count_disagreement_fails_closed():
    src = source_row()
    src.update(bbkt_reference="15/10/2025")
    owner = canonical_row()
    owner.update(
        bbkt_reference=None, minutes_legacy_raw="15/10/2025",
        recorded_decision_count=0, minutes_child_count=1,
    )
    with pytest.raises(ValueError, match="BLOCKED=V82_CHILD_COUNT_DISAGREEMENT"):
        audit_fields({1: src}, [owner], segments_single(), [])


def test_v82_missing_child_source_is_not_used_to_mint_qdkt():
    src = source_row()
    src["bbkt_reference"] = "15/10/2025"
    owner = canonical_row()
    owner.update(
        bbkt_reference=None, minutes_legacy_raw="15/10/2025",
        minutes_child_count=1, recorded_decision_count=0,
    )
    no_child_proof = audit_fields({1: src}, [owner], segments_single())
    assert no_child_proof["decision_missing_minutes_child_integrity"] == {
        "EXACT_TEXT__CHILD_PROOF_NOT_LOADED": 1
    }
    assert no_child_proof["decision_recorded_source_profile"] == {}


@pytest.mark.parametrize("decision_ref,minutes_source,minutes_raw,expected", [
    ("QĐ-001", None, None, "EXACT_TEXT__SOURCE_EMPTY_TARGET_EMPTY"),
    ("", None, None, "EMPTY_BOTH__SOURCE_EMPTY_TARGET_EMPTY"),
    ("QĐ-001", "15/10/2025", "15/10/2025",
     "EXACT_TEXT__CHILD_COUNT_MISMATCH"),
    ("", "15/10/2025", "DIFFERENT",
     "EMPTY_BOTH__SOURCE_RAW_DIFFERENT"),
])
def test_v83_whole_276_cohort_minutes_integrity_is_independent_of_qdkt(
    decision_ref, minutes_source, minutes_raw, expected
):
    source = source_row()
    source.update(decision_reference=decision_ref, bbkt_reference=minutes_source)
    canonical = canonical_row()
    canonical.update(
        decision_reference=decision_ref or None,
        bbkt_reference=minutes_raw,
        minutes_legacy_raw=None,
        recorded_decision_count=0,
        minutes_child_count=0,
    )
    report = audit_fields({1: source}, [canonical], segments_single(), [])
    assert report["decision_no_record_full_minutes_integrity"] == {expected: 1}
    assert report["decision_all_case_source_record_profile"] == {
        ("EXACT_TEXT" if decision_ref else "EMPTY_BOTH") + "__NONE": 1
    }
    assert report["database_writes"] == 0


def test_v83_whole_cohort_child_count_mismatch_is_blocked():
    source = source_row()
    source["bbkt_reference"] = None
    canonical = canonical_row()
    canonical.update(
        decision_reference="QĐ-001", minutes_child_count=1,
        recorded_decision_count=0,
    )
    with pytest.raises(ValueError, match="BLOCKED=V83_CHILD_COUNT_DISAGREEMENT"):
        audit_fields({1: source}, [canonical], segments_single(), [])


def test_v83_no_child_rows_loaded_means_no_complete_minutes_proof():
    canonical = canonical_row()
    canonical.update(decision_reference="QĐ-001", recorded_decision_count=0)
    report = audit_fields({1: source_row()}, [canonical], segments_single())
    assert report["decision_no_record_full_minutes_integrity"] == {}
    assert report["historical_writes_authorized"] == 0


def test_v83_qdkt_source_record_cohort_not_counted_as_missing_decision():
    canonical = canonical_row()
    canonical.update(
        decision_reference=None, recorded_decision_count=1,
        recorded_decision_references=["QĐ-OTHER"],
        recorded_decision_document_binding_count=0,
    )
    report = audit_fields({1: source_row()}, [canonical], segments_single(), [])
    assert report["decision_no_record_full_minutes_integrity"] == {}
    assert report["decision_all_case_source_record_profile"] == {
        "SOURCE_PRESENT_TARGET_EMPTY__ONE": 1
    }


@pytest.mark.parametrize("raw,expected", [
    ("-", "SENTINEL"),
    ("???", "SENTINEL"),
    ("2025/1/15 extra", "DATE_LIKE_SYNTAX_UNRESOLVED"),
    ("BBKT-123", "OTHER_DIGIT_BEARING_TEXT"),
    ("Hồ sơ", "ALPHABETIC_TEXT"),
    ("@", "OTHER_SYMBOLIC_TEXT"),
])
def test_v84_unparsed_minutes_shape_is_only_syntax_triage(raw, expected):
    from tools.audit_legacy_business_facts_readonly import classify_unparsed_minutes_shape
    assert classify_unparsed_minutes_shape(raw) == expected


@pytest.mark.parametrize("bad", [None, "", "   ", 42])
def test_v84_unparsed_shape_rejects_missing_or_nonstring_source(bad):
    from tools.audit_legacy_business_facts_readonly import classify_unparsed_minutes_shape
    with pytest.raises(ValueError, match="BLOCKED=V84_UNPARSED_SOURCE_SHAPE"):
        classify_unparsed_minutes_shape(bad)


@pytest.mark.parametrize("decision_ref,expected_cohort", [
    ("QĐ-001", "EXACT_TEXT"),
    ("", "EMPTY_BOTH"),
])
def test_v84_unparsed_source_preserved_has_noninferred_shape(decision_ref, expected_cohort):
    src = source_row()
    src.update(decision_reference=decision_ref, bbkt_reference="BBKT-123")
    owner = canonical_row()
    owner.update(
        decision_reference=decision_ref or None,
        bbkt_reference="BBKT-123",
        minutes_legacy_raw=None,
        minutes_child_count=0,
        recorded_decision_count=0,
        minutes_recorded_on=None,
    )
    report = audit_fields({1: src}, [owner], segments_single(), [])
    assert report["decision_no_record_full_minutes_integrity"] == {
        expected_cohort + "__SOURCE_UNPARSED_RAW_PRESERVED": 1
    }
    assert report["decision_unparsed_minutes_source_shapes"] == {
        expected_cohort + "__OTHER_DIGIT_BEARING_TEXT": 1
    }
    assert report["database_writes"] == 0


def test_v84_exact_dates_never_classed_as_unparsed():
    src = source_row()
    src["bbkt_reference"] = "15/10/2025"
    owner = canonical_row()
    owner.update(
        decision_reference="QĐ-001", bbkt_reference="15/10/2025",
        minutes_child_count=1, minutes_recorded_on=date(2025, 10, 15),
        recorded_decision_count=0,
    )
    minute = [{
        "outcome_id": "o1", "ordinal": 1, "recorded_on": date(2025, 10, 15),
        "recorded_time": None, "legacy_raw": "15/10/2025",
        "precision": "DATE_ONLY", "source_format": "DMY_DATE",
    }]
    report = audit_fields({1: src}, [owner], segments_single(), minute)
    assert report["decision_no_record_full_minutes_integrity"] == {
        "EXACT_TEXT__EXACT_SOURCE_PRESERVED": 1
    }
    assert report["decision_unparsed_minutes_source_shapes"] == {}


@pytest.mark.parametrize("token,kind", [
    ("-", "DASH"), ("???", "QUESTION_MARKS"), ("\\", "BACKSLASH"),
    ("  -  ", "DASH"),
])
def test_v85_sentinel_closed_vocabulary(token, kind):
    from tools.audit_legacy_business_facts_readonly import classify_minutes_sentinel
    assert classify_minutes_sentinel(token) == kind


@pytest.mark.parametrize("invalid", ["", "BBKT-123", "15/10/2025", "."])
def test_v85_does_not_infer_sentinel_from_arbitrary_text(invalid):
    from tools.audit_legacy_business_facts_readonly import classify_minutes_sentinel
    with pytest.raises(ValueError, match="BLOCKED=V85_NOT_SENTINEL"):
        classify_minutes_sentinel(invalid)


def test_v85_nonstring_sentinel_fails_closed():
    from tools.audit_legacy_business_facts_readonly import classify_minutes_sentinel
    with pytest.raises(ValueError, match="BLOCKED=V85_SENTINEL_TYPE"):
        classify_minutes_sentinel(None)


@pytest.mark.parametrize("decision_ref,token,category", [
    ("QĐ-001", "-", "EXACT_TEXT__DASH__NO_MINUTES_DATE_OR_CHILD"),
    ("", "???", "EMPTY_BOTH__QUESTION_MARKS__NO_MINUTES_DATE_OR_CHILD"),
    ("", "\\", "EMPTY_BOTH__BACKSLASH__NO_MINUTES_DATE_OR_CHILD"),
])
def test_v85_sentinel_source_preserved_without_created_minutes(
    decision_ref, token, category
):
    src = source_row()
    src.update(decision_reference=decision_ref, bbkt_reference=token)
    owner = canonical_row()
    owner.update(
        decision_reference=decision_ref or None,
        bbkt_reference=token,
        minutes_legacy_raw=None,
        minutes_recorded_on=None,
        minutes_child_count=0,
        recorded_decision_count=0,
    )
    report = audit_fields({1: src}, [owner], segments_single(), [])
    assert report["decision_sentinel_minutes_integrity"] == {category: 1}
    assert report["decision_no_record_full_minutes_integrity"] == {
        ("EXACT_TEXT" if decision_ref else "EMPTY_BOTH") +
        "__SOURCE_UNPARSED_RAW_PRESERVED": 1
    }
    assert report["database_writes"] == 0
    assert report["historical_writes_authorized"] == 0


def test_v85_sentinel_with_canonical_minutes_date_is_review_not_exact():
    src = source_row()
    src["bbkt_reference"] = "-"
    owner = canonical_row()
    owner.update(
        bbkt_reference="-",
        minutes_legacy_raw="-",
        minutes_recorded_on=date(2025, 10, 15),
        minutes_child_count=0,
        recorded_decision_count=0,
    )
    result = audit_fields({1: src}, [owner], segments_single(), [])
    assert result["decision_no_record_full_minutes_integrity"] == {
        "EXACT_TEXT__SOURCE_UNPARSED_TARGET_DATE_REVIEW": 1
    }
    assert result["decision_sentinel_minutes_integrity"] == {}


@pytest.mark.parametrize("assessment_alt,grade_alt,expected", [
    (False, False, "ASSESSMENT_NOT_IN_OUTCOME__GRADE_NOT_IN_FINAL"),
    (True, False, "ASSESSMENT_IN_OUTCOME__GRADE_NOT_IN_FINAL"),
    (False, True, "ASSESSMENT_NOT_IN_OUTCOME__GRADE_IN_FINAL"),
    (True, True, "ASSESSMENT_IN_OUTCOME__GRADE_IN_FINAL"),
])
def test_v86_cross_owner_overlap_disjoint_and_independent(assessment_alt, grade_alt, expected):
    source = source_row()
    owner = canonical_row()
    if assessment_alt:
        # Rehearsal imported Kết quả into the wrong owner; no implicit repair.
        owner["assessment_result"] = None
        owner["outcome_result"] = source["assessment_result"]
    else:
        owner["assessment_result"] = source["assessment_result"]
        owner["outcome_result"] = None
    owner["final_evaluation"] = source["outcome_result"] if grade_alt else None
    result = audit_fields({1: source}, [owner], segments_single())
    assert result["cross_owner_joint_evidence_disjoint"] == {expected: 1}
    assert sum(result["cross_owner_joint_evidence_disjoint"].values()) == 1
    assert sum(result["assessment_misplacement_outcome_overlap"].values()) == int(assessment_alt)
    assert sum(result["final_evaluation_alternate_owner_classes"].values()) == int(grade_alt)
    assert result["database_writes"] == 0


def test_v86_missing_or_duplicated_case_does_not_invent_joint_evidence():
    source = {1: source_row()}
    missing = audit_fields(source, [], [])
    duplicate = audit_fields(source, [canonical_row(), deepcopy(canonical_row())], [])
    for result in (missing, duplicate):
        assert result["cross_owner_joint_evidence_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}
        assert result["assessment_misplacement_outcome_overlap"] == {}
        assert result["final_evaluation_alternate_owner_classes"] == {}
        assert result["database_writes"] == 0


@pytest.mark.parametrize("assessment_alt,grade_alt", [
    (False, False), (True, False), (False, True), (True, True),
])
@pytest.mark.parametrize("visit_mode,expected_storage", [
    ("both", "NO_SEGMENTS_BOTH_SCALARS"),
    ("partial", "NO_SEGMENTS_PARTIAL_SCALAR"),
    ("missing", "NO_SEGMENTS_NO_SCALARS"),
    ("segments", "SEGMENTS_PRESENT"),
])
def test_v87_target_and_visit_matrix_marginals(assessment_alt, grade_alt, visit_mode, expected_storage):
    source = source_row()
    owner = canonical_row()
    segments = segments_single() if visit_mode == "segments" else []
    if visit_mode == "partial":
        owner["inspected_to_on"] = None
    elif visit_mode == "missing":
        owner.update(inspected_on=None, inspected_to_on=None)
    if assessment_alt:
        owner["assessment_result"] = None
        owner["outcome_result"] = source["assessment_result"]
    else:
        owner["outcome_result"] = None
    owner["final_evaluation"] = source["outcome_result"] if grade_alt else None
    result = audit_fields({1: source}, [owner], segments)
    overlap = next(iter(result["cross_owner_joint_evidence_disjoint"]))
    assert result["owner_evidence_by_visit_storage_disjoint"] == {
        overlap + "__" + expected_storage: 1
    }
    assert sum(result["owner_target_provenance_disjoint"].values()) == 1
    assert result["database_writes"] == 0


def test_v87_review_different_grade_not_silently_treated_as_empty():
    source = source_row()
    owner = canonical_row()
    owner["outcome_result"] = "Changed by operator"
    owner["final_evaluation"] = source["outcome_result"]
    result = audit_fields({1: source}, [owner], segments_single())
    assert any(key.endswith("__GRADE_TEXT_DIFFERENT_REVIEW")
               for key in result["owner_target_provenance_disjoint"])
    assert result["final_evaluation_alternate_owner_classes"] == {"TEXT_DIFFERENT_REVIEW": 1}


def test_v87_unresolved_case_does_not_appear_as_review_ready():
    result = audit_fields({1: source_row()}, [], [])
    assert result["owner_target_provenance_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}
    assert result["owner_evidence_by_visit_storage_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}


@pytest.mark.parametrize("assessment_events,outcome_events", [
    (0, 0), (1, 0), (0, 2), (3, 4),
])
def test_v88_owner_audit_footprints_are_evidence_only(assessment_events, outcome_events):
    source = source_row()
    owner = canonical_row()
    owner["assessment_result"] = None
    owner["outcome_result"] = source["assessment_result"]
    counts = {"aa1": assessment_events, "o1": outcome_events}
    result = audit_fields({1: source}, [owner], segments_single(), audit_footprints=counts)
    key = next(iter(result["owner_audit_footprint_disjoint"]))
    assert key.startswith("ASSESSMENT_IN_OUTCOME__GRADE_NOT_IN_FINAL__")
    assert ("ASSESSMENT_EVENT_PRESENT" if assessment_events else "ASSESSMENT_NO_EVENT_OBSERVED") in key
    assert ("OUTCOME_EVENT_PRESENT" if outcome_events else "OUTCOME_NO_EVENT_OBSERVED") in key
    assert sum(result["owner_audit_footprint_disjoint"].values()) == 1
    assert result["database_writes"] == 0
    assert result["historical_writes_authorized"] == 0


def test_v88_no_audit_event_is_not_equivalent_to_proof_of_no_edit():
    out = audit_fields({1: source_row()}, [canonical_row()], segments_single(), audit_footprints={})
    assert any("NO_EVENT_OBSERVED" in k for k in out["owner_audit_footprint_disjoint"])
    assert out["historical_edits_reviewed"] is False
    assert out["historical_writes_authorized"] == 0


def test_v88_missing_case_does_not_expose_owner_footprint():
    result = audit_fields({1: source_row()}, [], [], audit_footprints={"aa1": 2, "o1": 1})
    assert result["owner_audit_footprint_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}


@pytest.mark.parametrize("bad", [-1, None, "1", True])
def test_v88_invalid_audit_footprint_count_fails_closed(bad):
    with pytest.raises(ValueError, match="BLOCKED=V88_FOOTPRINT_SHAPE"):
        audit_fields({1: source_row()}, [canonical_row()], segments_single(),
                     audit_footprints={"aa1": bad})


@pytest.mark.parametrize("assessment_alt,grade_kind,expected_assessment,expected_grade", [
    (False, "none", "NO_ASSESSMENT_ALTERNATE_SIGNAL", "NO_GRADE_ALTERNATE_SIGNAL"),
    (True, "none", "ASSESSMENT_EMPTY_REVIEW_PROVENANCE", "NO_GRADE_ALTERNATE_SIGNAL"),
    (False, "empty", "NO_ASSESSMENT_ALTERNATE_SIGNAL", "GRADE_EMPTY_REVIEW_PROVENANCE"),
    (False, "different", "NO_ASSESSMENT_ALTERNATE_SIGNAL", "GRADE_POPULATED_PROTECT_CURRENT"),
    (True, "different", "ASSESSMENT_EMPTY_REVIEW_PROVENANCE", "GRADE_POPULATED_PROTECT_CURRENT"),
])
def test_v89_disjoint_recovery_barrier_protects_current_owner(
    assessment_alt, grade_kind, expected_assessment, expected_grade
):
    source = source_row()
    owner = canonical_row()
    if assessment_alt:
        owner["assessment_result"] = None
        owner["outcome_result"] = source["assessment_result"]
    elif grade_kind == "empty":
        owner["outcome_result"] = None
    elif grade_kind == "different":
        owner["outcome_result"] = "independent current grade"
    if grade_kind != "none":
        owner["final_evaluation"] = source["outcome_result"]
    result = audit_fields({1: source}, [owner], segments_single(), audit_footprints={})
    assert result["historical_recovery_review_barriers_disjoint"] == {
        expected_assessment + "__" + expected_grade: 1
    }
    assert result["historical_auto_recovery_eligible"] == 0
    assert result["historical_writes_authorized"] == 0


def test_v89_unknown_case_cannot_be_labelled_review_ready():
    result = audit_fields({1: source_row()}, [], [], audit_footprints={})
    assert result["historical_recovery_review_barriers_disjoint"] == {
        "BLOCKED_CASE_OWNER_NOT_UNIQUE": 1
    }
    assert result["historical_auto_recovery_eligible"] == 0


def test_v89_source_grade_equality_does_not_grant_recovery():
    owner = canonical_row()
    owner["final_evaluation"] = source_row()["outcome_result"]
    result = audit_fields({1: source_row()}, [owner], segments_single(), audit_footprints={})
    assert result["historical_recovery_review_barriers_disjoint"] == {
        "NO_ASSESSMENT_ALTERNATE_SIGNAL__NO_GRADE_ALTERNATE_SIGNAL": 1
    }
    assert result["historical_recovery_gate"].startswith("CLOSED_")


@pytest.mark.parametrize("case_events,child_events", [
    (0, 0), (2, 0), (0, 3), (1, 4),
])
def test_v90_case_and_child_audit_scopes_independent(case_events, child_events):
    source = source_row()
    owner = canonical_row()
    owner["case_id"] = "case-001"
    owner["assessment_result"] = None
    owner["outcome_result"] = source["assessment_result"]
    footprints = {"aa1": child_events, "o1": 0}
    case_footprints = {"case-001": case_events}
    out = audit_fields(
        {1: source}, [owner], segments_single(),
        audit_footprints=footprints, case_audit_footprints=case_footprints,
        workbook_marker_count=1,
    )
    cohort = "ASSESSMENT_IN_OUTCOME__GRADE_NOT_IN_FINAL"
    case_state = "CASE_EVENT_PRESENT" if case_events else "NO_CASE_EVENT_OBSERVED"
    child_state = "CHILD_EVENT_PRESENT" if child_events else "NO_CHILD_EVENT_OBSERVED"
    assert out["audit_scope_reconciliation_disjoint"] == {
        cohort + "__" + case_state + "__" + child_state: 1
    }
    assert out["workbook_import_marker_events"] == 1
    assert out["workbook_marker_proves_field_level_provenance"] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["database_writes"] == 0


def test_v90_workbook_marker_does_not_prove_case_ownership():
    owner = canonical_row()
    owner["case_id"] = "case-001"
    out = audit_fields(
        {1: source_row()}, [owner], segments_single(),
        audit_footprints={}, case_audit_footprints={},
        workbook_marker_count=20,
    )
    assert out["workbook_import_marker_events"] == 20
    assert out["audit_scope_reconciliation_disjoint"] == {
        "ASSESSMENT_NOT_IN_OUTCOME__GRADE_NOT_IN_FINAL"
        "__NO_CASE_EVENT_OBSERVED__NO_CHILD_EVENT_OBSERVED": 1
    }
    assert out["historical_auto_recovery_eligible"] == 0


@pytest.mark.parametrize("bad", [-1, None, "1", True])
def test_v90_invalid_case_event_count_fail_closed(bad):
    with pytest.raises(ValueError, match="BLOCKED=V90_CASE_FOOTPRINT_SHAPE"):
        audit_fields({1: source_row()}, [canonical_row()], segments_single(),
                     case_audit_footprints={"case-001": bad})


@pytest.mark.parametrize("bad", [-1, "1", True])
def test_v90_invalid_workbook_marker_fail_closed(bad):
    with pytest.raises(ValueError, match="BLOCKED=V90_WORKBOOK_MARKER_SHAPE"):
        audit_fields({1: source_row()}, [canonical_row()], segments_single(),
                     workbook_marker_count=bad)


def test_v90_case_owner_missing_fail_closed_not_misclassified():
    out = audit_fields({1: source_row()}, [], [], audit_footprints={},
                       case_audit_footprints={}, workbook_marker_count=1)
    assert out["audit_scope_reconciliation_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}
    assert out["historical_auto_recovery_eligible"] == 0


@pytest.mark.parametrize("info,expected", [
    ({"events": 0, "case_typed": 0, "change_fields": 0, "old_new_both": 0},
     "NO_CASE_EVENT_OBSERVED"),
    ({"events": 1, "case_typed": 0, "change_fields": 0, "old_new_both": 0},
     "NON_CASE_ENTITY_TYPE_REVIEW"),
    ({"events": 2, "case_typed": 2, "change_fields": 0, "old_new_both": 0},
     "CASE_TYPED_NO_FIELD_METADATA"),
    ({"events": 1, "case_typed": 1, "change_fields": 1, "old_new_both": 0},
     "CASE_TYPED_METADATA_PRESENT_REVIEW"),
    ({"events": 1, "case_typed": 1, "change_fields": 0, "old_new_both": 1},
     "CASE_TYPED_METADATA_PRESENT_REVIEW"),
])
def test_v91_case_event_structure_is_not_field_provenance(info, expected):
    owner = canonical_row()
    owner["case_id"] = "case-001"
    out = audit_fields(
        {1: source_row()}, [owner], segments_single(),
        audit_footprints={}, case_audit_footprints={"case-001": info["events"]},
        workbook_marker_count=1, case_event_metadata={"case-001": info},
    )
    cohort = "ASSESSMENT_NOT_IN_OUTCOME__GRADE_NOT_IN_FINAL"
    assert out["case_event_metadata_disjoint"] == {cohort + "__" + expected: 1}
    assert out["case_event_metadata_proves_field_history"] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["database_writes"] == 0


@pytest.mark.parametrize("invalid", [
    {"events": -1, "case_typed": 0, "change_fields": 0, "old_new_both": 0},
    {"events": 1, "case_typed": 2, "change_fields": 0, "old_new_both": 0},
    {"events": 1, "case_typed": True, "change_fields": 0, "old_new_both": 0},
    {"events": 1, "case_typed": 1, "change_fields": 0},
    {"events": "1", "case_typed": 1, "change_fields": 0, "old_new_both": 0},
])
def test_v91_invalid_metadata_input_blocks(invalid):
    with pytest.raises(ValueError, match="BLOCKED=V91_CASE_EVENT_METADATA_SHAPE"):
        audit_fields(
            {1: source_row()}, [canonical_row()], segments_single(),
            case_event_metadata={"case-001": invalid},
        )


def test_v91_metadata_cardinality_conflict_blocks():
    owner = canonical_row()
    owner["case_id"] = "case-001"
    with pytest.raises(ValueError, match="BLOCKED=V91_CASE_EVENT_CARDINALITY"):
        audit_fields(
            {1: source_row()}, [owner], segments_single(),
            case_audit_footprints={"case-001": 2},
            case_event_metadata={"case-001": {
                "events": 1, "case_typed": 1, "change_fields": 0, "old_new_both": 0,
            }},
        )


def test_v91_missing_case_owner_cannot_be_evidence():
    out = audit_fields(
        {1: source_row()}, [], [], audit_footprints={},
        case_audit_footprints={}, workbook_marker_count=1, case_event_metadata={},
    )
    assert out["case_event_metadata_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}
    assert out["case_event_metadata_proves_field_history"] is False


@pytest.mark.parametrize("business_events", [0, 1, 4])
def test_v91_business_timeline_is_not_edit_history(business_events):
    owner = canonical_row()
    owner["case_id"] = "case-001"
    out = audit_fields(
        {1: source_row()}, [owner], segments_single(),
        case_audit_footprints={}, case_event_metadata={},
        inspection_event_counts={"case-001": business_events},
    )
    suffix = ("BUSINESS_EVENT_PRESENT" if business_events else
              "NO_BUSINESS_EVENT_OBSERVED")
    assert out["inspection_business_event_disjoint"] == {
        "ASSESSMENT_NOT_IN_OUTCOME__GRADE_NOT_IN_FINAL__" + suffix: 1
    }
    assert out["inspection_business_event_proves_edit_history"] is False
    assert out["historical_auto_recovery_eligible"] == 0


@pytest.mark.parametrize("invalid", [None, -2, "2", True])
def test_v91_invalid_business_event_count_blocks(invalid):
    with pytest.raises(ValueError, match="BLOCKED=V91_INSPECTION_EVENT_SHAPE"):
        audit_fields({1: source_row()}, [canonical_row()], segments_single(),
                     inspection_event_counts={"case-001": invalid})


def test_v91_missing_owner_business_event_is_not_mapped_to_case():
    out = audit_fields({1: source_row()}, [], [], inspection_event_counts={})
    assert out["inspection_business_event_disjoint"] == {"CASE_OWNER_NOT_UNIQUE": 1}


@pytest.mark.parametrize("raw,start,end,expected", [
    ("15-17/10/2025", date(2025, 10, 15), date(2025, 10, 17),
     "SINGLE_BOTH_SCALARS_EXACT_REVIEW_PROVENANCE"),
    ("15-17/10/2025", date(2025, 10, 15), None,
     "SINGLE_PARTIAL_SCALAR_EXACT_REVIEW_PROVENANCE"),
    ("15-17/10/2025", None, date(2025, 10, 17),
     "SINGLE_PARTIAL_SCALAR_EXACT_REVIEW_PROVENANCE"),
    ("15-17/10/2025", None, None,
     "SINGLE_NO_SCALARS_REVIEW_PROVENANCE"),
    ("15-17/10/2025", date(2025, 10, 17), None,
     "SINGLE_SCALAR_DIFFERENT_PROTECT"),
    ("15-17/10/2025", date(2025, 10, 15), date(2025, 10, 16),
     "SINGLE_SCALAR_DIFFERENT_PROTECT"),
    ("15-17/10/2025; 21/11/2025", None, None,
     "MULTI_VISIT_REVIEW_NO_ENVELOPE"),
    ("15-17/10/2025; 21/11/2025", date(2025, 10, 15), date(2025, 11, 21),
     "MULTI_VISIT_REVIEW_NO_ENVELOPE"),
    ("-", None, None, "SOURCE_NOT_KNOWN"),
])
def test_v92_visit_recovery_barrier_is_source_bounded(raw, start, end, expected):
    owner = canonical_row()
    owner["inspected_on"] = start
    owner["inspected_to_on"] = end
    assert classify_v92_visit_recovery_barrier(raw, owner, []) == expected


def test_v92_present_segments_are_protected_even_if_source_differs():
    owner = canonical_row()
    assert classify_v92_visit_recovery_barrier(
        "15-17/10/2025; 21/11/2025", owner, segments_single()
    ) == "SEGMENTS_ALREADY_PRESENT_PROTECT"


def test_v92_missing_outcome_does_not_grant_visit_review():
    owner = canonical_row()
    owner["outcome_id"] = None
    assert classify_v92_visit_recovery_barrier(
        "15-17/10/2025", owner, []
    ) == "OWNER_MISSING_PROTECT"


def test_v92_review_queue_is_disjoint_and_not_authorization():
    source = source_row()
    source["inspected_at"] = "15-17/10/2025; 21/11/2025"
    owner = canonical_row()
    owner["assessment_result"] = None
    owner["outcome_result"] = source["assessment_result"]
    result = audit_fields({1: source}, [owner], [])
    queue = result["historical_recovery_review_barriers_disjoint"]
    visits = result["v92_visit_recovery_barriers_disjoint"]
    joint = result["v92_text_visit_review_cross_disjoint"]
    assert queue == {
        "ASSESSMENT_EMPTY_REVIEW_PROVENANCE__NO_GRADE_ALTERNATE_SIGNAL": 1
    }
    assert visits == {"MULTI_VISIT_REVIEW_NO_ENVELOPE": 1}
    assert sum(joint.values()) == 1
    assert result["v92_review_queue_is_write_authorization"] is False
    assert result["v92_source_version_equivalence_proven"] is False
    assert result["historical_auto_recovery_eligible"] == 0
    assert result["database_writes"] == 0


def test_v92_missing_case_is_blocked_by_both_recovery_gates():
    result = audit_fields({1: source_row()}, [], [])
    assert result["v92_visit_recovery_barriers_disjoint"] == {
        "CASE_OWNER_NOT_UNIQUE": 1
    }
    assert result["v92_text_visit_review_cross_disjoint"] == {
        "BLOCKED_CASE_OWNER_NOT_UNIQUE__CASE_OWNER_NOT_UNIQUE": 1
    }


@pytest.mark.parametrize("start,end,expected", [
    (date(2025, 10, 17), None, "START_EQUALS_SOURCE_END_REVIEW"),
    (date(2025, 10, 15), date(2025, 10, 15), "END_EQUALS_SOURCE_START_REVIEW"),
    (date(2025, 10, 15), date(2025, 10, 16), "END_ONLY_DIFFERENT_PROTECT"),
    (date(2025, 10, 14), date(2025, 10, 17), "START_ONLY_DIFFERENT_PROTECT"),
    (date(2025, 10, 14), date(2025, 10, 16), "BOTH_BOUNDARIES_DIFFERENT_PROTECT"),
    (date(2025, 10, 18), date(2025, 10, 16), "TARGET_SCALAR_REVERSED_PROTECT"),
    (date(2025, 10, 14), None, "START_ONLY_OFFSET_1_TO_7_DAYS_PROTECT"),
    (date(2025, 9, 1), None, "START_ONLY_OFFSET_32_TO_366_DAYS_PROTECT"),
    (None, date(2025, 10, 18), "END_ONLY_OFFSET_1_TO_7_DAYS_PROTECT"),
    (None, date(2027, 10, 18), "END_ONLY_OFFSET_OVER_366_DAYS_PROTECT"),
])
def test_v93_scalar_cause_explicit_positive_negative(start, end, expected):
    owner = canonical_row()
    owner["inspected_on"] = start
    owner["inspected_to_on"] = end
    assert classify_v93_scalar_mismatch("15-17/10/2025", owner, []) == expected


def test_v93_day_month_transpose_is_review_only():
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 5, 4)
    owner["inspected_to_on"] = None
    assert classify_v93_scalar_mismatch("05/04/2025", owner, []) == "DAY_MONTH_TRANSPOSE_REVIEW"


@pytest.mark.parametrize("source,begin,end", [
    ("15-17/10/2025", date(2025, 10, 15), date(2025, 10, 17)),
    ("15-17/10/2025", date(2025, 10, 15), None),
    ("15-17/10/2025; 21/11/2025", date(2025, 10, 16), None),
    ("-", None, None),
])
def test_v93_does_not_classify_non_mismatch(source, begin, end):
    owner = canonical_row()
    owner["inspected_on"] = begin
    owner["inspected_to_on"] = end
    assert classify_v93_scalar_mismatch(source, owner, []) is None


def test_v93_existing_children_protected_from_mismatch_review():
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 16)
    assert classify_v93_scalar_mismatch("15-17/10/2025", owner, segments_single()) is None


def test_v93_marginals_are_disjoint_and_closed_for_owner_overlap():
    source = source_row()
    owner = canonical_row()
    owner["assessment_result"] = None
    owner["outcome_result"] = source["assessment_result"]
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    result = audit_fields({1: source}, [owner], [])
    assert result["v93_scalar_mismatch_disjoint"] == {
        "START_EQUALS_SOURCE_END_REVIEW": 1
    }
    assert result["v93_mismatch_owner_cross_disjoint"] == {
        "ASSESSMENT_EMPTY_REVIEW_PROVENANCE__NO_GRADE_ALTERNATE_SIGNAL"
        "__START_EQUALS_SOURCE_END_REVIEW": 1
    }
    assert result["v93_mismatch_is_importer_proof"] is False
    assert result["v93_scalar_repair_authorized"] is False
    assert result["historical_auto_recovery_eligible"] == 0
    assert result["database_writes"] == 0


def test_v93_missing_case_does_not_become_mismatch():
    result = audit_fields({1: source_row()}, [], [])
    assert result["v93_scalar_mismatch_disjoint"] == {}
    assert result["v93_mismatch_owner_cross_disjoint"] == {}


@pytest.mark.parametrize("source,version,expected", [
    ("15-17/10/2025", None,
     "2_TO_3_DAYS__END_SCALAR_ABSENT__VERSION_NOT_LOADED"),
    ("15-17/10/2025", 1,
     "2_TO_3_DAYS__END_SCALAR_ABSENT__VERSION_1_NOT_EDIT_PROOF"),
    ("15-17/10/2025", 9,
     "2_TO_3_DAYS__END_SCALAR_ABSENT__VERSION_GT1_NOT_FIELD_PROOF"),
    ("15-16/10/2025", 1,
     "1_DAY__END_SCALAR_ABSENT__VERSION_1_NOT_EDIT_PROOF"),
    ("15-20/10/2025", 1,
     "4_TO_7_DAYS__END_SCALAR_ABSENT__VERSION_1_NOT_EDIT_PROOF"),
    ("15-30/10/2025", 1,
     "8_TO_31_DAYS__END_SCALAR_ABSENT__VERSION_1_NOT_EDIT_PROOF"),
    ("01/01/2025-15/02/2025", 1,
     "OVER_31_DAYS__END_SCALAR_ABSENT__VERSION_1_NOT_EDIT_PROOF"),
])
def test_v94_source_end_match_duration_and_version(source, version, expected):
    from backend.app.domain.inspection_periods import parse_legacy_inspection_periods
    parsed = parse_legacy_inspection_periods(source)
    owner = canonical_row()
    owner["inspected_on"] = parsed.segments[0].ended_on
    owner["inspected_to_on"] = None
    owner["outcome_row_version"] = version
    assert classify_v94_source_end_coincidence(source, owner, []) == expected


def test_v94_end_scalar_present_does_not_authorize_repair():
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = date(2025, 10, 17)
    owner["outcome_row_version"] = 1
    assert classify_v94_source_end_coincidence("15-17/10/2025", owner, []) == (
        "2_TO_3_DAYS__END_SCALAR_PRESENT__VERSION_1_NOT_EDIT_PROOF"
    )


@pytest.mark.parametrize("bad", [0, -1, True, "1", 1.2])
def test_v94_invalid_version_fails_closed(bad):
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner["outcome_row_version"] = bad
    with pytest.raises(ValueError, match="BLOCKED=V94_ROW_VERSION_SHAPE"):
        classify_v94_source_end_coincidence("15-17/10/2025", owner, [])


def test_v94_all_other_visits_not_in_end_coincidence():
    owner = canonical_row()
    assert classify_v94_source_end_coincidence("15-17/10/2025", owner, []) is None
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    assert classify_v94_source_end_coincidence("15-17/10/2025; 21/11/2025", owner, []) is None
    assert classify_v94_source_end_coincidence("15-17/10/2025", owner, segments_single()) is None


def test_v94_aggregate_is_a_subset_of_v93_and_not_importer_proof():
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner["outcome_row_version"] = 1
    out = audit_fields({1: source_row()}, [owner], [])
    assert out["v93_scalar_mismatch_disjoint"] == {"START_EQUALS_SOURCE_END_REVIEW": 1}
    assert out["v94_source_end_coincidence_disjoint"] == {
        "2_TO_3_DAYS__END_SCALAR_ABSENT__VERSION_1_NOT_EDIT_PROOF": 1
    }
    assert out["v94_end_coincidence_proves_importer_cause"] is False
    assert out["v94_row_version_proves_no_edits"] is False
    assert out["historical_writes_authorized"] == 0
    assert out["database_writes"] == 0


@pytest.mark.parametrize("version,lag,expected", [
    (1, 0, "VERSION_1_NOT_PROVEN_UNCHANGED__SAME_TIMESTAMP_NOT_EDIT_PROOF"),
    (2, 60, "VERSION_2_NOT_FIELD_PROOF__UPDATED_LATER_UNDER_1_DAY"),
    (3, 60 * 60 * 48, "VERSION_3_TO_5_NOT_FIELD_PROOF__UPDATED_LATER_1_TO_7_DAYS"),
    (5, 60 * 60 * 24 * 14, "VERSION_3_TO_5_NOT_FIELD_PROOF__UPDATED_LATER_8_TO_31_DAYS"),
    (6, 60 * 60 * 24 * 60, "VERSION_GT5_NOT_FIELD_PROOF__UPDATED_LATER_OVER_31_DAYS"),
    (2, -60, "VERSION_2_NOT_FIELD_PROOF__UPDATED_BEFORE_CREATED_REVIEW"),
])
def test_v95_timestamp_version_footprint_not_edit_proof(version, lag, expected):
    from datetime import timedelta, timezone
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner["outcome_row_version"] = version
    owner["outcome_created_at"] = datetime(2025, 1, 1, tzinfo=timezone.utc)
    owner["outcome_updated_at"] = owner["outcome_created_at"] + timedelta(seconds=lag)
    assert classify_v95_end_coincidence_write_footprint("15-17/10/2025", owner, []) == expected


@pytest.mark.parametrize("bad", [True, 0, "3", -1])
def test_v95_invalid_version_fails_closed(bad):
    owner = canonical_row()
    owner.update(
        inspected_on=date(2025, 10, 17), inspected_to_on=None,
        outcome_row_version=bad,
        outcome_created_at=datetime(2025, 1, 1),
        outcome_updated_at=datetime(2025, 1, 2),
    )
    with pytest.raises(ValueError, match="BLOCKED=V94_ROW_VERSION_SHAPE"):
        classify_v95_end_coincidence_write_footprint("15-17/10/2025", owner, [])


def test_v95_unsupported_timestamp_type_fails_closed():
    owner = canonical_row()
    owner.update(
        inspected_on=date(2025, 10, 17), inspected_to_on=None,
        outcome_row_version=2, outcome_created_at="2025-01-01",
        outcome_updated_at=datetime(2025, 1, 2),
    )
    with pytest.raises(ValueError, match="BLOCKED=V95_TIMESTAMP_TYPE"):
        classify_v95_end_coincidence_write_footprint("15-17/10/2025", owner, [])


def test_v95_timestamp_mismatch_timezone_fails_closed():
    from datetime import timezone
    owner = canonical_row()
    owner.update(
        inspected_on=date(2025, 10, 17), inspected_to_on=None,
        outcome_row_version=2,
        outcome_created_at=datetime(2025, 1, 1),
        outcome_updated_at=datetime(2025, 1, 2, tzinfo=timezone.utc),
    )
    with pytest.raises(ValueError, match="BLOCKED=V95_TIMESTAMP_TIMEZONE"):
        classify_v95_end_coincidence_write_footprint("15-17/10/2025", owner, [])


def test_v95_unrelated_cases_cannot_enter_772_partition():
    owner = canonical_row()
    assert classify_v95_end_coincidence_write_footprint(
        "15-17/10/2025", owner, []
    ) is None
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    assert classify_v95_end_coincidence_write_footprint(
        "15-17/10/2025", owner, segments_single()
    ) is None


def test_v95_aggregate_zero_writes_even_with_timestamp_evidence():
    from datetime import timezone
    owner = canonical_row()
    owner.update(
        inspected_on=date(2025, 10, 17), inspected_to_on=None,
        outcome_row_version=2,
        outcome_created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        outcome_updated_at=datetime(2025, 1, 2, tzinfo=timezone.utc),
    )
    out = audit_fields({1: source_row()}, [owner], [])
    assert out["v95_write_footprint_disjoint"] == {
        "VERSION_2_NOT_FIELD_PROOF__UPDATED_LATER_1_TO_7_DAYS": 1
    }
    assert out["v95_timestamps_prove_field_edit"] is False
    assert out["v95_qualified_importer_build_proven"] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["database_writes"] == 0


def test_v96_utc_windows_do_not_expose_original_timestamps():
    from datetime import timezone, timedelta
    owner = {
        "outcome_created_at": datetime(2026, 12, 1, 23, 45, tzinfo=timezone(timedelta(hours=7))),
        "outcome_updated_at": datetime(2026, 12, 3, 0, 15, tzinfo=timezone(timedelta(hours=7))),
    }
    window = classify_v96_timestamp_window(owner)
    assert window == ("2026-12-01-16", "2026-12-01", "2026-12-02-17", "2026-12-02")
    summary = summarize_v96_timestamp_windows([window, window])
    assert summary["cases"] == 2
    assert summary["max_updated_same_hour"] == 2
    assert summary["max_same_created_updated_hour_pairs"] == 2
    assert not any("2026" in str(k) for k in summary)


def test_v96_concentration_is_not_accidental_hourly_overlap():
    a = ("2026-12-01-01", "2026-12-01", "2026-12-02-01", "2026-12-02")
    b = ("2026-12-01-03", "2026-12-01", "2026-12-02-06", "2026-12-02")
    c = ("2026-12-03-01", "2026-12-03", "2026-12-04-06", "2026-12-04")
    counts = summarize_v96_timestamp_windows([a, a, b, c])
    assert counts["cases"] == 4
    assert counts["updated_days"] == 2
    assert counts["max_updated_same_day"] == 3
    assert counts["max_updated_same_hour"] == 2
    assert counts["max_same_created_updated_hour_pairs"] == 2
    assert counts["max_same_created_updated_day_pairs"] == 3


@pytest.mark.parametrize("created,updated,reason", [
    (datetime(2026, 1, 1), datetime(2026, 1, 2), "BLOCKED=V96_CREATED_TIMEZONE"),
    (datetime(2026, 1, 1), None, "BLOCKED=V96_TIMESTAMP_PARTIAL_OR_INVALID"),
    ("2026-01-01", datetime(2026, 1, 2), "BLOCKED=V96_TIMESTAMP_PARTIAL_OR_INVALID"),
])
def test_v96_invalid_time_inputs_fail_closed(created, updated, reason):
    with pytest.raises(ValueError, match=reason):
        classify_v96_timestamp_window({
            "outcome_created_at": created,
            "outcome_updated_at": updated,
        })


def test_v96_no_loaded_times_preserves_existing_v95_synthetic_regression():
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner["outcome_row_version"] = 2
    out = audit_fields({1: source_row()}, [owner], [])
    assert out["v96_timestamp_not_loaded"] == {"COINCIDENCE": 1}
    assert out["v96_coincidence_window_concentration"]["cases"] == 0
    assert out["v96_concentrated_windows_prove_common_writer"] is False
    assert out["v96_historical_write_operation_proven"] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["database_writes"] == 0


def test_v96_aggregate_coincidence_and_control_independence():
    from datetime import timezone, timedelta
    common = {
        "outcome_created_at": datetime(2026, 11, 1, tzinfo=timezone.utc),
        "outcome_updated_at": datetime(2026, 11, 3, tzinfo=timezone.utc),
        "outcome_row_version": 2,
    }
    c1 = canonical_row()
    c1.update(common)
    c1["inspected_on"] = date(2025, 10, 17)
    c1["inspected_to_on"] = None
    s2 = source_row()
    s2["inspected_at"] = "15-17/10/2025"
    c2 = canonical_row()
    c2.update(common)
    c2["legacy_id"] = 2
    c2["outcome_id"] = "o2"
    c2["inspected_on"] = date(2025, 10, 14)
    c2["inspected_to_on"] = None
    out = audit_fields({1: source_row(), 2: s2}, [c1, c2], [])
    assert out["v96_coincidence_window_concentration"]["cases"] == 1
    assert out["v96_offset_control_window_concentration"]["cases"] == 1
    assert out["v96_timestamp_not_loaded"] == {}
    assert out["v96_concentrated_windows_prove_common_writer"] is False
    assert out["v96_historical_write_operation_proven"] is False


def test_v97_bbkt_first_import_expression_reproduces_end_as_start():
    source = source_row()
    source["bbkt_reference"] = "17/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    assert classify_v97_historic_expression(source, owner) == (
        "HISTORIC_EXPRESSION_MATCH", "BBKT_EQUALS_SOURCE_END"
    )
    out = audit_fields({1: source}, [owner], [])
    assert out["v97_historic_import_expression_by_mismatch_disjoint"] == {
        "START_EQUALS_SOURCE_END_REVIEW__HISTORIC_EXPRESSION_MATCH": 1
    }
    assert out["v97_bbkt_source_end_relation_disjoint"] == {
        "BBKT_EQUALS_SOURCE_END": 1
    }
    assert out["v97_original_import_execution_sha_proven"] is False
    assert out["v97_source_at_original_write_proven"] is False
    assert out["v97_expression_match_authorizes_repair"] is False


def test_v97_bbkt_first_expression_matches_other_start_not_source_end():
    source = source_row()
    source["bbkt_reference"] = "14/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 14)
    owner["inspected_to_on"] = None
    out = audit_fields({1: source}, [owner], [])
    assert out["v93_scalar_mismatch_disjoint"] == {
        "START_ONLY_OFFSET_1_TO_7_DAYS_PROTECT": 1
    }
    assert out["v97_historic_import_expression_by_mismatch_disjoint"] == {
        "START_ONLY_OFFSET_1_TO_7_DAYS_PROTECT__HISTORIC_EXPRESSION_MATCH": 1
    }
    assert out["v97_bbkt_source_end_relation_disjoint"] == {}


@pytest.mark.parametrize("bbkt,observed,expected_relation,expected_bbkt", [
    ("17/10/2025", date(2025, 10, 17),
     "HISTORIC_EXPRESSION_MATCH", "BBKT_EQUALS_SOURCE_END"),
    ("16/10/2025", date(2025, 10, 17),
     "HISTORIC_EXPRESSION_DIFFERENT", "BBKT_PARSED_OTHER"),
    ("-", date(2025, 10, 17),
     "HISTORIC_EXPRESSION_NULL", "BBKT_NOT_PARSEABLE"),
])
def test_v97_historic_expression_does_not_infer_missing_provenance(
        bbkt, observed, expected_relation, expected_bbkt):
    source = source_row()
    source["bbkt_reference"] = bbkt
    owner = canonical_row()
    owner["inspected_on"] = observed
    assert classify_v97_historic_expression(source, owner) == (
        expected_relation, expected_bbkt
    )


def test_v97_null_historical_expression_is_not_a_match():
    source = source_row()
    source["bbkt_reference"] = "-"
    source["inspected_at"] = "-"
    owner = canonical_row()
    owner["inspected_on"] = None
    assert classify_v97_historic_expression(source, owner) == (
        "HISTORIC_EXPRESSION_NULL", "SOURCE_NOT_SINGLE_KNOWN"
    )


def test_v97_canonical_owner_unchanged_despite_matching_expression():
    source = source_row()
    source["bbkt_reference"] = "17/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    before = deepcopy(owner)
    result = audit_fields({1: source}, [owner], [])
    assert owner == before
    assert result["database_writes"] == 0
    assert result["historical_auto_recovery_eligible"] == 0
    assert result["historical_writes_authorized"] == 0


@pytest.mark.parametrize("decision_count,minutes_count,src_decision,src_bbkt,expected", [
    (0, 0, None, None,
     "NO_DECISION_REFERENCE_OBSERVED__NO_BBKT_VALUE_OBSERVED"),
    (0, 0, "QĐ-01", "17/10/2025",
     "SOURCE_DECISION_REFERENCE_ONLY__SOURCE_BBKT_VALUE_ONLY"),
    (1, 0, "QĐ-01", "17/10/2025",
     "RECORDED_DECISION_POINTER__SOURCE_BBKT_VALUE_ONLY"),
    (0, 2, None, "17/10/2025",
     "NO_DECISION_REFERENCE_OBSERVED__STORED_MINUTES_POINTER"),
    (2, 3, None, None,
     "RECORDED_DECISION_POINTER__STORED_MINUTES_POINTER"),
])
def test_v98_document_pointer_presence_only(
    decision_count, minutes_count, src_decision, src_bbkt, expected
):
    source = source_row()
    source["decision_reference"] = src_decision
    source["bbkt_reference"] = src_bbkt
    owner = canonical_row()
    owner["recorded_decision_count"] = decision_count
    owner["minutes_child_count"] = minutes_count
    assert classify_v98_documentary_review_context(source, owner) == expected


@pytest.mark.parametrize("field,invalid", [
    ("recorded_decision_count", -1),
    ("recorded_decision_count", True),
    ("recorded_decision_count", None),
    ("minutes_child_count", "0"),
    ("minutes_child_count", -3),
])
def test_v98_bad_document_pointer_fails_closed(field, invalid):
    owner = canonical_row()
    owner[field] = invalid
    with pytest.raises(ValueError, match="BLOCKED=V98_REVIEW_POINTER_COUNTS"):
        classify_v98_documentary_review_context(source_row(), owner)


def test_v98_end_as_start_does_not_become_approved_from_bbkt():
    source = source_row()
    source["bbkt_reference"] = "17/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    out = audit_fields({1: source}, [owner], [])
    assert out["v98_document_pointer_presence_disjoint"] == {
        "SOURCE_DECISION_REFERENCE_ONLY__SOURCE_BBKT_VALUE_ONLY": 1
    }
    assert out["v98_mismatch_document_pointer_cross_disjoint"] == {
        "START_EQUALS_SOURCE_END_REVIEW__SOURCE_DECISION_REFERENCE_ONLY__SOURCE_BBKT_VALUE_ONLY": 1
    }
    assert out["v98_primary_document_authenticity_verified"] is False
    assert out["v98_human_adjudications_verified"] is False
    assert out["v98_execution_receipt_verified"] is False
    assert out["v98_migration_authorized"] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["database_writes"] == 0


def test_v98_source_matching_existing_scalar_is_not_conflict_review():
    out = audit_fields({1: source_row()}, [canonical_row()], segments_single())
    assert out["v98_document_pointer_presence_disjoint"] == {}
    assert out["v98_mismatch_document_pointer_cross_disjoint"] == {}


def test_v98_two_conflict_causes_preserve_pointer_marginals():
    source_a = source_row()
    source_a["bbkt_reference"] = "17/10/2025"
    owner_a = canonical_row()
    owner_a["inspected_on"] = date(2025, 10, 17)
    owner_a["inspected_to_on"] = None

    source_b = source_row()
    source_b["bbkt_reference"] = "14/10/2025"
    owner_b = canonical_row()
    owner_b["legacy_id"] = 2
    owner_b["outcome_id"] = "o2"
    owner_b["inspected_on"] = date(2025, 10, 14)
    owner_b["inspected_to_on"] = None
    owner_b["recorded_decision_count"] = 1
    owner_b["minutes_child_count"] = 1
    out = audit_fields({1: source_a, 2: source_b}, [owner_a, owner_b], [])
    assert sum(out["v98_document_pointer_presence_disjoint"].values()) == 2
    assert sum(out["v98_mismatch_document_pointer_cross_disjoint"].values()) == 2
    assert out["historical_writes_authorized"] == 0


@pytest.mark.parametrize("dates,expected", [
    ([date(2025, 10, 17)],
     "SOURCE_END_EQUALS_STORED_MINUTES_DATE_NOT_VISIT_PROOF"),
    ([date(2025, 10, 18), date(2025, 10, 17)],
     "SOURCE_END_EQUALS_STORED_MINUTES_DATE_NOT_VISIT_PROOF"),
    ([date(2025, 10, 16)],
     "STORED_MINUTES_ALL_BEFORE_SOURCE_END_REVIEW"),
    ([date(2025, 10, 18)],
     "STORED_MINUTES_ALL_AFTER_SOURCE_END_REVIEW"),
    ([date(2025, 10, 16), date(2025, 10, 18)],
     "STORED_MINUTES_BRACKET_SOURCE_END_REVIEW"),
    ([], "NO_STORED_MINUTES_CHILDREN"),
])
def test_v99_minutes_date_does_not_prove_actual_visit(dates, expected):
    source = source_row()
    owner = canonical_row()
    owner["minutes_child_count"] = len(dates)
    children = [
        {"ordinal": i, "recorded_on": d}
        for i, d in enumerate(dates, 1)
    ]
    assert classify_v99_minutes_coverage(source, owner, children) == expected


def test_v99_minutes_not_loaded_is_distinct_from_no_minutes():
    source = source_row()
    owner = canonical_row()
    owner["minutes_child_count"] = 1
    assert classify_v99_minutes_coverage(source, owner, None) == "MINUTES_CHILDREN_NOT_LOADED"


@pytest.mark.parametrize("children,count,error", [
    ([{"ordinal": 1, "recorded_on": date(2025, 10, 17)}], 2,
     "BLOCKED=V99_MINUTES_CHILD_COUNT_DRIFT"),
    ([{"ordinal": 0, "recorded_on": date(2025, 10, 17)}], 1,
     "BLOCKED=V99_MINUTES_ORDINAL"),
    ([{"ordinal": 1, "recorded_on": "17/10/2025"}], 1,
     "BLOCKED=V99_MINUTES_DATE"),
])
def test_v99_minutes_fail_closed_on_drift(children, count, error):
    owner = canonical_row()
    owner["minutes_child_count"] = count
    with pytest.raises(ValueError, match=error):
        classify_v99_minutes_coverage(source_row(), owner, children)


@pytest.mark.parametrize("cause,n,expected", [
    ("START_EQUALS_SOURCE_END_REVIEW", 0, "P1_NO_RECORDED_DECISION"),
    ("START_ONLY_OFFSET_1_TO_7_DAYS_PROTECT", 0, "P1_NO_RECORDED_DECISION"),
    ("START_ONLY_OFFSET_1_TO_7_DAYS_PROTECT", 1, "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"),
    ("START_EQUALS_SOURCE_END_REVIEW", 1, "P3_END_AS_START_WITH_DECISION"),
])
def test_v99_priority_deterministic_not_approval(cause, n, expected):
    owner = canonical_row()
    owner["recorded_decision_count"] = n
    assert classify_v99_review_priority(cause, owner) == expected


def test_v99_real_child_alignment_aggregate_cannot_approve():
    source = source_row()
    source["bbkt_reference"] = "17/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner["minutes_child_count"] = 1
    children = [{
        "outcome_id": "o1", "ordinal": 1, "recorded_on": date(2025, 10, 17),
        "recorded_time": None, "legacy_raw": "17/10/2025",
        "source_format": "date", "precision": "day",
    }]
    out = audit_fields({1: source}, [owner], [], minutes_children=children)
    assert out["v99_minutes_source_end_alignment_disjoint"] == {
        "SOURCE_END_EQUALS_STORED_MINUTES_DATE_NOT_VISIT_PROOF": 1
    }
    assert out["v99_review_priority_disjoint"] == {"P1_NO_RECORDED_DECISION": 1}
    assert out["v99_priority_minutes_cross_disjoint"] == {
        "P1_NO_RECORDED_DECISION__SOURCE_END_EQUALS_STORED_MINUTES_DATE_NOT_VISIT_PROOF": 1
    }
    assert out["v99_minutes_dates_prove_visit_dates"] is False
    assert out["v99_priority_is_business_approval"] is False
    assert out["v99_original_documents_verified"] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["database_writes"] == 0


@pytest.mark.parametrize("decisions,bindings,minutes,expected", [
    (0, 0, [],
     "NO_RECORDED_DECISION__NO_MINUTES_CHILD"),
    (1, 0, [],
     "RECORDED_DECISION_NO_ISSUED_VERSION_BINDING__NO_MINUTES_CHILD"),
    (1, 1, [],
     "ALL_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY__NO_MINUTES_CHILD"),
    (3, 1, [],
     "SOME_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY__NO_MINUTES_CHILD"),
    (1, 1, [{"precision": "DAY", "source_format": "legacy-date"}],
     "ALL_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY__MINUTES_SOURCE_METADATA_ONLY_NOT_ORIGINAL_DOCUMENT"),
])
def test_v100_traceability_is_not_signed_document_proof(
    decisions, bindings, minutes, expected
):
    owner = canonical_row()
    owner["recorded_decision_count"] = decisions
    owner["recorded_decision_document_binding_count"] = bindings
    owner["minutes_child_count"] = len(minutes)
    assert classify_v100_document_traceability(owner, minutes) == expected


@pytest.mark.parametrize("field,bad,expected", [
    ("recorded_decision_count", True, "BLOCKED=V100_DOCUMENT_COUNT"),
    ("recorded_decision_document_binding_count", -1, "BLOCKED=V100_DOCUMENT_COUNT"),
    ("recorded_decision_document_binding_count", 2, "BLOCKED=V100_BINDING_DECISION_COUNT"),
    ("minutes_child_count", "1", "BLOCKED=V100_DOCUMENT_COUNT"),
])
def test_v100_traceability_bad_count_fails_closed(field, bad, expected):
    owner = canonical_row()
    owner["recorded_decision_count"] = 1
    owner["recorded_decision_document_binding_count"] = 0
    owner["minutes_child_count"] = 0
    owner[field] = bad
    with pytest.raises(ValueError, match=expected):
        classify_v100_document_traceability(owner, [])


def test_v100_missing_minutes_metadata_fails_closed():
    owner = canonical_row()
    owner["recorded_decision_document_binding_count"] = 0
    owner["minutes_child_count"] = 1
    with pytest.raises(ValueError, match="BLOCKED=V100_MINUTES_SOURCE_METADATA"):
        classify_v100_document_traceability(owner, [{"precision": None, "source_format": "date"}])


def test_v100_does_not_infer_missing_minutes_children():
    owner = canonical_row()
    owner["recorded_decision_document_binding_count"] = 0
    owner["minutes_child_count"] = 1
    assert classify_v100_document_traceability(owner, None).endswith(
        "__MINUTES_CHILDREN_NOT_LOADED"
    )
    with pytest.raises(ValueError, match="BLOCKED=V100_MINUTES_COUNT_DRIFT"):
        classify_v100_document_traceability(owner, [])


def test_v100_end_as_start_with_metadata_no_business_authorization():
    source = source_row()
    source["bbkt_reference"] = "17/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner["recorded_decision_count"] = 1
    owner["recorded_decision_document_binding_count"] = 1
    owner["minutes_child_count"] = 1
    child = {
        "outcome_id": "o1", "ordinal": 1, "recorded_on": date(2025, 10, 17),
        "recorded_time": None, "legacy_raw": "17/10/2025",
        "source_format": "date", "precision": "DAY",
    }
    out = audit_fields({1: source}, [owner], [], minutes_children=[child])
    assert out["v100_document_traceability_disjoint"] == {
        "ALL_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY__MINUTES_SOURCE_METADATA_ONLY_NOT_ORIGINAL_DOCUMENT": 1
    }
    assert out["v100_priority_document_traceability_cross_disjoint"] == {
        "P3_END_AS_START_WITH_DECISION__ALL_RECORDED_DECISIONS_HAVE_VERSION_BINDINGS_METADATA_ONLY__MINUTES_SOURCE_METADATA_ONLY_NOT_ORIGINAL_DOCUMENT": 1
    }
    for key in (
        "v100_document_version_bytes_verified",
        "v100_document_signatures_verified",
        "v100_minute_visits_authenticated",
        "v100_legal_decision_issuance_verified",
        "v100_reviewer_adjudication_present",
    ):
        assert out[key] is False
    assert out["historical_auto_recovery_eligible"] == 0
    assert out["historical_writes_authorized"] == 0
    assert out["database_writes"] == 0


@pytest.mark.parametrize("values,expected", [
    ((0, 0, 0, 0, 0, 0),
     "NO_CASE_FOLDER_LOCATOR_OBSERVED__NO_CASE_DOCUMENT_ROW_OBSERVED"),
    ((1, 0, 0, 0, 0, 0),
     "CASE_FOLDER_BINDING_METADATA__NO_CASE_DOCUMENT_ROW_OBSERVED"),
    ((0, 0, 0, 0, 0, 1),
     "LOOKUP_ATTEMPT_METADATA_NO_BINDING__NO_CASE_DOCUMENT_ROW_OBSERVED"),
    ((0, 1, 0, 0, 0, 0),
     "NO_CASE_FOLDER_LOCATOR_OBSERVED__CASE_DOCUMENT_WITHOUT_VERSION"),
    ((1, 2, 3, 0, 2, 0),
     "CASE_FOLDER_BINDING_METADATA__CASE_DOCUMENT_VERSION_WITHOUT_EXACT_LOCATOR"),
    ((0, 1, 1, 1, 1, 0),
     "NO_CASE_FOLDER_LOCATOR_OBSERVED__CASE_DOCUMENT_VERSION_LOCATOR_METADATA"),
])
def test_v101_storage_locator_metadata_not_file_existence(values, expected):
    fields = (
        "v101_case_storage_binding_count", "v101_case_document_count",
        "v101_case_document_version_count", "v101_case_version_locator_count",
        "v101_case_version_checksum_count", "v101_storage_resolution_count",
    )
    owner = canonical_row()
    owner.update(dict(zip(fields, values)))
    assert classify_v101_storage_locator_evidence(owner) == expected


def test_v101_missing_metadata_is_explicitly_unloaded_not_missing_document():
    assert classify_v101_storage_locator_evidence(canonical_row()) == (
        "STORAGE_METADATA_NOT_LOADED"
    )


@pytest.mark.parametrize("key,value,error", [
    ("v101_case_storage_binding_count", -1, "BLOCKED=V101_STORAGE_METADATA_COUNT"),
    ("v101_case_document_count", True, "BLOCKED=V101_STORAGE_METADATA_COUNT"),
    ("v101_case_document_version_count", "2", "BLOCKED=V101_STORAGE_METADATA_COUNT"),
    ("v101_case_version_locator_count", 2, "BLOCKED=V101_STORAGE_RELATIONSHIP"),
    ("v101_case_version_checksum_count", 2, "BLOCKED=V101_STORAGE_RELATIONSHIP"),
])
def test_v101_fail_closed_on_corrupt_storage_metadata(key, value, error):
    fields = (
        "v101_case_storage_binding_count", "v101_case_document_count",
        "v101_case_document_version_count", "v101_case_version_locator_count",
        "v101_case_version_checksum_count", "v101_storage_resolution_count",
    )
    owner = canonical_row()
    owner.update(dict(zip(fields, (0, 1, 1, 0, 0, 0))))
    owner[key] = value
    with pytest.raises(ValueError, match=error):
        classify_v101_storage_locator_evidence(owner)


def test_v101_case_without_locator_never_implies_document_absent():
    source = source_row()
    source["bbkt_reference"] = "17/10/2025"
    owner = canonical_row()
    owner["inspected_on"] = date(2025, 10, 17)
    owner["inspected_to_on"] = None
    owner.update({
        "v101_case_storage_binding_count": 0,
        "v101_case_document_count": 0,
        "v101_case_document_version_count": 0,
        "v101_case_version_locator_count": 0,
        "v101_case_version_checksum_count": 0,
        "v101_storage_resolution_count": 0,
    })
    report = audit_fields({1: source}, [owner], [])
    assert report["v101_case_storage_locator_evidence_disjoint"] == {
        "NO_CASE_FOLDER_LOCATOR_OBSERVED__NO_CASE_DOCUMENT_ROW_OBSERVED": 1
    }
    assert report["v101_priority_storage_locator_cross_disjoint"] == {
        "P1_NO_RECORDED_DECISION__NO_CASE_FOLDER_LOCATOR_OBSERVED__NO_CASE_DOCUMENT_ROW_OBSERVED": 1
    }
    for key in (
        "v101_external_storage_scanned",
        "v101_document_binaries_checked",
        "v101_absent_record_proves_document_missing",
        "v101_physical_paper_inventory_verified",
    ):
        assert report[key] is False
    assert report["historical_writes_authorized"] == 0
    assert report["database_writes"] == 0
