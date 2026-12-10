"""V189 isolated no-database recovery contract tests."""
import copy
import unittest
from tools.apply_legacy_outcome_v189 import check_packet, check_post, UPDATE_SQL

def packet():
    rows=[]
    for k in range(633):
        rows.append({"legacy_id":k+1,"case_id":str(k),"outcome_id":"o"+str(k),
            "outcome_version":2,"old_value":None if k%2 else "-",
            "new_value":"A","source_literal":"1","source_category":"GRADE"})
    return {"schema":"gxp-v188-outcome-evidence-preflight/no-write/v1",
        "source_sha256":"b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296",
        "v185_manifest_sha256":"b448ca0097e2a1dd7ce2017f614769836a3a2a4978140d1f10baf6e45e0f9114",
        "v186_request_id":"v186-0ecc526d2e86429690882009d085c086",
        "v187_verified_assessment":764,"v187_verified_audit":764,
        "database_writes":0,"write_authorized":False,
        "restore_drill_qualified":False,"eligible_by_evidence":633,
        "held_for_review":561,"candidate_rows":rows,"hold_rows":[{}]*561}

class V189Tests(unittest.TestCase):
    def test_sql_old_value_is_typed_and_null_safe(self):
        self.assertIn("outcome_result IS NOT DISTINCT FROM CAST(:old_value AS text)", UPDATE_SQL)
        self.assertNotIn(":old_value IS NULL", UPDATE_SQL)
    def test_sql_guard_keeps_version_and_identity(self):
        self.assertIn("row_version=:old_version", UPDATE_SQL)
        self.assertIn("id=CAST(:outcome_id AS uuid)", UPDATE_SQL)
        self.assertIn("case_id=CAST(:case_id AS uuid)", UPDATE_SQL)
    def test_valid_packet(self):
        self.assertEqual(len(check_packet(packet())),633)
    def test_duplicate_key_rejected(self):
        p=packet()
        p["candidate_rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V189_ROW_ID"):
            check_packet(p)
    def test_protected_conflict_cannot_enter(self):
        p=packet()
        p["candidate_rows"][0]["old_value"]="B"
        with self.assertRaisesRegex(RuntimeError,"V189_ROW_OLD"):
            check_packet(p)
    def test_text_not_coerced(self):
        p=packet()
        p["candidate_rows"][0].update(
            {"source_category":"DAT","source_literal":"Đạt","new_value":"A"})
        with self.assertRaisesRegex(RuntimeError,"V189_TEXT"):
            check_packet(p)
    def test_grade_must_be_known(self):
        p=packet()
        p["candidate_rows"][0]["new_value"]="X"
        with self.assertRaisesRegex(RuntimeError,"V189_GRADE"):
            check_packet(p)
    def test_authorized_flag_false(self):
        p=packet()
        p["write_authorized"]=True
        with self.assertRaisesRegex(RuntimeError,"V189_PACKET_GATES"):
            check_packet(p)
    def test_malformed_packet(self):
        with self.assertRaisesRegex(RuntimeError,"V189_SCHEMA"):
            check_packet({})
    def test_version_type_bool_rejected(self):
        p=packet()
        p["candidate_rows"][0]["outcome_version"]=True
        with self.assertRaisesRegex(RuntimeError,"V189_ROW_VERSION"):
            check_packet(p)
    def test_source_digest_rejected(self):
        p=packet()
        p["source_sha256"]="bad"
        with self.assertRaisesRegex(RuntimeError,"V189_SOURCE_PROVENANCE"):
            check_packet(p)
    def test_wrong_candidate_count(self):
        p=packet()
        p["eligible_by_evidence"]=632
        with self.assertRaisesRegex(RuntimeError,"V189_COUNTS"):
            check_packet(p)

if __name__=="__main__": unittest.main()
