"""V200 owner semantics collision is independent of value correctness."""
import unittest
from tools.qualify_legacy_semantic_owner_conflict_v200 import compare,gate

def fixtures():
    source={"db.ktra":[{"ID":i,"Kết quả":"Đạt","Đ. giá":"B"}
             for i in range(1,1534)]}
    a=[{"legacy_id":i,"case_id":str(i),"assessment_id":str(i),
        "source_value":"Đạt"} for i in range(1,765)]
    b=[{"legacy_id":i,"source_assessment_raw":"Đạt",
        "source_grade_raw":"B","update_approved":False}
        for i in range(1,556)]
    v185={"schema":"v185-assessment-recovery-preflight-v1",
         "source_sha256":
         "b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296",
         "apply_qualified":False,"database_writes":0,
         "counts":{"ASSESSMENT_NULL":764},"candidates":a}
    v199={"schema":"gxp-v199-outcome-semantic-risk-triage/read-only/v1",
      "v198_sha256":
        "6936eb411ad94329b3815ee69d3b35376d1786aae8d30a1ac78089b44660736e",
      "strict_grade_morphology_only":528,
      "non_grade_needs_business_review":27,"all_conflicts_held":555,
      "additional_complex_held":6,"write_authorizations":0,
      "database_writes":0,"private_all_rows":b}
    design={"status":"DESIGN_ONLY",
        "design_ket_qua_owner":"InspectionOutcome.outcome_result",
        "not_runtime_proof":True}
    return source,v185,v199,design

class V200Tests(unittest.TestCase):
    def test_exact_overlap(self):
        d=compare(*fixtures())
        self.assertEqual(d["assessment_also_in_protected_outcome"],555)
        self.assertEqual(d["assessment_without_protected_outcome"],209)
        self.assertEqual(d["write_authorizations"],0)
        self.assertTrue(d["no_overwrite_or_revert_authorized"])
    def test_reject_wrong_design(self):
        f=list(fixtures());f[3]["status"]="RUNTIME_APPROVED"
        with self.assertRaisesRegex(RuntimeError,"V200_DESIGN_GATE"):
            compare(*f)
    def test_assessment_source_drift(self):
        f=list(fixtures());f[1]["candidates"][0]["source_value"]="B"
        with self.assertRaisesRegex(RuntimeError,"V200_ASSESSMENT_SOURCE_DRIFT"):
            compare(*f)
    def test_outcome_source_drift(self):
        f=list(fixtures());f[2]["private_all_rows"][0]["source_grade_raw"]="A"
        with self.assertRaisesRegex(RuntimeError,"V200_OUTCOME_SOURCE_DRIFT"):
            compare(*f)
    def test_outcome_apply_approval_rejected(self):
        f=list(fixtures());f[2]["private_all_rows"][0]["update_approved"]=True
        with self.assertRaisesRegex(RuntimeError,"V200_OUTCOME_SOURCE_DRIFT"):
            compare(*f)
    def test_duplicate_assessment_rejected(self):
        f=list(fixtures());f[1]["candidates"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V200_ASSESSMENT_ID"):
            compare(*f)
    def test_duplicate_outcome_rejected(self):
        f=list(fixtures());f[2]["private_all_rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V200_OUTCOME_ID"):
            compare(*f)
    def test_missing_overlap_fails(self):
        f=list(fixtures());f[2]["private_all_rows"][0]["legacy_id"]=765
        with self.assertRaisesRegex(RuntimeError,"V200_OVERLAP_EXPECTATION"):
            compare(*f)
    def test_no_approval_with_wrong_v199(self):
        f=list(fixtures());f[2]["write_authorizations"]=1
        with self.assertRaisesRegex(RuntimeError,"V200_V199_CONTRACT"):
            compare(*f)
    def test_source_count_fence(self):
        f=list(fixtures());f[0]["db.ktra"].pop()
        with self.assertRaisesRegex(RuntimeError,"V200_SOURCE_COUNT"):
            compare(*f)
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V200_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
