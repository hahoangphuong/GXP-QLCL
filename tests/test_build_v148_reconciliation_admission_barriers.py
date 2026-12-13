import copy
import unittest
from tools.build_v148_reconciliation_admission_barriers import aggregate, require

class AdmissionBarriersTests(unittest.TestCase):
    def fixture(self):
        from tools.build_v145_reconciliation_decision_pack import build, SOURCE_SHA
        # Synthetic 1,533-record input preserving all cohorts, exact counts and no approvals.
        m="SOURCE_PRESENT_CANONICAL_MISSING"
        end="SOURCE_END_AS_SCALAR_START_REVIEW"
        patterns=[
            (390,(m,m,"DIFFERENT_REVIEW",end)),
            (199,("EMPTY_BOTH","EMPTY_BOTH",m,"EXACT_SINGLE_PERIOD")),
            (197,("EMPTY_BOTH","EMPTY_BOTH",m,end)),
            (128,(m,"EMPTY_BOTH",m,end)),
            (582,("EMPTY_BOTH","EMPTY_BOTH","EMPTY_BOTH","SOURCE_UNRESOLVED")),
        ]
        rec=[]
        n=0
        for count,values in patterns:
            for _ in range(count):
                n+=1
                comp=dict(zip(("submitted_on","assessment_result","outcome_result","inspection_period"),values))
                comp.update({"dossier_code":"EXACT","assessed_on":"EMPTY_BOTH",
                             "inspection_children":"CHILDREN_MISSING"})
                rec.append({"legacy_inspection_id":n,"status":"JOIN_MATCH",
                            "case_id":"test-case-"+str(n),"source_row":n+2,
                            "comparisons":comp})
        for j in range(70):
            rec[914+j]["comparisons"]["inspection_period"]="EXACT_SINGLE_PERIOD"
        for j in range(70,76):
            rec[914+j]["comparisons"]["inspection_period"]="MULTIVISIT_SCALARS_EMPTY"
        for _ in range(37):
            n+=1
            rec.append({"legacy_inspection_id":n,"status":"CASE_MISSING"})
        payload={"schema":"gxp-source-owner-private-review/v143",
                 "migration_authorized":False,
                 "summary":{"source_ids":1533,"canonical_cases":1496,
                            "source_projection_sha256":SOURCE_SHA,
                            "source_workbook_sha256":"c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d",
                            "database_mutated":False,"historical_writes_authorized":0,
                            "persisted_segments_read":0},"records":rec}
        return build(payload,source_digest=SOURCE_SHA)

    def test_closed_and_aggregate(self):
        p=self.fixture()
        out=aggregate(p)
        self.assertEqual(out["status"],"CLOSED_NO_HISTORICAL_WRITES_AUTHORIZED")
        self.assertEqual(out["case_totals"]["approved_for_repair"],0)
        self.assertEqual(out["case_totals"]["verified_complete_visit_parity"],0)
        self.assertEqual(out["case_totals"]["matched"],1496)
        self.assertEqual(out["cohorts"]["P390"],390)
        self.assertEqual(out["cohorts"]["CASE_MISSING"],37)
        self.assertFalse(out["interpretation"]["missing_audit_event_proves_no_field_edit"])

    def test_mutated_authorization_and_scope_block(self):
        p=self.fixture()
        p["records"][0]["field_decisions"]["assessment_result"]["authorized"]=True
        with self.assertRaisesRegex(ValueError,"FIELD_AUTHORIZATION"):
            aggregate(p)
        p=self.fixture()
        p["records"][0]["approved_for_write"]=True
        with self.assertRaisesRegex(ValueError,"ROW_AUTHORIZATION"):
            aggregate(p)
        p=self.fixture()
        p["records"][0]["field_decisions"]["inspection_children"]["disposition"]="SOURCE_TARGET_PARITY_OBSERVED"
        with self.assertRaises(ValueError):
            aggregate(p)
        p=self.fixture()
        p["records"][1]["case_id"]=p["records"][0]["case_id"]
        with self.assertRaisesRegex(ValueError,"JOIN_IDENTITY"):
            aggregate(p)
        p=self.fixture()
        p["summary"]["verified_complete_visit_parity_cases"]=1
        with self.assertRaisesRegex(ValueError,"POPULATION"):
            aggregate(p)

if __name__=="__main__":
    unittest.main()
