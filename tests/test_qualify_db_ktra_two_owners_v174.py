"""V174 two-owner combined qualification gates; no database and no pytest."""
from __future__ import annotations
import unittest
from test_qualify_db_ktra_grade_owner_v173 import fixture
from tools.qualify_db_ktra_two_owners_v174 import combine


def data():
    source, grades = fixture()
    assessment = []
    for key in range(640, 1404):
        src = source["db.ktra"][key - 1]
        if key >= 1195:
            src["Kết quả"] = "Đạt"
            src["Đ. giá"] = "-"
        row = {
            "legacy_inspection_id": key,
            "case_id": str(key),
            "assessment_id": "assessment-" + str(key),
            "outcome_id": str(key),
            "assessment_row_version": 2,
            "outcome_row_version": 2,
            "assessment_proposed_value": "Đạt",
            "outcome_current_value": "Đạt",
            "write_authorized": False,
            "approval_reference": None,
            "proposed_replacement_value": None,
        }
        assessment.append(row)
    return source, grades, {
        "schema": "gxp-v159b-assessment-proposals-readonly/v1",
        "database": "gxp_legacy_rehearsal",
        "candidate_count": 764,
        "approved_fields": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
        "records": assessment,
    }


class TwoOwnerTests(unittest.TestCase):
    def test_combines_disjoint_fields_not_double_counted_cases(self):
        source, grades, assessments = data()
        r = combine(source, grades, assessments)
        self.assertEqual((r["field_level_reviews"], r["unique_legacy_cases"],
                          r["same_case_two_owner_reviews"]), (1958, 1403, 555))
        self.assertEqual((r["assessment_only_cases"], r["outcome_only_cases"]), (209, 639))
        self.assertTrue(all(not x["write_authorized"] for x in r["assessment_records"]))
        self.assertFalse(r["historical_writes_authorized"])

    def test_rejects_approval(self):
        a, b, c = data()
        c["records"][0]["write_authorized"] = True
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_DENY_ALL"):
            combine(a, b, c)

    def test_rejects_mismatched_assessment_source(self):
        a, b, c = data()
        a["db.ktra"][1195 - 1]["Kết quả"] = "Sai"
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_SOURCE"):
            combine(a, b, c)

    def test_rejects_cross_owner_version_drift(self):
        a, b, c = data()
        c["records"][0]["outcome_row_version"] = 3
        with self.assertRaisesRegex(ValueError, "CROSS_OWNER_LOCK"):
            combine(a, b, c)

    def test_rejects_wrong_assessment_version(self):
        a, b, c = data()
        c["records"][0]["assessment_row_version"] = 1
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_OWNER_LOCK"):
            combine(a, b, c)

    def test_rejects_duplicate_assessment_id(self):
        a, b, c = data()
        c["records"][1]["legacy_inspection_id"] = c["records"][0]["legacy_inspection_id"]
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_IDENTITY"):
            combine(a, b, c)

    def test_rejects_missing_assessment(self):
        a, b, c = data()
        c["records"].pop()
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_MANIFEST_COUNT"):
            combine(a, b, c)

    def test_rejects_false_global_approval(self):
        a, b, c = data()
        c["approved_fields"] = 1
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_MANIFEST_CONTRACT"):
            combine(a, b, c)


if __name__ == "__main__":
    unittest.main()
