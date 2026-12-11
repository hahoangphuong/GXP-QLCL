"""V197 frozen 553+2 hold manifest tests, without accessing database."""
import unittest
from tools.qualify_legacy_restoration_decision_v197 import decide,gate

def fixtures():
    originals=[]
    copy=[]
    for i in range(1,556):
        ver=3 if i in (11,555) else 2
        originals.append({"legacy_id":i,"case_id":str(i),
            "outcome_id":"o"+str(i),"outcome_version":ver,
            "current_outcome":"Đạt","source_grade":"B",
            "outcome_created_at":"2026-09-09T03:00:00",
            "outcome_updated_at":"2026-09-13T03:00:00",
            "assessment_updated_at":"2026-12-10T03:00:00",
            "write_authorized":False})
        copy.append({"legacy_id":i,"case_id":str(i),
            "outcome_id":"o"+str(i),"outcome_version":ver,
            "legacy_assessment":"Đạt","legacy_grade":"B",
            "current_outcome":"Đạt",
            "historical_wrong_owner_writer_matches":True,
            "import_run_attested":False,"overwrite_authorized":False})
    v193={"schema":"gxp-v193-owner-origin-forensics/read-only/v1",
          "validated_conflict_records":555,
          "fields_authorized_for_replacement":0,
          "database_writes":0,"private_records":originals}
    v196={"schema":"gxp-v196-historical-owner-copy-rootcause/no-write/v1",
          "historical_code_can_explain_all_555":True,
          "executed_historical_code_on_database_proven":False,
          "mapping_semantics_adjudicated":False,
          "write_authorizations":0,"database_writes":0,
          "cohort":{"copy_signature_count":555,"held_complex_count":6,
                    "private_copy_rows":copy}}
    return v193,v196

class V197Tests(unittest.TestCase):
    def test_exact_553_and_two_held(self):
        result=decide(*fixtures())
        self.assertEqual(result["row_version_2_held"],553)
        self.assertEqual(result["row_version_3_held"],2)
        self.assertEqual(result["write_authorizations"],0)
        self.assertEqual(len(result["rows"]),555)
        self.assertTrue(all(not x["approved_for_update"] for x in result["rows"]))
    def test_reject_unproven_import_approval(self):
        a,b=fixtures()
        b["executed_historical_code_on_database_proven"]=True
        with self.assertRaisesRegex(RuntimeError,"V197_V196_CONTRACT"):
            decide(a,b)
    def test_reject_semantic_adjudication_not_in_packet(self):
        a,b=fixtures()
        b["mapping_semantics_adjudicated"]=True
        with self.assertRaisesRegex(RuntimeError,"V197_V196_CONTRACT"):
            decide(a,b)
    def test_reject_owner_version_drift(self):
        a,b=fixtures();b["cohort"]["private_copy_rows"][0]["outcome_version"]=4
        with self.assertRaisesRegex(RuntimeError,"V197_OWNER_PROVENANCE"):
            decide(a,b)
    def test_reject_source_value_drift(self):
        a,b=fixtures();b["cohort"]["private_copy_rows"][0]["legacy_grade"]="D"
        with self.assertRaisesRegex(RuntimeError,"V197_OWNER_PROVENANCE"):
            decide(a,b)
    def test_reject_duplicate_copy_id(self):
        a,b=fixtures();b["cohort"]["private_copy_rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V197_COPY_ID"):
            decide(a,b)
    def test_reject_unexpected_version(self):
        a,b=fixtures()
        a["private_records"][0]["outcome_version"]=4
        b["cohort"]["private_copy_rows"][0]["outcome_version"]=4
        with self.assertRaisesRegex(RuntimeError,"V197_VERSION"):
            decide(a,b)
    def test_reject_version_cohort_drift(self):
        a,b=fixtures()
        a["private_records"][0]["outcome_version"]=3
        b["cohort"]["private_copy_rows"][0]["outcome_version"]=3
        with self.assertRaisesRegex(RuntimeError,"V197_VERSION_COHORTS"):
            decide(a,b)
    def test_reject_timestamp_mismatch(self):
        a,b=fixtures()
        a["private_records"][0]["outcome_updated_at"]="2026-09-14"
        with self.assertRaisesRegex(RuntimeError,"V197_TIMELINE"):
            decide(a,b)
    def test_reject_unapproved_record(self):
        a,b=fixtures()
        b["cohort"]["private_copy_rows"][0]["overwrite_authorized"]=True
        with self.assertRaisesRegex(RuntimeError,"V197_APPROVAL_FENCE"):
            decide(a,b)
    def test_reject_complex_cohort_lost(self):
        a,b=fixtures()
        b["cohort"]["held_complex_count"]=5
        with self.assertRaisesRegex(RuntimeError,"V197_POPULATION"):
            decide(a,b)
    def test_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V197_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
