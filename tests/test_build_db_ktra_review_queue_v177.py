"""V177 reviewer-queue contracts; stdlib unittest, no PostgreSQL."""
from __future__ import annotations
import unittest
from test_qualify_db_ktra_live_v175 import fixture
from tools.build_db_ktra_review_queue_v177 import prepare_queue


def data():
    live, source, baseline, grade, assessment, joint = fixture()
    evidence = {
        "schema": "gxp-v175-live-two-owner-revalidation/read-only/v1",
        "database": "gxp_legacy_rehearsal",
        "revision": "20261125_0034",
        "live_case_count": 1496,
        "review_fields": 1958,
        "unique_review_cases": 1403,
        "revalidated_in_readonly_snapshot": True,
        "human_field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }
    return [source, grade, assessment, baseline, joint, evidence]


class V177QueueTests(unittest.TestCase):
    def test_queue_covers_all_fields_cases_and_unmapped(self):
        r = prepare_queue(*data())
        self.assertEqual((r["field_review_rows"], r["unique_review_cases"], r["unmapped_source_case_count"]),
                         (1958, 1403, 37))
        self.assertEqual(len(r["fields"]), 1958)
        self.assertEqual(len(r["cases"]), 1403)
        self.assertEqual(len(r["unmapped_source_legacy_ids"]), 37)
        self.assertEqual(r["counts"]["CASE_BOTH_OWNERS"], 555)
        self.assertEqual(r["counts"]["CASE_OUTCOME_ONLY"], 639)
        self.assertEqual(r["counts"]["CASE_ASSESSMENT_ONLY"], 209)
        self.assertEqual(r["counts"]["HISTORICAL_BATCH4_CLEANUP_REVIEW"], 764)
        self.assertTrue(all(x["reviewer_decision"] is None and x["write_authorized"] is False for x in r["fields"]))
        self.assertEqual(r["field_approvals"], 0)

    def test_rejects_nonvalidated_live_evidence(self):
        f = data()
        f[-1]["revalidated_in_readonly_snapshot"] = False
        with self.assertRaisesRegex(ValueError, "LIVE_REPORT_GATE"):
            prepare_queue(*f)

    def test_rejects_forged_approval(self):
        f = data()
        f[-1]["human_field_approvals"] = 1
        with self.assertRaisesRegex(ValueError, "LIVE_REPORT_GATE"):
            prepare_queue(*f)

    def test_rejects_wrong_baseline_revision(self):
        f = data()
        f[3]["revision"] = "wrong"
        with self.assertRaisesRegex(ValueError, "BASELINE_GATE"):
            prepare_queue(*f)

    def test_rejects_owner_swap(self):
        f = data()
        f[3]["records"][0]["outcome_id"] = "wrong"
        with self.assertRaisesRegex(ValueError, "OUTCOME_BASELINE_LINK"):
            prepare_queue(*f)

    def test_rejects_assessment_owner_swap(self):
        f = data()
        f[3]["records"][1194]["assessment_id"] = "wrong"
        with self.assertRaisesRegex(ValueError, "ASSESSMENT_BASELINE_LINK"):
            prepare_queue(*f)

    def test_rejects_wrong_combined_evidence(self):
        f = data()
        f[4]["field_approvals"] = 1
        with self.assertRaisesRegex(ValueError, "V174_DRIFT"):
            prepare_queue(*f)

    def test_rejects_missing_baseline_id(self):
        f = data()
        f[3]["records"].pop()
        with self.assertRaisesRegex(ValueError, "BASELINE_COUNT"):
            prepare_queue(*f)

    def test_review_decisions_are_unset_and_not_executable(self):
        r = prepare_queue(*data())
        self.assertFalse(r["historical_writes_authorized"])
        self.assertFalse(r["rollback_qualified"])
        self.assertFalse(r["original_import_provenance_verified"])
        self.assertFalse(r["current_database_revalidated_in_this_run"])
        self.assertTrue(all(x["approval_reference"] is None for x in r["cases"]))


if __name__ == "__main__":
    unittest.main()
