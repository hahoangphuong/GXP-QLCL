"""V103 bounded metadata triage: source-pinned, fake SMB, no live NAS dependency."""
from __future__ import annotations

import json
import pytest

from tools.audit_legacy_storage_triage_v103_readonly import (
    DiagnosticProbe, SCHEMA,
)


def selected_144():
    matched = set(range(29)) | set(range(38, 121))
    missing = set(range(29, 36)) | set(range(121, 143))
    unavailable = {36, 37, 143}
    assert len(matched) == 112 and len(missing) == 29
    result = []
    for i in range(144):
        result.append({
            "priority": "P1_NO_RECORDED_DECISION" if i < 38
                        else "P2_OTHER_SCALAR_OFFSET_WITH_DECISION",
            "site": i + 1,
            "code": f"KT-{i+1}",
            "years": (2026,) if i in unavailable else (2025,),
        })
    return result, matched, missing, unavailable


def synthetic_year(matched, missing):
    # These are fake source-year metadata. No paths or live SMB calls.
    for i in sorted(matched):
        yield (f"Facility (ID-{i+1}) (KT-{i+1})", True)
    # Missing evidence subgroups must never become an exact match.
    for i in sorted(missing):
        if i % 4 == 0:
            yield (f"Other site (ID-{i+1})", True)
        elif i % 4 == 1:
            yield (f"Other code (KT-{i+1})", True)
        elif i % 4 == 2:
            yield (f"Non-directory (ID-{i+1}) (KT-{i+1}).txt", False)
        else:
            yield (f"Unrelated folder {i+1}", True)


def test_v103_cohort_112_29_3_metadata_only_and_disjoint():
    cases, matched, missing, _ = selected_144()
    visited = []

    def year_entries(year):
        if year == 2026:
            raise FileNotFoundError("inaccessible source year")
        assert year == 2025
        return synthetic_year(matched, missing)

    def children(year, folder_name):
        visited.append((year, folder_name))
        return iter([
            ("4.2. minutes.docx", False),
            ("9. signed-looking.pdf", False),
            ("more", True),
        ])

    report = DiagnosticProbe(year_entries, children).probe(cases)
    assert report["schema"] == SCHEMA
    assert report["status_disjoint"] == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
    }
    assert sum(report["not_found_reason_disjoint"].values()) == 29
    assert report["unavailable_year_evidence"] == {
        "CANDIDATE_WITH_UNAVAILABLE_YEAR_ROOT": 3,
        "UNAVAILABLE_YEAR_REFERENCES": 3,
    }
    assert report["matched_folder_document_shapes"]["WORD_AND_PDF_DIRECT"] == 112
    assert report["matched_folder_document_shapes"]["HAS_NESTED_FOLDER_UNINSPECTED"] == 112
    assert report["filename_numeric_prefix_folder_presence"] == {
        "PREFIX_4": 112, "PREFIX_9": 112,
    }
    assert report["direct_child_types_aggregate"] == {
        "DIRECT_CHILD_DIR": 112, "PDF": 112, "WORD": 112,
    }
    assert len(visited) == 112
    assert report["distinct_year_roots_attempted"] == 2
    assert report["document_binaries_opened"] is False
    assert report["not_found_proves_absence"] is False
    assert report["year_search_expanded_beyond_source"] is False
    assert report["nested_directories_opened"] is False
    assert report["storage_bindings_written"] == report["database_writes"] == 0
    output = json.dumps(report)
    assert "Facility" not in output
    assert "KT-" not in output
    assert "signed-looking.pdf" not in output


def test_v103_fail_closed_on_children_budget():
    cases, matched, missing, _ = selected_144()
    def year_entries(year):
        if year == 2026:
            raise FileNotFoundError()
        return synthetic_year(matched, missing)

    with pytest.raises(ValueError, match="BLOCKED=V102_CHILD_ENTRIES_LIMIT"):
        DiagnosticProbe(
            year_entries, lambda *args: (("x.docx", False) for _ in range(121))
        ).probe(cases)


def test_v103_fail_closed_on_v102_partition_drift():
    cases, matched, missing, _ = selected_144()
    # Removing the one exact folder must not be silently accepted.
    removed = set(matched)
    removed.remove(0)
    def year_entries(year):
        if year == 2026:
            raise FileNotFoundError()
        return synthetic_year(removed, missing)
    with pytest.raises(ValueError, match="BLOCKED=V102_V102_REPLAY_DRIFT"):
        DiagnosticProbe(year_entries, lambda *_: iter(())).probe(cases)


def test_v103_does_not_scan_unapproved_year():
    cases, matched, missing, _ = selected_144()
    actual_years = set()
    def year_entries(year):
        actual_years.add(year)
        if year == 2026:
            raise PermissionError("private SMB share")
        return synthetic_year(matched, missing)
    DiagnosticProbe(year_entries, lambda *_: iter(())).probe(cases)
    assert actual_years == {2025, 2026}


def test_v103_rejects_extra_p3_case():
    cases, _, _, _ = selected_144()
    cases[0]["priority"] = "P3_END_AS_START_WITH_DECISION"
    with pytest.raises(ValueError, match="BLOCKED=V102_PRIORITY_INPUT"):
        DiagnosticProbe(lambda *_: iter(()), lambda *_: iter(())).probe(cases)
