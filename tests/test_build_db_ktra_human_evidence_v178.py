"""V178 confidential review evidence: synthetic mismatch tests (no DB)."""
from __future__ import annotations
import unittest
from test_build_db_ktra_review_queue_v177 import data as base_data
from tools.build_db_ktra_review_queue_v177 import prepare_queue
from tools.build_db_ktra_human_evidence_v178 import make_packet


def fixture():
    src, g, a, baseline, joined, live = base_data()
    return [src, prepare_queue(src, g, a, baseline, joined, live), g, a]


class V178EvidenceTests(unittest.TestCase):
    def test_all_fields_and_raw_source_values(self):
        r = make_packet(*fixture())
        self.assertEqual(r["total_field_rows"], 1958)
        self.assertEqual(r["unique_cases"], 1403)
        self.assertEqual(r["human_field_approvals"], 0)
        self.assertTrue(all(not f["write_authorized"] and not f["approved"] for f in r["fields"]))
        self.assertEqual(r["counts"]["HISTORICAL_BATCH4_CLEANUP_REVIEW"], 764)

    def test_rejects_mutated_raw_source(self):
        f = fixture()
        f[0]["db.ktra"][0]["Đ. giá"] = "X"
        with self.assertRaisesRegex(ValueError, "GRADE_EVIDENCE_DRIFT"):
            make_packet(*f)

    def test_rejects_mutated_old_outcome(self):
        f = fixture()
        f[2]["records"][0]["expected_old_outcome"] = "Đạt"
        with self.assertRaisesRegex(ValueError, "GRADE_EVIDENCE_DRIFT"):
            make_packet(*f)

    def test_rejects_changed_owner(self):
        f = fixture()
        f[1]["fields"][0]["owner_id"] = "unexpected"
        with self.assertRaisesRegex(ValueError, "GRADE_EVIDENCE_DRIFT|ASSESSMENT_EVIDENCE_DRIFT"):
            make_packet(*f)

    def test_rejects_changed_assessment(self):
        f = fixture()
        f[3]["records"][0]["assessment_proposed_value"] = "Không đạt"
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_EVIDENCE_DRIFT"):
            make_packet(*f)

    def test_rejects_forged_review_approval(self):
        f = fixture()
        f[1]["fields"][0]["reviewer_decision"] = "APPROVED"
        with self.assertRaisesRegex(ValueError, "REVIEW_DENY_ALL"):
            make_packet(*f)

    def test_rejects_wrong_field_category(self):
        f = fixture()
        f[1]["fields"][0]["review_category"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "GRADE_KIND_DRIFT|ASSESSMENT_KIND_DRIFT"):
            make_packet(*f)

    def test_keeps_source_text_without_interpreting_as_approval(self):
        f = fixture()
        r = make_packet(*f)
        assessment_rows = [x for x in r["fields"] if x["field"] == "CaseAssessment.assessment_result"]
        self.assertEqual(len(assessment_rows), 764)
        self.assertTrue(all(x["current_value_at_evidence_snapshot"] is None for x in assessment_rows))
        self.assertTrue(all(x["review_decision"] is None for x in r["fields"]))


if __name__ == "__main__":
    unittest.main()
