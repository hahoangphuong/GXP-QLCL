"""V195 tests: semantic source facts, receipt boundaries and audit aggregation."""
import unittest
from tools.forensic_legacy_importer_chronology_v195 import (
    importer_observation,check_v194,summarize_activity,gate
)

EXAMPLE='''FIELD_ALIASES = {
 "assessment_result": {"Kết quả", "Kết Quả"},
 "outcome_result": {"Đ. giá"}
}
case = CaseAssessment(assessment_result=row.get("assessment_result") or None)
out = InspectionOutcome(outcome_result=normalize_legacy_inspection_grade(row.get("outcome_result")) or None)
'''
REVERSED='''FIELD_ALIASES = {
 "assessment_result": {"Đ. giá"},
 "outcome_result": {"Kết quả"}
}
'''
def packet():
    return {"schema":"gxp-v194-semantic-provenance/read-only/v1",
        "database_writes":0,"owner_write_approvals":0,
        "historical_database_write_provenance_verified":False,
        "semantic_handoff":{"semantic_design_conflict":True,
                            "historical_design_status":"DESIGN_ONLY"},
        "temporal_evidence":{"versions":{"2":553,"3":2},
                             "exception_records":[{},{}]},
        "importer_commits_in_window":[{"sha":str(i)*40} for i in (1,2,3)]}

class V195Tests(unittest.TestCase):
    def test_current_aliases_and_writers(self):
        observed=importer_observation(EXAMPLE)
        self.assertEqual(observed["alias_state"],
             "ASSESSMENT_KET_QUA_OUTCOME_D_GIA")
        self.assertEqual(observed["writer_state"],
             "SEPARATE_ASSESSMENT_AND_OUTCOME_WRITERS")
    def test_reverse_alias_is_not_equivalent(self):
        observed=importer_observation(REVERSED)
        self.assertEqual(observed["alias_state"],"REVERSED")
        self.assertEqual(observed["writer_state"],"NO_WRITER_EVIDENCE")
    def test_missing_source_observation(self):
        self.assertEqual(importer_observation(None)["alias_state"],"UNAVAILABLE")
    def test_ambiguous_source_not_claimed_distinct(self):
        mixed='''FIELD_ALIASES = {"assessment_result":{"Kết quả"},
                                  "outcome_result":{"Kết quả","Đ. giá"}}'''
        self.assertEqual(importer_observation(mixed)["alias_state"],
             "UNRESOLVED_OR_PARTIAL")
    def test_v194_contract(self):
        self.assertEqual(len(check_v194(packet())),3)
    def test_v194_wrong_provenance(self):
        p=packet()
        p["historical_database_write_provenance_verified"]=True
        with self.assertRaisesRegex(RuntimeError,"V195_V194"):
            check_v194(p)
    def test_v194_duplicate_commit(self):
        p=packet()
        p["importer_commits_in_window"][1]["sha"]="1"*40
        with self.assertRaisesRegex(RuntimeError,"V195_COMMIT_DUP"):
            check_v194(p)
    def test_audit_activity_days(self):
        rows=[{"day":"2026-09-09","count":4},
              {"day":"2026-09-13","count":7},
              {"day":"2026-09-13","count":2}]
        result=summarize_activity(rows)
        self.assertEqual(result["event_count"],13)
        self.assertEqual(result["day_totals"],{"2026-09-09":4,"2026-09-13":9})
        self.assertFalse(result["activity_proves_specific_outcome_update"])
    def test_empty_audit_history_not_proof(self):
        a=summarize_activity([])
        self.assertEqual(a["event_count"],0)
        self.assertFalse(a["activity_proves_specific_outcome_update"])
    def test_negative_activity_count(self):
        with self.assertRaisesRegex(RuntimeError,"V195_ACTIVITY_COUNT"):
            summarize_activity([{"day":"2026-09-13","count":0}])
    def test_gate(self):
        with self.assertRaisesRegex(RuntimeError,"V195_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
