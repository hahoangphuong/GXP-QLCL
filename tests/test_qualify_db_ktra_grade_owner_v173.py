"""Synthetic V173 gates: standard library only; no database, pytest, or writes."""
from __future__ import annotations

import unittest
from tools.qualify_db_ktra_grade_owner_v173 import digest, norm, qualify


def fixture():
    source = [{"ID": str(i), "Kết quả": "-", "Đ. giá": "-", "ĐÁNH GIÁ CUỐI": "-"}
              for i in range(1, 1534)]
    records = []
    for i in range(1, 1195):
        s = source[i - 1]
        if i <= 236:
            kind, old, assessment, grade = "SQL_NULL_REVIEW", None, None, "A"
        elif i <= 639:
            kind, old, assessment, grade = "SENTINEL_REVIEW", "-", None, "Nội dung dài cần giữ"
        else:
            kind, old, assessment, grade = "REPLACE_EXISTING_PROTECTED_REVIEW", "Đạt", "Đạt", "B"
        s["Kết quả"], s["Đ. giá"], s["ĐÁNH GIÁ CUỐI"] = assessment or "-", grade, "A"
        records.append({
            "legacy_inspection_id": i,
            "case_id": str(i),
            "outcome_id": str(i),
            "expected_row_version": 2,
            "classification": kind,
            "source_grade_for_human_review": grade,
            "source_grade_sha256": digest(grade),
            "expected_old_outcome": old,
            "expected_old_outcome_sha256": digest(old),
            "source_assessment_sha256": digest(assessment),
            "final_evaluation_sha256": digest("A"),
            "field_specific_approval_reference": None,
            "proposal_only": True,
            "write_authorized": False,
        })
    manifest = {
        "schema": "gxp-v171b-conditional-grade-review/no-write/v1",
        "database": "gxp_legacy_rehearsal",
        "revision": "20261125_0034",
        "candidate_count": 1194,
        "field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
        "records": records,
    }
    return {"db.ktra": source}, manifest


class V173Tests(unittest.TestCase):
    def test_all_1194_and_separate_owners(self):
        s, m = fixture()
        result = qualify(s, m)
        self.assertEqual(result["count"], 1194)
        self.assertEqual(result["counts"], {
            "REPLACE_EXISTING_PROTECTED_REVIEW": 555,
            "SENTINEL_REVIEW": 403,
            "SQL_NULL_REVIEW": 236,
        })
        self.assertEqual(result["owner_contract"]["Kết quả"], "CaseAssessment.assessment_result")
        self.assertEqual(result["owner_contract"]["Đ. giá"], "InspectionOutcome.outcome_result")
        self.assertFalse(result["historical_writes_authorized"])
        self.assertTrue(all(not item["write_authorized"] for item in result["records"]))

    def test_rejects_changed_grade(self):
        s, m = fixture()
        s["db.ktra"][0]["Đ. giá"] = "C"
        with self.assertRaisesRegex(ValueError, "VALUE_FENCE"):
            qualify(s, m)

    def test_rejects_changed_outcome_hash(self):
        s, m = fixture()
        m["records"][0]["expected_old_outcome_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "VALUE_FENCE"):
            qualify(s, m)

    def test_rejects_false_approval(self):
        s, m = fixture()
        m["records"][0]["write_authorized"] = True
        with self.assertRaisesRegex(ValueError, "DENY_ALL"):
            qualify(s, m)

    def test_rejects_bad_version(self):
        s, m = fixture()
        m["records"][0]["expected_row_version"] = 0
        with self.assertRaisesRegex(ValueError, "OWNER_VERSION"):
            qualify(s, m)

    def test_rejects_nonhistorical_conflict(self):
        s, m = fixture()
        m["records"][-1]["expected_old_outcome"] = "Không trùng"
        m["records"][-1]["expected_old_outcome_sha256"] = digest("Không trùng")
        with self.assertRaisesRegex(ValueError, "COPY_BOUNDARY"):
            qualify(s, m)

    def test_rejects_duplicate_source_id(self):
        s, m = fixture()
        s["db.ktra"][1]["ID"] = "1"
        with self.assertRaisesRegex(ValueError, "SOURCE_ID"):
            qualify(s, m)

    def test_rejects_missing_record(self):
        s, m = fixture()
        m["records"].pop()
        with self.assertRaisesRegex(ValueError, "MANIFEST_COUNT"):
            qualify(s, m)

    def test_preserves_free_text(self):
        self.assertEqual(norm(" Đạt yêu cầu "), "Đạt yêu cầu")
        self.assertEqual(norm("0"), "0")
        self.assertIsNone(norm("-"))
        self.assertIsNone(norm("???"))


if __name__ == "__main__":
    unittest.main()
