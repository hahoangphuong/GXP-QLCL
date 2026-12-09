"""V107 decision-link metadata regression, including full 144-case V106 replay."""
from __future__ import annotations

import json
import pytest

from tools.audit_legacy_storage_triage_v107_readonly import (
    DecisionEvidenceProbe, classify_decision_pair,
)


def selected():
    return [{
        "priority": ("P1_NO_RECORDED_DECISION" if i < 38
                     else "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"),
        "site": i + 1, "code": f"KT-{i+1}",
        "years": (2026,) if i in {36, 37, 143} else (2025,),
    } for i in range(144)]


def owner_rows():
    rows = [{
        "legacy_id": i+1, "site_legacy_id": i+1,
        "legacy_inspection_code": f"KT-{i+1}",
        "recorded_decision_count": 0,
    } for i in range(1496)]
    rows[500].update({"legacy_inspection_code": "KT-2999",
                      "site_legacy_id": 30, "recorded_decision_count": 1})
    rows[501].update({"legacy_inspection_code": "KT-2998",
                      "site_legacy_id": 31})
    rows[30]["recorded_decision_count"] = 1
    rows[501]["recorded_decision_count"] = 1
    return rows


def source_rows():
    return {i: {"inspected_at": "15-17/10/2025"}
            for i in range(1, 1497)}


def year_rows(year):
    if year == 2026:
        raise FileNotFoundError()
    matched = set(range(29)) | set(range(38, 121))
    data = [(f"Facility (ID-{i+1}) (KT-{i+1})", True)
            for i in sorted(matched)]
    data += [
        ("Other inspection (ID-30) (KT-2999)", True),
        ("Other inspection (ID-31) (KT-2998)", True),
        ("No owner (ID-122) (KT-77777)", True),
        ("No KT (ID-123)", True),
    ]
    return iter(data)


def decision_rows():
    return [
        {"legacy_id": 31, "decision_id": "decision-31",
         "related_decision_id": None, "relation_type": None,
         "reference": "QD-31"},
        {"legacy_id": 501, "decision_id": "decision-501",
         "related_decision_id": None, "relation_type": None,
         "reference": "QD-501"},
        {"legacy_id": 502, "decision_id": "decision-502",
         "related_decision_id": None, "relation_type": None,
         "reference": "QD-502"},
    ]


def ready_probe(decisions=None):
    probe = DecisionEvidenceProbe(year_rows, lambda *_: iter([
        ("4.minutes.docx", False), ("9.report.pdf", False),
    ]))
    probe.set_readonly_owners(owner_rows())
    probe.set_readonly_source(source_rows())
    probe.set_readonly_decisions(decision_rows() if decisions is None else decisions)
    return probe


def test_v107_frozen_144_112_29_3_with_no_extra_smb_or_assignment():
    data = ready_probe().probe(selected())
    assert data["schema"] == "gxp-legacy-v107-cross-case-decision-evidence/v1"
    assert data["status_disjoint"] == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
    }
    assert data["site_only_kt_owner_review_disjoint"] == {
        "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 2,
        "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW": 1,
        "NO_KT_STYLE_TOKEN_REVIEW": 1,
    }
    assert data["same_site_pair_decision_relation_review_disjoint"] == {
        "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS": 1,
        "BOTH_CASES_DECISIONS_NO_CROSS_CASE_LINK_REVIEW": 1,
    }
    assert data["decision_metadata_rows_scanned"] == 3
    assert data["additional_readonly_decision_queries"] == 1
    assert data["additional_smb_calls_after_v106"] == 0
    assert data["external_kt_provenance_verified"] is False
    assert data["case_parent_child_lineage_proven"] is False
    assert data["folder_identity_automatically_reconciled"] is False
    assert data["database_writes"] == data["storage_bindings_written"] == 0
    dumped = json.dumps(data)
    for secret in ("QD-31", "decision-501", "KT-2998", "(ID-31)", "KT-77777"):
        assert secret not in dumped


def test_v107_cross_case_decision_relation_is_not_case_lineage_proof():
    a = [{"decision_id": "A", "related_decision_id": "B",
          "relation_type": "REPLACES", "reference": "QD-a"}]
    b = [{"decision_id": "B", "related_decision_id": None,
          "relation_type": None, "reference": "QD-b"}]
    assert classify_decision_pair(a, b) == "CROSS_CASE_DECISION_LINK_RECORDED_REVIEW"
    a[0]["related_decision_id"] = None
    a[0]["relation_type"] = None
    a[0]["reference"] = "QD-b"
    assert classify_decision_pair(a, b) == (
        "SHARED_DECISION_REFERENCE_NO_CROSS_CASE_LINK_REVIEW"
    )
    a[0]["reference"] = "QD-a"
    assert classify_decision_pair(a, b) == (
        "BOTH_CASES_DECISIONS_NO_CROSS_CASE_LINK_REVIEW"
    )


def test_v107_decision_count_parity_fail_closed():
    probe = DecisionEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owner_rows())
    with pytest.raises(ValueError, match="BLOCKED=V102_V107_DECISION_COUNT_PARITY"):
        probe.set_readonly_decisions(decision_rows()[:-1])


def test_v107_invalid_decision_relation_shape_fail_closed():
    rows = decision_rows()
    rows[0]["relation_type"] = "AMENDS"
    probe = DecisionEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owner_rows())
    with pytest.raises(ValueError, match="BLOCKED=V102_V107_RELATION_PAIR"):
        probe.set_readonly_decisions(rows)


def test_v107_missing_decisions_hook_blocks_before_storage():
    probe = DecisionEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owner_rows())
    probe.set_readonly_source(source_rows())
    with pytest.raises(ValueError, match="BLOCKED=V102_V107_DECISIONS_MISSING"):
        probe.probe(selected())


def test_v107_rejects_decision_row_budget():
    probe = DecisionEvidenceProbe(year_rows, lambda *_: iter(()))
    probe.set_readonly_owners(owner_rows())
    with pytest.raises(ValueError, match="BLOCKED=V102_V107_DECISION_ROW_BUDGET"):
        probe.set_readonly_decisions([{}] * 20001)
