from datetime import datetime,timezone,timedelta
import copy
import unittest
from tools.audit_v154_final_evaluation_origin_readonly import build,timing
from tools.audit_v153_grade_cross_owner_readonly import analyze
from test_audit_v153_grade_cross_owner_readonly import V153GradeTests

class V154Tests(unittest.TestCase):
    def fixture(self):
        s,p,d=V153GradeTests().fixture()
        for i,row in enumerate(d, start=1):
            row["final_evaluation"]=None
            if i==1:
                row["final_evaluation"]="G1" # protected one
            if 765<=i<=1133: # 369 separate missing-primary Case records
                row["outcome_result"]=None
                row["final_evaluation"]="G"+str(i)
            if 1134<=i<=1219: # 86 both primary/final equal
                row["final_evaluation"]="G"+str(i)
            row["created_at"]=datetime(2026,9,9,11,0,tzinfo=timezone.utc)
            row["updated_at"]=datetime(2026,9,13,11,0,tzinfo=timezone.utc)
            row["row_version"]=2
        return s,p,d,analyze(s,p,d)

    def test_369_and_one_exception(self):
        s,p,d,v=self.fixture()
        result=build(s,p,v,d)
        self.assertEqual(result["case_groups"]["SOURCE_GRADE_FINAL_MATCH_PRIMARY_EMPTY"],369)
        self.assertEqual(result["case_groups"]["SOURCE_GRADE_FINAL_MATCH_PRIMARY_DIFFERENT"],1)
        self.assertEqual(result["case_groups"]["SOURCE_GRADE_FINAL_MATCH_PRIMARY_MATCH"],86)
        self.assertFalse(result["historical_writes_authorized"])
        self.assertFalse(result["row_update_proves_final_evaluation_edit"])

    def test_replay_gate_blocks_primary_drift(self):
        s,p,d,v=self.fixture()
        d[764]["outcome_result"]="operator change"
        with self.assertRaisesRegex(ValueError,"V153_REPLAY_DRIFT"):
            build(s,p,v,d)

    def test_timing_metadata_only_and_fail_closed(self):
        c=datetime(2026,9,9,tzinfo=timezone.utc)
        self.assertEqual(timing(c,c,1),("ON_IMPORT_DAY","TIMESTAMPS_EQUAL","VERSION_ONE"))
        with self.assertRaisesRegex(ValueError,"ROW_VERSION"):
            timing(c,c,True)
        with self.assertRaisesRegex(ValueError,"TIMESTAMP_TYPE"):
            timing(datetime(2026,9,9),c,2)
        with self.assertRaisesRegex(ValueError,"TIMESTAMP_REGRESSION"):
            timing(c,c-timedelta(days=1),2)

    def test_owner_timestamp_missing_blocks(self):
        s,p,d,v=self.fixture()
        d[0]["created_at"]=None
        with self.assertRaisesRegex(ValueError,"TIMESTAMP_TYPE"):
            build(s,p,v,d)

if __name__=="__main__":
    unittest.main()
