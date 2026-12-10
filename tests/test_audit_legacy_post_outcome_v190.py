"""V190 no-database negative contract tests."""
import unittest
from tools.audit_legacy_post_outcome_v190 import inspect, gate

class V190Tests(unittest.TestCase):
    def test_no_v185_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V190_V185"):
            inspect({"db.ktra":[]},{},{},{},[],[],[])
    def test_no_v187_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V190_V187"):
            inspect({"db.ktra":[]},{"candidates":[{}]*764},{},{},[],[],[])
    def test_no_v188_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V190_V188"):
            inspect({"db.ktra":[]},{"candidates":[{}]*764},
                {"schema":"gxp-v187-post-v186/read-only/v1",
                 "assessment_verified":764,"audit_verified":764,
                 "database_writes":0},{},[],[],[])
    def test_simple_gate_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V190_NEGATIVE"):
            gate(False,"NEGATIVE")
    def test_deny_success_without_database(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V190_V185"):
            inspect({},{"candidates":[]},{},{},[],[],[])

if __name__=="__main__":
    unittest.main()
