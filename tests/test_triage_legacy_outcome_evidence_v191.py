"""V191 focused no-DB history parser tests and fail-closed controls."""
import unittest
from tools.triage_legacy_outcome_evidence_v191 import (
    audit_field_change, json_field, gate, evidence
)

class V191Tests(unittest.TestCase):
    def test_outcome_field_explicit(self):
        self.assertTrue(audit_field_change(
            {"changed_fields_json":'["outcome_result"]'}))
    def test_other_field_is_not_outcome_provenance(self):
        self.assertFalse(audit_field_change(
            {"changed_fields_json":'["assessment_result"]'}))
    def test_malformed_json_does_not_attest(self):
        self.assertFalse(audit_field_change(
            {"changed_fields_json":"not json"}))
        self.assertEqual(json_field(
            {"new_values_json":"not json"},"new_values_json","outcome_result"),
            (False,None))
    def test_explicit_null_is_distinguishable(self):
        self.assertEqual(json_field(
            {"old_values_json":'{"outcome_result":null}'},
            "old_values_json","outcome_result"),(True,None))
    def test_missing_field_not_attested(self):
        self.assertEqual(json_field(
            {"old_values_json":'{"final_evaluation":"Đạt"}'},
            "old_values_json","outcome_result"),(False,None))
    def test_dict_changed_fields(self):
        self.assertTrue(audit_field_change(
            {"changed_fields_json":'{"outcome_result":true}'}))
    def test_unexpected_shape_not_attested(self):
        self.assertFalse(audit_field_change(
            {"changed_fields_json":'"outcome_result"'}))
    def test_wrong_v190_blocked(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V191_V190"):
            evidence({"db.ktra":[]},{},{},{},{},[],[],[],[])
    def test_gate(self):
        with self.assertRaisesRegex(RuntimeError,"BLOCKED=V191_EXAMPLE"):
            gate(False,"EXAMPLE")

if __name__=="__main__":
    unittest.main()
