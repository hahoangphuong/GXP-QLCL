"""V176 source-policy regression tests: inspect only, never call Batch 4."""
from __future__ import annotations
from pathlib import Path
import unittest
from tools.qualify_db_ktra_source_policy_v176 import qualification_contract

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    "backend/app/domain/phase2_import.py",
    "tools/plan_db_ktra_reconciliation.py",
    "tools/apply_db_ktra_reconciliation.py",
    "tools/qualify_db_ktra_live_v175.py",
]

def source_tuple():
    return tuple((ROOT / name).read_text(encoding="utf-8") for name in FILES)

class V176PolicyTests(unittest.TestCase):
    def test_actual_source_contract_and_unsafe_historical_apply(self):
        report = qualification_contract(*source_tuple())
        self.assertTrue(report["legacy_reconciliation_policy_conflict"])
        self.assertFalse(report["legacy_batch4_apply_safe_for_recovery"])
        self.assertEqual(report["field_approvals"], 0)
        self.assertEqual(report["database_writes"], 0)

    def test_rejects_removed_assessment_alias(self):
        docs = list(source_tuple())
        docs[0] = docs[0].replace('"assessment_result": {"K', '"broken_result": {"K')
        # Must actually mutate the code, otherwise this test is invalid.
        self.assertNotEqual(docs[0], source_tuple()[0])
        with self.assertRaisesRegex(ValueError, "ALIAS_ASSESSMENT_RESULT"):
            qualification_contract(*docs)

    def test_rejects_removed_grade_alias(self):
        docs = list(source_tuple())
        docs[0] = docs[0].replace('"outcome_result": {"Đ. giá"}', '"outcome_result": {"Kết quả"}')
        self.assertNotEqual(docs[0], source_tuple()[0])
        with self.assertRaisesRegex(ValueError, "ALIAS_OUTCOME_RESULT"):
            qualification_contract(*docs)

    def test_rejects_removed_assessment_import_getter(self):
        docs = list(source_tuple())
        docs[0] = docs[0].replace('row.get("assessment_result")', 'row.get("wrong_owner")')
        self.assertNotEqual(docs[0], source_tuple()[0])
        with self.assertRaisesRegex(ValueError, "OWNER_IMPORT_ASSESSMENT_RESULT"):
            qualification_contract(*docs)

    def test_rejects_changed_historical_policy_provenance(self):
        docs = list(source_tuple())
        docs[1] = docs[1].replace(
            "Kết quả maps only to InspectionOutcome.outcome_result",
            "HISTORY_CHANGED",
        )
        with self.assertRaisesRegex(ValueError, "HISTORICAL_POLICY_EVIDENCE"):
            qualification_contract(*docs)

    def test_rejects_removed_read_only_transaction(self):
        docs = list(source_tuple())
        docs[3] = docs[3].replace("REPEATABLE READ READ ONLY", "READ COMMITTED")
        with self.assertRaisesRegex(ValueError, "READ_ONLY_SOURCE_POLICY"):
            qualification_contract(*docs)

    def test_rejects_obvious_dml_in_live_script(self):
        docs = list(source_tuple())
        docs[3] += "\n# UPDATE inspection_outcome SET outcome_result = 'X'\n"
        with self.assertRaisesRegex(ValueError, "READ_ONLY_SOURCE_POLICY"):
            qualification_contract(*docs)

if __name__ == "__main__":
    unittest.main()
