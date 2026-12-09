"""V106 full frozen 144-case synthetic replay and negative privacy/lineage tests."""
from __future__ import annotations

from datetime import date
import json
import pytest

from tools.audit_legacy_storage_triage_v105_readonly import (
    classify_site_only_owner,
)
from tools.audit_legacy_storage_triage_v106_readonly import (
    SiblingSourceEvidenceProbe,
    decision_coverage,
    visit_relation,
    unknown_kt_source_anchor,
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
    records = [{
        "legacy_id": i + 1,
        "site_legacy_id": i + 1,
        "legacy_inspection_code": f"KT-{i + 1}",
    } for i in range(1496)]
    records[500]["legacy_inspection_code"] = "KT-2999"
    records[500]["site_legacy_id"] = 30
    records[501]["legacy_inspection_code"] = "KT-2998"
    records[501]["site_legacy_id"] = 800
    return records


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
        ("Other inspection (ID-31) (KT-2998)", True),
        ("Orphan inspection (ID-122) (KT-77777)", True),
        ("Site only (ID-123)", True),
    ])
    rows.extend((f"unrelated {i}", True) for i in range(25))
    return iter(rows)



def owner_rows():
    records = owners()
    for row in records:
        row["recorded_decision_count"] = 1
    records[29]["recorded_decision_count"] = 0
    records[500]["recorded_decision_count"] = 1
    records[30]["recorded_decision_count"] = 0
    records[501]["recorded_decision_count"] = 0
    records[501]["site_legacy_id"] = 31
    return records


def source_rows():
    result = {
        i: {"inspected_at": "15-17/10/2025"}
        for i in range(1, 1497)
    }
    result[30]["inspected_at"] = "15-17/10/2025"
    result[501]["inspected_at"] = "01-02/11/2025"
    result[31]["inspected_at"] = "10-11/12/2025"
    result[502]["inspected_at"] = "01-02/11/2025"
    return result


def probe_ready(years, children):
    probe = SiblingSourceEvidenceProbe(years, children)
    probe.set_readonly_owners(owner_rows())
    probe.set_readonly_source(source_rows())
    return probe


def test_v106_144_112_29_3_and_two_same_site_sibling_diagnostics():
    calls = {"year": 0, "children": 0}
    def years(y):
        calls["year"] += 1
        return year_rows(y)
    def children(y, name):
        calls["children"] += 1
        return iter([("4.minutes.docx", False), ("9.certificate.pdf", False)])
    report = probe_ready(years, children).probe(selected())

    assert report["schema"] == "gxp-legacy-v106-sibling-case-source-evidence/v1"
    assert report["status_disjoint"] == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
    }
    assert report["site_only_kt_owner_review_disjoint"] == {
        "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 2,
        "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW": 1,
        "NO_KT_STYLE_TOKEN_REVIEW": 1,
    }
    assert report["same_site_other_case_decision_coverage_disjoint"] == {
        "ONE_CASE_HAS_RECORDED_DECISION_METADATA": 1,
        "NEITHER_CASE_HAS_RECORDED_DECISION_METADATA": 1,
    }
    assert report["same_site_other_case_source_visit_relation_disjoint"] == {
        "TARGET_SOURCE_VISIT_BEFORE_OTHER": 1,
        "OTHER_SOURCE_VISIT_BEFORE_TARGET": 1,
    }
    assert report["unowned_kt_frozen_source_syntax_disjoint"] == {
        "NOT_CANONICAL_IMPORTED_KT_SYNTAX": 1,
    }
    assert report["site_only_folder_without_kt"] == 1
    assert report["same_site_other_case_pairs_reviewed"] == 2
    assert calls == {"year": 2, "children": 112}
    assert report["additional_sql_queries_after_v102"] == 0
    assert report["additional_smb_calls_after_v105"] == 0
    assert report["direct_case_lineage_evidence_observed"] is False
    assert report["decision_relationship_evidence_observed"] is False
    assert report["case_to_folder_assignment_authorized"] is False
    serialized = json.dumps(report)
    for secret in ("KT-2999", "KT-2998", "KT-77777", "ID-30", "ID-31"):
        assert secret not in serialized


def test_v106_helper_classification_guards():
    assert decision_coverage(1, 1) == "BOTH_CASES_HAVE_RECORDED_DECISION_METADATA"
    assert decision_coverage(0, 1) == "ONE_CASE_HAS_RECORDED_DECISION_METADATA"
    assert decision_coverage(0, 0) == "NEITHER_CASE_HAS_RECORDED_DECISION_METADATA"
    assert visit_relation(
        (date(2025, 1, 1), date(2025, 1, 2)),
        (date(2025, 2, 1), date(2025, 2, 2)),
    ) == "TARGET_SOURCE_VISIT_BEFORE_OTHER"
    assert visit_relation(None, None) == "SOURCE_VISIT_INTERVAL_UNRESOLVED"
    assert unknown_kt_source_anchor("kt-77777-gmp", {1, 2}) == (
        "SYNTACTIC_LEGACY_ID_OUTSIDE_FROZEN_SOURCE"
    )
    assert unknown_kt_source_anchor("kt-other", {1, 2}) == (
        "NOT_CANONICAL_IMPORTED_KT_SYNTAX"
    )


def test_v106_missing_source_hook_fails_closed():
    probe = SiblingSourceEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owner_rows())
    with pytest.raises(ValueError, match="BLOCKED=V102_V106_FROZEN_SOURCE_MISSING"):
        probe.probe(selected())


def test_v106_source_keys_drift_fails_closed():
    probe = SiblingSourceEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owner_rows())
    source = source_rows()
    del source[1]
    source[9999] = {"inspected_at": "15-17/10/2025"}
    with pytest.raises(ValueError, match="BLOCKED=V102_V106_SOURCE_OWNER_KEYS"):
        probe.set_readonly_source(source)
