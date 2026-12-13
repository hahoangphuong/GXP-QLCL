"""V105 owner-crosscheck: 112/29/3 exact replay, four owner outcomes."""
from __future__ import annotations

import json
import pytest

from tools.audit_legacy_storage_triage_v105_readonly import (
    OwnerEvidenceProbe, classify_site_only_owner,
)


def selected():
    return [{
        "priority": ("P1_NO_RECORDED_DECISION" if i < 38
                     else "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"),
        "site": i + 1,
        "code": f"KT-{i + 1}",
        "years": (2026,) if i in {36, 37, 143} else (2025,),
    } for i in range(144)]


def owners():
    result = [{
        "legacy_id": i + 1,
        "site_legacy_id": i + 1,
        "legacy_inspection_code": f"KT-{i + 1}",
    } for i in range(1496)]
    result[500]["legacy_inspection_code"] = "KT-2999"
    result[500]["site_legacy_id"] = 30
    result[501]["legacy_inspection_code"] = "KT-2998"
    result[501]["site_legacy_id"] = 800
    return result


def year_rows(year):
    if year == 2026:
        raise FileNotFoundError()
    assert year == 2025
    matched = set(range(29)) | set(range(38, 121))
    rows = [
        (f"Facility (ID-{i + 1}) (KT-{i + 1})", True)
        for i in sorted(matched)
    ]
    rows.extend([
        ("Different inspection (ID-30) (KT-2999)", True),
        ("Other site code (ID-31) (KT-2998)", True),
        ("Orphan code (ID-122) (KT-77777)", True),
        ("Unspecified inspection (ID-123)", True),
    ])
    rows.extend((f"unrelated {i}", True) for i in range(25))
    return iter(rows)


def test_v105_owner_crosscheck_four_site_only_cases_without_side_effects():
    calls = {"years": 0, "children": 0}

    def years(year):
        calls["years"] += 1
        return year_rows(year)

    def children(year, folder):
        calls["children"] += 1
        return iter([("4.minutes.docx", False), ("9.certificate.pdf", False)])

    probe = OwnerEvidenceProbe(years, children)
    probe.set_readonly_owners(owners())
    report = probe.probe(selected())

    assert report["status_disjoint"] == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
    }
    assert report["site_only_kt_owner_review_disjoint"] == {
        "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 1,
        "KT_TOKEN_OTHER_SITE_REVIEW": 1,
        "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW": 1,
        "NO_KT_STYLE_TOKEN_REVIEW": 1,
    }
    assert report["read_only_owner_rows_indexed"] == 1496
    assert calls == {"years": 2, "children": 112}
    assert report["additional_sql_queries_after_v102"] == 0
    assert report["additional_smb_calls_after_v104"] == 0
    assert report["site_only_folder_reassigned"] is False
    assert report["different_kt_proves_same_case"] is False
    assert report["historical_dates_modified"] is False
    assert report["document_binaries_opened"] is False
    assert report["database_writes"] == report["storage_bindings_written"] == 0
    serialized = json.dumps(report)
    for sensitive in ("KT-2999", "KT-2998", "KT-77777", "Facility (ID-"):
        assert sensitive not in serialized


def test_v105_duplicate_code_same_site_is_not_unique():
    table = {"kt-other": {(10, 42), (11, 42)}}
    assert classify_site_only_owner({"kt-other"}, 42, table) == (
        "KT_TOKEN_MULTIPLE_CASE_OWNERS_REVIEW"
    )


def test_v105_multiple_tokens_are_ambiguous_even_with_same_site_owner():
    assert classify_site_only_owner(
        {"kt-one", "kt-two"}, 42, {"kt-one": {(1, 42)}}
    ) == "MULTIPLE_DIFFERENT_KT_TOKENS_REVIEW"


def test_v105_missing_sql_owner_index_fails_closed():
    probe = OwnerEvidenceProbe(year_rows, lambda *_: iter(()))
    with pytest.raises(ValueError, match="BLOCKED=V102_V105_OWNER_INDEX_MISSING"):
        probe.probe(selected())


def test_v105_invalid_owner_projection_fails_closed():
    probe = OwnerEvidenceProbe(year_rows, lambda *_: iter(()))
    with pytest.raises(ValueError, match="BLOCKED=V102_V105_OWNER_COUNT"):
        probe.set_readonly_owners(owners()[:-1])


def test_v105_refuses_p3_addition():
    data = selected()
    data[0]["priority"] = "P3_END_AS_START_WITH_DECISION"
    probe = OwnerEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owners())
    with pytest.raises(ValueError, match="BLOCKED=V102_PRIORITY_INPUT"):
        probe.probe(data)
