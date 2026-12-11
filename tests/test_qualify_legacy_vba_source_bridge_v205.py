"""V205 independent source join; no mapping approval from VBA or JSON key order."""
import unittest
from tools.qualify_legacy_vba_source_bridge_v205 import qualify,source_index,gate

def fixtures():
    rows=[{"ID":str(i),"Kết quả":"Đạt","Đ. giá":"A",
      "ĐÁNH GIÁ CUỐI":"-"} for i in range(1,1534)]
    population=[{
      "legacy_id":i,"case_id":str(i),
      "has_protected_outcome":i<=555,
      "assessment_value":"Đạt",
      "source_grade_raw":"A" if i<=555 else None,
      "source_final_raw":"-" if i<=555 else None,
      "write_approved":False,"assessment_owner_approved":False,
      "outcome_owner_approved":False
      } for i in range(1,765)]
    doc={"schema":"gxp-v201-owner-adjudication-options/offline-no-write/v1",
      "v200_sha256":"7be0c67e2304b4d097970f05a5852998f880c8a9284eabc0cdad091c8842f8d6",
      "v186_assessment_restored":764,
      "v186_overlap_with_outcome_conflicts":555,
      "v186_assessment_only":209,
      "protected_outcome_conflicts":555,
      "protected_outcome_complex":6,
      "write_authorizations":0,"database_writes":0,
      "rollback_authorizations":0,
      "source_evidence_conflict_status":"NOT_ADJUDICATED",
      "private_case_matrix":population}
    return {"db.ktra":rows},doc

class V205Tests(unittest.TestCase):
    def test_full_join_no_write(self):
        p,d=fixtures();r=qualify(p,d)
        self.assertEqual(r["source_valid_id_rows"],1533)
        self.assertEqual(r["v201_assessment_rows_verified"],764)
        self.assertEqual(r["v201_overlapping_held_outcome_rows_verified"],555)
        self.assertEqual(r["v201_assessment_only_rows_verified"],209)
        self.assertEqual(r["database_writes"],0)
        self.assertFalse(r["business_owner_approval"])
    def test_json_column_order_not_excel_proof(self):
        p,d=fixtures();r=qualify(p,d)
        self.assertFalse(r["snapshot_json_key_order_matches_vba_columns"])
        self.assertTrue(r["json_key_order_is_not_excel_provenance"])
    def test_readonly_missing_source(self):
        p,d=fixtures();p["db.ktra"][0].pop("Đ. giá")
        with self.assertRaisesRegex(RuntimeError,"V205_SOURCE_FIELD_MISSING"):
            qualify(p,d)
    def test_duplicate_source_key(self):
        p,d=fixtures();p["db.ktra"][1]["ID"]="1"
        with self.assertRaisesRegex(RuntimeError,"V205_ROW_ID"):
            qualify(p,d)
    def test_source_population_drift(self):
        p,d=fixtures();p["db.ktra"].pop()
        with self.assertRaisesRegex(RuntimeError,"V205_SOURCE_POPULATION"):
            qualify(p,d)
    def test_assessment_drift(self):
        p,d=fixtures();d["private_case_matrix"][0]["assessment_value"]="Sai"
        with self.assertRaisesRegex(RuntimeError,"V205_ASSESSMENT_VALUE_DRIFT"):
            qualify(p,d)
    def test_outcome_source_grade_drift(self):
        p,d=fixtures();d["private_case_matrix"][0]["source_grade_raw"]="B"
        with self.assertRaisesRegex(RuntimeError,"V205_OUTCOME_FIELD_DRIFT"):
            qualify(p,d)
    def test_outcome_source_final_drift(self):
        p,d=fixtures();d["private_case_matrix"][0]["source_final_raw"]="A"
        with self.assertRaisesRegex(RuntimeError,"V205_OUTCOME_FIELD_DRIFT"):
            qualify(p,d)
    def test_block_owner_approval(self):
        p,d=fixtures();d["private_case_matrix"][0]["outcome_owner_approved"]=True
        with self.assertRaisesRegex(RuntimeError,"V205_OWNER_HOLD"):
            qualify(p,d)
    def test_block_field_write(self):
        p,d=fixtures();d["private_case_matrix"][0]["write_approved"]=True
        with self.assertRaisesRegex(RuntimeError,"V205_OWNER_HOLD"):
            qualify(p,d)
    def test_block_v201_write(self):
        p,d=fixtures();d["write_authorizations"]=1
        with self.assertRaisesRegex(RuntimeError,"V205_V201_CONTRACT"):
            qualify(p,d)
    def test_block_v201_approval_state(self):
        p,d=fixtures();d["source_evidence_conflict_status"]="APPROVED"
        with self.assertRaisesRegex(RuntimeError,"V205_V201_CONTRACT"):
            qualify(p,d)
    def test_example_1455_guard(self):
        p,d=fixtures();p["db.ktra"][1454]["Đ. giá"]="B"
        with self.assertRaisesRegex(RuntimeError,"V205_SOURCE_1455_EXAMPLE"):
            qualify(p,d)
    def test_duplicate_private_case(self):
        p,d=fixtures();d["private_case_matrix"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V205_JOIN_ID"):
            qualify(p,d)
    def test_missing_case_id(self):
        p,d=fixtures();d["private_case_matrix"][0]["case_id"]=""
        with self.assertRaisesRegex(RuntimeError,"V205_CASE_ID"):
            qualify(p,d)
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V205_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
