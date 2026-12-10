"""V194 isolated historical design and version cohort gates."""
import unittest
from tools.forensic_legacy_semantic_v194 import prove_semantic_handoff,assess_v193

CURRENT='''FIELD_ALIASES = {
    "assessment_result": {"Kết quả"},
    "outcome_result": {"Đ. giá"},
}
expected_fields = {"assessment_result": row.get("assessment_result") or None}
outcome_result=normalize_legacy_inspection_grade(row.get("outcome_result")) or None
'''
DESIGN={"status":"DESIGN_ONLY","facts":[
    {"legacy_source":"db.ktra.Kết quả","canonical_owner":"InspectionOutcome.outcome_result"}]}

def report():
    rows=[]
    for k in range(1,556):
        rows.append({"legacy_id":k,"case_id":str(k),"outcome_id":str(k),
           "outcome_version":3 if k in (507,555) else 2,
           "outcome_created_at":"2026-09-09T04:00:00+00:00",
           "outcome_updated_at":"2026-09-13T04:00:00+00:00",
           "assessment_updated_at":"2026-12-10T04:00:00+00:00",
           "source_grade":"B","current_outcome":"Đạt"})
    return {"schema":"gxp-v193-owner-origin-forensics/read-only/v1",
        "database_writes":0,"fields_authorized_for_replacement":0,
        "validated_conflict_records":555,"private_records":rows}

class V194Tests(unittest.TestCase):
    def test_design_conflict_is_observational_only(self):
        fact=prove_semantic_handoff(DESIGN,CURRENT)
        self.assertTrue(fact["semantic_design_conflict"])
        self.assertTrue(fact["design_contract_does_not_attest_runtime"])
    def test_design_status_must_not_be_claimed_runtime(self):
        d=dict(DESIGN,status="IMPLEMENTED")
        with self.assertRaisesRegex(RuntimeError,"V194_HISTORICAL_DESIGN_STATUS"):
            prove_semantic_handoff(d,CURRENT)
    def test_design_owner_cannot_silently_change(self):
        d={"status":"DESIGN_ONLY","facts":[{"legacy_source":"db.ktra.Kết quả",
             "canonical_owner":"CaseAssessment.assessment_result"}]}
        with self.assertRaisesRegex(RuntimeError,"V194_HISTORICAL_OWNER"):
            prove_semantic_handoff(d,CURRENT)
    def test_current_importer_owner_must_be_explicit(self):
        with self.assertRaisesRegex(RuntimeError,"V194_CURRENT_IMPORTER_CONTRACT"):
            prove_semantic_handoff(DESIGN,CURRENT.replace('"outcome_result": {"Đ. giá"}','"outcome_result": {"Kết quả"}'))
    def test_exact_version_two_exceptions(self):
        result=assess_v193(report())
        self.assertEqual(result["versions"],{2:553,3:2})
        self.assertEqual(result["exception_count"],2)
    def test_version_distribution_drift(self):
        p=report();p["private_records"][0]["outcome_version"]=4
        with self.assertRaisesRegex(RuntimeError,"V194_VERSION_DISTRIBUTION"):
            assess_v193(p)
    def test_timestamp_drift(self):
        p=report();p["private_records"][1]["outcome_updated_at"]="2026-09-14T00:00:00"
        with self.assertRaisesRegex(RuntimeError,"V194_ORIGIN_TIMELINE"):
            assess_v193(p)
    def test_duplicate_id(self):
        p=report();p["private_records"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V194_RECORD_ID"):
            assess_v193(p)
    def test_reject_missing_v193(self):
        with self.assertRaisesRegex(RuntimeError,"V194_V193_CONTRACT"):
            assess_v193({})

if __name__=="__main__":
    unittest.main()
