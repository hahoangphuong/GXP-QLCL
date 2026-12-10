"""V187 fail-closed synthetic tests; no database connections."""
import unittest
from tools.audit_legacy_post_recovery_v187 import audit, shape

class V187Tests(unittest.TestCase):
    def test_grade_tokens(self):
        for s in ("A","b","C","D","1","2","3","4"):
            self.assertEqual(shape(s),"GRADE")
    def test_result_not_grade(self):
        self.assertEqual(shape("Đạt"),"DAT")
        self.assertEqual(shape("Kh. Đạt"),"KH_DAT")
        self.assertEqual(shape("Kh. Đạt (Chờ báo cáo khắc phục)"),"CONDITIONAL")
    def test_capa_not_grade(self):
        self.assertEqual(shape("Khắc phục (Mức độ 2)"),"REMEDIATION")
    def test_unrecognized_stays_other(self):
        self.assertEqual(shape("unknown literal"),"OTHER")
    def test_empty_source_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V187_SOURCE_COUNT"):
            audit({"db.ktra":[]},{},[],[])
    def test_duplicate_source_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V187_SOURCE_DUPLICATE"):
            audit({"db.ktra":[{"ID":"1"},{"ID":"1"}]},{},[],[])

if __name__=="__main__": unittest.main()
