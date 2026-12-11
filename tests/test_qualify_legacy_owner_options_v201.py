"""V201 two owner choices, no silent migration or authorization."""
import unittest
from tools.qualify_legacy_owner_options_v201 import make_options,require

def fixtures():
    aa=[{"legacy_id":i,"case_id":str(i),"source_ket_qua":"Đạt",
         "write_approved":False,"revert_approved":False,
         "source_owner_disputed":True} for i in range(1,765)]
    oo=[]
    for i in range(1,556):
        oo.append({"legacy_id":i,"case_id":str(i),
           "source_assessment_raw":"Đạt","current_outcome":"Đạt",
           "source_grade_raw":"A","source_final_raw":None,
           "bucket":"STANDALONE_GRADE",
           "outcome_version":3 if i in (10,555) else 2,
           "update_approved":False,"semantic_mapping_adjudicated":False,
           "historical_import_executed_proven":False})
    v200={"schema":"gxp-v200-owner-semantic-contract-conflict/read-only/v1",
         "v199_sha256":"fbe20f0aab02cf5b7112fbfaf6c05482623f26bbbb87595551a3afcce80cd25d",
         "v186_assessment_rows":764,
         "assessment_also_in_protected_outcome":555,
         "assessment_without_protected_outcome":209,
         "owner_adjudication_needed_for_assessment":764,
         "semantic_mapping_conflict":True,
         "no_overwrite_or_revert_authorized":True,
         "write_authorizations":0,"database_writes":0,
         "historic_design_evidence":{"status":"DESIGN_ONLY",
           "design_ket_qua_owner":"InspectionOutcome.outcome_result",
           "not_runtime_proof":True},
         "private_assessment_rows":aa}
    v199={"schema":"gxp-v199-outcome-semantic-risk-triage/read-only/v1",
         "strict_grade_morphology_only":528,
         "non_grade_needs_business_review":27,"all_conflicts_held":555,
         "additional_complex_held":6,"extra_version_3_cases":2,
         "version_3_intersection_with_non_grade":1,
         "write_authorizations":0,"database_writes":0,
         "private_all_rows":oo}
    return v200,v199

class V201Tests(unittest.TestCase):
    def test_complete_owner_options(self):
        r=make_options(*fixtures())
        self.assertEqual(len(r["private_case_matrix"]),764)
        self.assertEqual(len(r["mapping_options"]),2)
        self.assertEqual(r["write_authorizations"],0)
        self.assertEqual(r["rollback_authorizations"],0)
        self.assertTrue(all(not x["write_approved"]
                            for x in r["private_case_matrix"]))
        self.assertTrue(all(not o["approved"] for o in r["mapping_options"]))
    def test_assessment_owner_approval_cannot_be_silent(self):
        a,b=fixtures();a["private_assessment_rows"][0]["write_approved"]=True
        with self.assertRaisesRegex(RuntimeError,"V201_ASSESSMENT_HOLD"):
            make_options(a,b)
    def test_no_outcome_owner_upgrade(self):
        a,b=fixtures();b["private_all_rows"][0]["update_approved"]=True
        with self.assertRaisesRegex(RuntimeError,"V201_OUTCOME_HOLD"):
            make_options(a,b)
    def test_duplicate_assessment_blocked(self):
        a,b=fixtures();a["private_assessment_rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V201_ASSESSMENT_HOLD"):
            make_options(a,b)
    def test_duplicate_outcome_blocked(self):
        a,b=fixtures();b["private_all_rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V201_OUTCOME_HOLD"):
            make_options(a,b)
    def test_source_join_mismatch(self):
        a,b=fixtures();b["private_all_rows"][0]["source_assessment_raw"]="Khác"
        with self.assertRaisesRegex(RuntimeError,"V201_SOURCE_JOIN"):
            make_options(a,b)
    def test_wrong_case_mapping(self):
        a,b=fixtures();b["private_all_rows"][0]["case_id"]="wrong"
        with self.assertRaisesRegex(RuntimeError,"V201_SOURCE_JOIN"):
            make_options(a,b)
    def test_wrong_version_overlap_contract(self):
        a,b=fixtures();b["version_3_intersection_with_non_grade"]=0
        with self.assertRaisesRegex(RuntimeError,"V201_VERSION_EXCEPTION_INTERSECTION"):
            make_options(a,b)
    def test_no_approval_from_design_only(self):
        a,b=fixtures();a["historic_design_evidence"]["status"]="APPROVED"
        with self.assertRaisesRegex(RuntimeError,"V201_DESIGN_ONLY"):
            make_options(a,b)
    def test_failed_v200_evidence(self):
        a,b=fixtures();a["write_authorizations"]=1
        with self.assertRaisesRegex(RuntimeError,"V201_V200_CONTRACT"):
            make_options(a,b)
    def test_failed_v199_evidence(self):
        a,b=fixtures();b["write_authorizations"]=1
        with self.assertRaisesRegex(RuntimeError,"V201_V199_CONTRACT"):
            make_options(a,b)
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V201_TEST"):
            require(False,"TEST")

if __name__=="__main__":
    unittest.main()
