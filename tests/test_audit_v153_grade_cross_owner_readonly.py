import copy
import unittest
from tools.audit_v153_grade_cross_owner_readonly import analyze, comparison

class V153GradeTests(unittest.TestCase):
    def fixture(self):
        src=[]
        db=[]
        packets=[]
        for i in range(1,1534):
            src.append({"legacy_inspection_id":i,"legacy_site_id":i+10000,
                        "excel_row_number":i+2,"outcome_result":"G"+str(i),
                        "assessment_result":"A"+str(i)})
            if i<=1496:
                is_packet=i<=764
                protected=i<=674
                db.append({"legacy_inspection_id":i,
                    "case_id":"case-"+str(i),"legacy_site_id":i+10000,
                    "outcome_id":"out-"+str(i),"assessment_id":"a-"+str(i),
                    "outcome_result":"A"+str(i) if is_packet else "G"+str(i),
                    "assessment_result":None,
                    "final_evaluation":"G"+str(i) if i<=370 else None})
                if is_packet:
                    packets.append({"legacy_inspection_id":i,"case_id":"case-"+str(i),
                        "source_row":i+2,"target_owner":"case_assessment",
                        "historical_candidate_holder":"inspection_outcome",
                        "field_to_review":"assessment_result",
                        "assessment_source_comparison":"SOURCE_PRESENT_CANONICAL_MISSING",
                        "write_authorized":False,"approval_reference":None,
                        "proposed_replacement_value":None,
                        "cohort":"P390" if i<=390 else "OTHER",
                        "cross_owner_observation":"OUTCOME_CURRENT_VALUE_PROTECTED"
                          if protected else "OUTCOME_NO_ACTION_CURRENT_EQUIVALENCE_UNPROVEN"})
        source={"schema_version":"gxp-db-ktra-source-owner-projection/v143",
            "source_workbook_sha256":"c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d",
            "source_population":1533,"records":src}
        review={"schema":"gxp-v151-private-assessment-evidence-review/v1",
            "assessment_packets":764,"evidence_verified":0,"approved_fields":0,
            "historical_writes_authorized":False,"database_writes":0,
            "source_projection_sha256":"3911a42be46924cab59ad6324705856f41ac029c48311c019ef1918ec4bedc5f",
            "packets":packets}
        return source,review,db

    def test_partitions_and_overlap(self):
        source,pack,db=self.fixture()
        r=analyze(source,pack,db)
        self.assertEqual(r["matched_case_count"],1496)
        self.assertEqual(r["protected_outcome_cases"],674)
        self.assertEqual(r["grade_primary"]["SOURCE_DIFFERS_OWNER"],764)
        self.assertEqual(r["protected_grade_final"]["SOURCE_EQUALS_OWNER"],370)
        self.assertEqual(r["field_adjudications_verified"],0)

    def test_protect_current_grade(self):
        source,pack,db=self.fixture()
        db[0]["outcome_result"]="operator-modified"
        with self.assertRaisesRegex(ValueError,"V152_INVARIANT_DRIFT"):
            analyze(source,pack,db)

    def test_case_site_and_duplicate_fail_closed(self):
        source,pack,db=self.fixture()
        db[0]["legacy_site_id"]=4
        with self.assertRaisesRegex(ValueError,"CASE_SITE"):
            analyze(source,pack,db)
        source,pack,db=self.fixture()
        db.append(copy.deepcopy(db[0]))
        with self.assertRaisesRegex(ValueError,"DB_ID"):
            analyze(source,pack,db)

    def test_text_equality_not_fuzzy(self):
        self.assertEqual(comparison("Kết quả A","Kết quả A"),"SOURCE_EQUALS_OWNER")
        self.assertEqual(comparison("Kết quả A","ket qua a"),"SOURCE_DIFFERS_OWNER")
        self.assertEqual(comparison("","B"),"SOURCE_EMPTY_OWNER_PRESENT")

if __name__=="__main__": unittest.main()
