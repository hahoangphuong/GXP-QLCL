"""V192 synthetic 561-row cohort: positive and mutation-oriented tests, no DB."""
import copy
import unittest

from tools.qualify_legacy_owner_copy_v192 import classify, gate

def fixture():
    source={"db.ktra":[{"ID":str(k),"Đ. giá":"A","Kết quả":"-",
                         "ĐÁNH GIÁ CUỐI":"Đạt"} for k in range(1,1534)]}
    shapes=(["GRADE"]*528+["KH_DAT"]*19+["REMEDIATION"]*7+["OTHER"])
    grade={"GRADE":"B","KH_DAT":"Kh. Đạt",
           "REMEDIATION":"Khắc phục theo yêu cầu","OTHER":"Unknown literal"}
    rows=[]
    for k,shape in enumerate(shapes,1):
        literal=grade[shape]; src=source["db.ktra"][k-1]
        src.update({"Đ. giá":literal,"Kết quả":"Đạt"})
        rows.append({"legacy_id":k,"source_grade":literal,
            "source_assessment":"Đạt","source_final":"Đạt",
            "category":"OUTCOME_CONFLICT_REVIEW","shape":shape,
            "current_outcome":"Đạt","current_assessment":"Đạt",
            "case_id":str(k),"outcome_id":str(k),"outcome_version":2,
            "matches_assessment_copy_signature":True,
            "field_event_count":0,"audit_attests_current":False,
            "source_value_seen_in_audit":False,
            "recovery_authorized":False})
    for k in range(556,562):
        shape="REMEDIATION" if k<561 else "CONDITIONAL"
        literal="Khắc phục" if shape=="REMEDIATION" else "Kh. Đạt (Chờ báo cáo khắc phục)"
        source["db.ktra"][k-1].update({"Đ. giá":literal,"Kết quả":"-"})
        rows.append({"legacy_id":k,"source_grade":literal,
            "source_assessment":"-","source_final":"Đạt",
            "category":"OUTCOME_NULL_REVIEW" if k<561 else "OUTCOME_DASH_REVIEW",
            "shape":shape,"current_outcome":None if k<561 else "-",
            "current_assessment":None,"case_id":str(k),"outcome_id":str(k),
            "outcome_version":2,"matches_assessment_copy_signature":False,
            "field_event_count":0,"audit_attests_current":False,
            "source_value_seen_in_audit":False,"recovery_authorized":False})
    v191={"schema":"gxp-v191-protected-outcome-evidence/read-only/v1",
          "database_writes":0,"records_reviewed":561,
          "outcome_recovery_authorized":0,"rows":rows}
    return source,v191

class V192Tests(unittest.TestCase):
    def test_all_561_grouped_once(self):
        s,v=fixture()
        r=classify(s,v)
        self.assertEqual(r["conflicts_with_copy_signature"],555)
        self.assertEqual(r["complex_text_held"],6)
        self.assertEqual(r["copy_signature_counts"],
            {"GRADE":528,"KH_DAT":19,"REMEDIATION":7,"OTHER":1})
        self.assertEqual(r["fields_approved_for_write"],0)
        self.assertEqual(r["database_writes"],0)
    def test_source_grade_drift_blocked(self):
        s,v=fixture()
        v["rows"][0]["source_grade"]="C"
        with self.assertRaisesRegex(RuntimeError,"V192_SOURCE_FIELDS"):
            classify(s,v)
    def test_broken_copy_signature_blocked(self):
        s,v=fixture()
        v["rows"][0]["matches_assessment_copy_signature"]=False
        with self.assertRaisesRegex(RuntimeError,"V192_COPY_SIGNATURE"):
            classify(s,v)
    def test_missing_history_proof_blocked(self):
        s,v=fixture()
        v["rows"][0]["field_event_count"]=1
        with self.assertRaisesRegex(RuntimeError,"V192_AUDIT_BOUNDARY"):
            classify(s,v)
    def test_duplicate_record_blocked(self):
        s,v=fixture()
        v["rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V192_ROW_ID"):
            classify(s,v)
    def test_malformed_v191_blocked(self):
        with self.assertRaisesRegex(RuntimeError,"V192_V191_CONTRACT"):
            classify({}, {})
    def test_wrong_source_population_blocked(self):
        s,v=fixture()
        s["db.ktra"].pop()
        with self.assertRaisesRegex(RuntimeError,"V192_SOURCE_COUNT"):
            classify(s,v)
    def test_hold_cannot_be_mislabeled_copy(self):
        s,v=fixture()
        v["rows"][-1]["matches_assessment_copy_signature"]=True
        with self.assertRaisesRegex(RuntimeError,"V192_PROTECTED_NOT_COPY"):
            classify(s,v)
    def test_fail_closed_guard(self):
        with self.assertRaisesRegex(RuntimeError,"V192_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
