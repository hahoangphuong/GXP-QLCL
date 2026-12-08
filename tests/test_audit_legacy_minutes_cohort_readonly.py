"""V61 contract: compare real child sequence without authorizing history changes."""
from datetime import date
import pytest
from tools.audit_legacy_minutes_cohort_readonly import (
    classify_owner, audit_cohort, source_minutes, classify_source_value,
)
from backend.app.domain.inspection_minutes_source import parse_source_minutes


def fixture(raw="21-06-2019; 15/02/2020"):
    children = parse_source_minutes(raw)
    return raw, {
        "legacy_id": 554, "outcome_id": "o1", "bbkt_reference": raw,
        "minutes_legacy_raw": None, "minutes_recorded_on": None,
    }, [{
        "outcome_id": "o1",
        **rec,
    } for rec in children]


def test_multidate_exact_and_different_raw_storage_is_valid():
    raw, owner, children = fixture()
    assert classify_owner(raw, owner, children) == "EXACT_SOURCE_PRESERVED"
    owner["bbkt_reference"] = None
    owner["minutes_legacy_raw"] = raw
    assert classify_owner(raw, owner, children) == "EXACT_SOURCE_PRESERVED"


def test_singleton_exact_with_scalar_and_legacy_raw_only():
    raw = "2019-08-25 00:00:00+00:00"
    rec = parse_source_minutes(raw)[0]
    owner = {"minutes_legacy_raw": raw, "bbkt_reference": None,
             "minutes_recorded_on": date(2019, 8, 25)}
    assert classify_owner(raw, owner, [rec]) == "EXACT_SOURCE_PRESERVED"


@pytest.mark.parametrize("change,expected", [
    (lambda o,c: c.pop(), "CHILD_COUNT_MISMATCH"),
    (lambda o,c: c[0].update(recorded_on=date(2019, 6, 22)), "CHILD_CONTENT_OR_ORDER_MISMATCH"),
    (lambda o,c: c[0].update(ordinal=2), "CHILD_CONTENT_OR_ORDER_MISMATCH"),
    (lambda o,c: c[0].update(legacy_raw="wrong"), "CHILD_CONTENT_OR_ORDER_MISMATCH"),
    (lambda o,c: c[0].update(source_format="wrong"), "CHILD_CONTENT_OR_ORDER_MISMATCH"),
    (lambda o,c: c[0].update(precision="wrong"), "CHILD_CONTENT_OR_ORDER_MISMATCH"),
    (lambda o,c: o.update(minutes_recorded_on=date(2019, 6, 21)), "SCALAR_MULTIDATE_AMBIGUOUS_REVIEW"),
    (lambda o,c: o.update(bbkt_reference=None), "SOURCE_RAW_MISSING"),
])
def test_fail_closed_for_child_and_raw_drift(change, expected):
    raw, owner, children = fixture()
    change(owner, children)
    assert classify_owner(raw, owner, children) == expected


def test_missing_source_vs_missing_canonical_different():
    raw, owner, children = fixture("")
    owner["bbkt_reference"] = None
    owner["minutes_legacy_raw"] = None
    assert classify_owner("", owner, []) == "SOURCE_EMPTY_TARGET_EMPTY"
    owner["bbkt_reference"] = "1/1/2024"
    assert classify_owner("", owner, []) == "SOURCE_EMPTY_TARGET_RAW_PRESENT_REVIEW"
    assert classify_owner("nonsense", {"bbkt_reference": "nonsense", "minutes_legacy_raw": None,
                          "minutes_recorded_on": None}, []) == "SOURCE_UNPARSED_RAW_PRESERVED"


def test_aggregate_keeps_missing_case_and_outcome_as_distinct_classes():
    raw, owner, children = fixture()
    source = {554: raw, 555: "", 556: ""}
    owners = [owner, {"legacy_id": 556, "outcome_id": None}]
    result = audit_cohort(source, owners, children)
    assert result["canonical_classes"] == {
        "CANONICAL_CASE_MISSING": 1,
        "CANONICAL_OUTCOME_MISSING": 1,
        "EXACT_SOURCE_PRESERVED": 1,
    }
    assert result["observed_child_rows"] == 2
    assert result["database_writes"] == 0
    assert result["human_reviews_completed"] == 0


def test_duplicate_source_ids_and_blank_source_id():
    rows = [{"ID": "", "B. bản": ""}] * 1541 + [
        {"ID": "554", "B. bản": "a"},
        {"ID": "554", "B. bản": "b"},
    ]
    with pytest.raises(ValueError, match="V61_SOURCE_ID_DUPLICATE"):
        source_minutes({"db.ktra": rows})


def test_fail_closed_unknown_child_owner():
    raw, owner, children = fixture()
    children[0]["outcome_id"] = "other"
    with pytest.raises(ValueError, match="V61_ORPHAN_CHILD"):
        audit_cohort({554: raw}, [owner], children)


@pytest.mark.parametrize("raw,expected", [
    (None, "EMPTY"), ("", "EMPTY"), (" ", "EMPTY"),
    ("-", "MISSING_SENTINEL"), ("???", "MISSING_SENTINEL"),
    ("\\\\", "MISSING_SENTINEL"),
    ("Nguyễn Đức Toàn", "UNPARSED_TEXT"),
    ("2024-10-28 00:00:00+00:00", "SINGLE"),
    ("21-06-2019; 15/02/2020", "MULTI"),
    ("15-10-2022 và 02/8/2023", "MULTI"),
])
def test_v62_source_semantics_distinguish_sentinel_from_unparsed_text(raw, expected):
    assert classify_source_value(raw) == expected


def test_v62_missing_canonical_breakdown_does_not_invent_migration_decisions():
    result = audit_cohort({1: "-", 2: "Person Name", 3: "", 4: "2024-10-28"}, [], [])
    assert result["canonical_missing_by_source_class"] == {
        "EMPTY": 1, "MISSING_SENTINEL": 1,
        "SINGLE": 1, "UNPARSED_TEXT": 1,
    }
    assert result["canonical_classes"] == {"CANONICAL_CASE_MISSING": 4}
    assert result["historical_writes_authorized"] == 0
