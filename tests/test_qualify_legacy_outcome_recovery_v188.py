"""Synthetic fail-closed coverage for V188 recovery preflight."""
import unittest
from tools.qualify_legacy_outcome_recovery_v188 import classify, require, CANDIDATE_COUNTS, HOLD_COUNTS
from tools.audit_legacy_post_recovery_v187 import shape

class V188Tests(unittest.TestCase):
    def test_expected_cohorts(self):
        self.assertEqual(sum(CANDIDATE_COUNTS.values()),633)
        self.assertEqual(sum(HOLD_COUNTS.values()),561)
        self.assertEqual(sum(CANDIDATE_COUNTS.values())+sum(HOLD_COUNTS.values()),1194)
    def test_preserve_result_text(self):
        self.assertEqual(shape("Đạt"),"DAT")
        self.assertEqual(shape("Kh. Đạt"),"KH_DAT")
    def test_unknown_cannot_auto_recover(self):
        self.assertEqual(shape("Freeform statement"),"OTHER")
        self.assertNotIn(("OUTCOME_NULL_REVIEW","OTHER"),CANDIDATE_COUNTS)
    def test_conditional_held(self):
        self.assertEqual(shape("Kh. Đạt (Chờ báo cáo khắc phục)"),"CONDITIONAL")
        self.assertIn(("OUTCOME_DASH_REVIEW","CONDITIONAL"),HOLD_COUNTS)
    def test_remediation_held(self):
        self.assertEqual(shape("Khắc phục (Mức độ 2)"),"REMEDIATION")
        self.assertIn(("OUTCOME_NULL_REVIEW","REMEDIATION"),HOLD_COUNTS)
    def test_existing_grade_conflict_held(self):
        self.assertIn(("OUTCOME_CONFLICT_REVIEW","GRADE"),HOLD_COUNTS)
        self.assertNotIn(("OUTCOME_CONFLICT_REVIEW","GRADE"),CANDIDATE_COUNTS)
    def test_reject_empty_v187(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_V187_SCHEMA"):
            classify({},{"db.ktra":[]})
    def test_reject_incomplete_v187(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_V187_INTEGRITY"):
            classify({"schema":"gxp-v187-post-v186/read-only/v1"}, {"db.ktra":[]})
    def test_reject_non_mapping_v187(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_V187_SCHEMA"):
            classify(None,{"db.ktra":[]})
    def test_reject_boolean_integrity_fields(self):
        doc={"schema":"gxp-v187-post-v186/read-only/v1",
             "assessment_verified":True,"audit_verified":764,
             "database_writes":0,"v186_request_id":"v186-0ecc526d2e86429690882009d085c086"}
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_V187_INTEGRITY"):
            classify(doc,{"db.ktra":[]})
    def test_reject_missing_source_rows(self):
        doc={"schema":"gxp-v187-post-v186/read-only/v1",
             "assessment_verified":764,"audit_verified":764,
             "database_writes":0,"v186_request_id":"v186-0ecc526d2e86429690882009d085c086"}
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_SOURCE_SCHEMA"):
            classify(doc,{})
    def test_reject_malformed_source_row(self):
        doc={"schema":"gxp-v187-post-v186/read-only/v1",
             "assessment_verified":764,"audit_verified":764,
             "database_writes":0,"v186_request_id":"v186-0ecc526d2e86429690882009d085c086"}
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_SOURCE_ROW"):
            classify(doc,{"db.ktra":[None]})
    def test_require_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V188_EXAMPLE"):
            require(False,"EXAMPLE")

if __name__=="__main__": unittest.main()
