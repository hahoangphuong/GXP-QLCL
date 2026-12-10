"""V104 zero-added-IO aggregate metadata triage regression gates."""
from __future__ import annotations

import json
import pytest

from tools.audit_legacy_storage_triage_v104_readonly import CachedEvidenceProbe


def records():
    result = []
    for i in range(144):
        result.append({
            "priority": "P1_NO_RECORDED_DECISION" if i < 38
                        else "P2_OTHER_SCALAR_OFFSET_WITH_DECISION",
            "site": i + 1,
            "code": f"KT-{i+1}",
            "years": (2026,) if i in {36, 37, 143} else (2025,),
        })
    return result


def fake_years(year):
    if year == 2026:
        raise FileNotFoundError("private unavailable year")
    assert year == 2025
    matched = set(range(29)) | set(range(38, 121))
    entries = [(f"Facility (ID-{i+1}) (KT-{i+1})", True)
               for i in sorted(matched)]
    entries += [
        ("Different inspection (ID-30) (KT-999)", True),
        ("Unparenthesized KT-31 (ID-31)", True),
        ("Only (ID-122) here", True),
        ("First (ID-123) here", True),
        ("Second (ID-123) here", True),
    ]
    entries += [(f"unrelated {i}", True) for i in range(25)]
    return iter(entries)


def test_v104_4_site_only_25_neither_3_unknown_112_observed():
    calls = {"years": 0, "children": 0}
    def years(y):
        calls["years"] += 1
        return fake_years(y)
    def children(y, name):
        calls["children"] += 1
        return iter([("4.minutes.docx", False), ("9.report.pdf", False)])
    report = CachedEvidenceProbe(years, children).probe(records())
    assert report["status_disjoint"] == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
    }
    assert report["not_found_reason_disjoint"] == {
        "SITE_TOKEN_ONLY_FOLDER": 4,
        "NEITHER_TOKEN_IN_CHECKED_YEAR_FOLDERS": 25,
    }
    assert report["site_only_code_shape_disjoint"] == {
        "OTHER_KT_STYLE_TOKEN_IN_SITE_FOLDER": 1,
        "EXPECTED_CODE_TEXT_WITHOUT_EXACT_TOKEN": 1,
        "NO_KT_STYLE_OR_EXPECTED_CODE_TEXT": 2,
    }
    assert report["site_only_folder_count_disjoint"] == {
        "ONE_SITE_TOKEN_FOLDER": 3,
        "MULTIPLE_SITE_TOKEN_FOLDERS": 1,
    }
    assert report["neither_token_year_population_disjoint"] == {
        "CHECKED_YEARS_NONEMPTY_NO_SITE_TOKEN": 25,
    }
    assert report["unavailable_year_coverage_disjoint"] == {
        "ALL_SOURCE_YEARS_UNAVAILABLE": 3,
    }
    assert calls == {"years": 2, "children": 112}
    assert report["additional_smb_calls_after_v103"] == 0
    assert report["additional_year_roots"] == 0
    assert report["additional_document_reads"] == 0
    assert report["exact_folder_reassignment"] is False
    assert report["site_only_is_identity_proof"] is False
    assert report["database_writes"] == report["storage_bindings_written"] == 0
    assert report["document_binaries_opened"] is False
    output = json.dumps(report)
    for sensitive in ("Facility (ID-", "Different inspection", "Unparenthesized", "9.report.pdf"):
        assert sensitive not in output


def test_v104_refuses_v102_drift_without_relaxing_baseline():
    def years(y):
        if y == 2026:
            raise FileNotFoundError()
        return iter(())
    with pytest.raises(ValueError, match="BLOCKED=V102_V102_REPLAY_DRIFT"):
        CachedEvidenceProbe(years, lambda *_: iter(())).probe(records())


def test_v104_refuses_extra_p3_population():
    cases = records()
    cases[0]["priority"] = "P3_END_AS_START_WITH_DECISION"
    with pytest.raises(ValueError, match="BLOCKED=V102_PRIORITY_INPUT"):
        CachedEvidenceProbe(fake_years, lambda *_: iter(())).probe(cases)
