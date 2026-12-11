"""V199 all-555 hold and strict grade morphology tests."""
import unittest
from tools.qualify_legacy_semantic_risk_v199 import (
    classify,evidence_bucket,gate
)

def packet():
    grades=(["A"]*53+["B"]*302+["C"]*173
        +["Kh. Đạt"]*19+["Khắc phục"]*2
        +["khắc phục"]*4+["Báo cáo khắc phục"]
        +["Nguyễn Đức Toàn"])
    rows=[]
    for i,grade in enumerate(grades,1):
        ver=3 if i in (50,555) else 2
        rows.append({
          "legacy_id":i,"case_id":str(i),"outcome_id":str(i),
          "outcome_version":ver,"current_outcome":"Đạt",
          "legacy_grade_raw":grade,
          "legacy_grade_normalized":grade,
          "legacy_assessment_raw":"Đạt","legacy_final_raw":None,
          "historical_code_bug_matches":True,
          "historical_import_execution_proven":False,
          "semantic_owner_approved":False,"update_approved":False,
          "decision":("HOLD_EXTRA_ROW_VERSION_PROVENANCE" if ver==3
              else "HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE")})
    return {"schema":"gxp-v198-semantic-evidence-matrix/read-only/v1",
      "v197_sha256":"6548c3d4a220466235cd11dbe62d74e84059504ea360b722d8aff6a2aceb701e",
      "protected_cohort":555,"separate_complex_held":6,
      "write_approved_count":0,"database_writes":0,
      "semantic_adjudication_required":True,
      "runtime_import_execution_receipt_found":False,
      "protected_rows":rows}

class V199Tests(unittest.TestCase):
    def test_complete_555_evidence(self):
        r=classify(packet())
        self.assertEqual(r["strict_grade_morphology_only"],528)
        self.assertEqual(r["non_grade_needs_business_review"],27)
        self.assertEqual(r["all_conflicts_held"],555)
        self.assertEqual(r["additional_complex_held"],6)
        self.assertEqual(r["write_authorizations"],0)
        self.assertTrue(all(not x["update_approved"] for x in r["private_all_rows"]))
    def test_name_is_not_grade(self):
        self.assertEqual(evidence_bucket("Nguyễn Đức Toàn")[0],
                         "NON_GRADE_UNSTRUCTURED")
    def test_non_grade_remediation(self):
        for raw in ("Khắc phục","khắc phục","Báo cáo khắc phục"):
            self.assertEqual(evidence_bucket(raw)[0],"NON_GRADE_REMEDIATION")
    def test_kh_dat_is_not_grade(self):
        self.assertEqual(evidence_bucket("Kh. Đạt")[0],"NON_GRADE_KH_DAT")
    def test_grade_letters_are_strict(self):
        for raw in ("A","B","C","D"):
            self.assertEqual(evidence_bucket(raw),("STANDALONE_GRADE",raw))
    def test_grade_with_comment_is_not_strict(self):
        self.assertEqual(evidence_bucket("A - đạt")[0],"NON_GRADE_UNSTRUCTURED")
    def test_grade_number_normalization(self):
        self.assertEqual(evidence_bucket("1"),("STANDALONE_GRADE","A"))
    def test_reject_duplicate_case(self):
        p=packet();p["protected_rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V199_DUPLICATE_ROW"):
            classify(p)
    def test_reject_owner_write_approval(self):
        p=packet();p["protected_rows"][0]["update_approved"]=True
        with self.assertRaisesRegex(RuntimeError,"V199_WRITE_FENCE"):
            classify(p)
    def test_reject_version_drift(self):
        p=packet();p["protected_rows"][0]["outcome_version"]=4
        with self.assertRaisesRegex(RuntimeError,"V199_ROW_VERSION"):
            classify(p)
    def test_reject_hold_reason_drift(self):
        p=packet();p["protected_rows"][0]["decision"]="HOLD_EXTRA_ROW_VERSION_PROVENANCE"
        with self.assertRaisesRegex(RuntimeError,"V199_HOLD_REASON"):
            classify(p)
    def test_reject_grade_raw_normalization_drift(self):
        p=packet();p["protected_rows"][0]["legacy_grade_normalized"]="B"
        with self.assertRaisesRegex(RuntimeError,"V199_NORMALIZATION_DRIFT"):
            classify(p)
    def test_reject_source_group_drift(self):
        p=packet();p["protected_rows"][0]["legacy_grade_raw"]="Khắc phục"
        p["protected_rows"][0]["legacy_grade_normalized"]="Khắc phục"
        with self.assertRaisesRegex(RuntimeError,"V199_BUCKET_COUNTS"):
            classify(p)
    def test_reject_pretend_receipt(self):
        p=packet();p["runtime_import_execution_receipt_found"]=True
        with self.assertRaisesRegex(RuntimeError,"V199_V198_CONTRACT"):
            classify(p)
    def test_reject_business_adjudication(self):
        p=packet();p["semantic_adjudication_required"]=False
        with self.assertRaisesRegex(RuntimeError,"V199_V198_CONTRACT"):
            classify(p)
    def test_reject_empty_grade(self):
        with self.assertRaisesRegex(RuntimeError,"V199_SOURCE_GRADE_EMPTY"):
            evidence_bucket(" ")
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V199_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
