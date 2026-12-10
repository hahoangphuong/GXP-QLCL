import copy
import unittest
from tools.build_v145_reconciliation_decision_pack import (
    build, decision, cohort, SOURCE_SHA, WORKBOOK_SHA, FIELDS
)

class V145DecisionPackTests(unittest.TestCase):
    def test_cohorts_and_no_authorization(self):
        m="SOURCE_PRESENT_CANONICAL_MISSING"
        e="SOURCE_END_AS_SCALAR_START_REVIEW"
        base={"submitted_on":m,"assessment_result":m,
              "outcome_result":"DIFFERENT_REVIEW","inspection_period":e}
        self.assertEqual(cohort(base),"P390")
        self.assertEqual(cohort(dict(base, outcome_result="EXACT")),"OTHER")
        self.assertEqual(decision("assessment_result",m),
                         "SOURCE_PRESENT_TARGET_MISSING_REVIEW")
        self.assertEqual(decision("outcome_result","DIFFERENT_REVIEW"),
                         "PRESERVE_CURRENT_PENDING_PROVENANCE")
        self.assertEqual(decision("inspection_children","CHILDREN_MISSING"),
                         "ORDERED_SEGMENTS_ABSENT_REVIEW")
        self.assertEqual(decision("inspection_period","MULTIVISIT_SCALARS_EMPTY"),
                         "MULTIVISIT_EMPTY_SCALARS_CHILDREN_ABSENT")
        self.assertEqual(decision("inspection_period","EXACT_SINGLE_PERIOD"),
                         "SINGLE_VISIT_SCALARS_COMPATIBLE_CHILDREN_ABSENT")
        self.assertEqual(decision("inspection_period","SOURCE_UNRESOLVED"),
                         "SOURCE_AMBIGUOUS_REVIEW")
        self.assertEqual(decision("inspection_period","not-a-state"),
                         "BLOCKED_UNRECOGNIZED_CLASSIFICATION")

    def fixture(self):
        m="SOURCE_PRESENT_CANONICAL_MISSING"
        e="SOURCE_END_AS_SCALAR_START_REVIEW"
        patterns=[
          (390,(m,m,"DIFFERENT_REVIEW",e)),
          (199,("EMPTY_BOTH","EMPTY_BOTH",m,"EXACT_SINGLE_PERIOD")),
          (197,("EMPTY_BOTH","EMPTY_BOTH",m,e)),
          (128,(m,"EMPTY_BOTH",m,e)),
          (582,("EMPTY_BOTH","EMPTY_BOTH","EMPTY_BOTH","SOURCE_UNRESOLVED"))]
        records=[]
        ident=1
        for num,group in patterns:
            for _ in range(num):
                c=dict(zip(("submitted_on","assessment_result",
                            "outcome_result","inspection_period"),group))
                c.update({"dossier_code":"EXACT","assessed_on":"EMPTY_BOTH",
                          "inspection_children":"CHILDREN_MISSING"})
                records.append({"legacy_inspection_id":ident,
                                "status":"JOIN_MATCH", "source_row":ident+3,
                                "case_id":"case-"+str(ident),"comparisons":c})
                ident+=1
        for _ in range(37):
            records.append({"legacy_inspection_id":ident,"status":"CASE_MISSING"})
            ident+=1
        # P199 already contains 199 single-visit scalar-compatible cases.
        # Add 70 OTHER single-visit and 6 OTHER multivisit scalar-empty
        # cases, for the V145 totals 269 and 6 respectively.
        other_start = 390+199+197+128
        for x in records[other_start:other_start+70]:
            x["comparisons"]["inspection_period"]="EXACT_SINGLE_PERIOD"
        for x in records[other_start+70:other_start+76]:
            x["comparisons"]["inspection_period"]="MULTIVISIT_SCALARS_EMPTY"
        return {"schema":"gxp-source-owner-private-review/v143",
                "migration_authorized":False,
                "summary":{"source_ids":1533,"canonical_cases":1496,
                           "source_projection_sha256":SOURCE_SHA,
                           "source_workbook_sha256":WORKBOOK_SHA,
                           "database_mutated":False,
                           "historical_writes_authorized":0,
                           "persisted_segments_read":0},"records":records}

    def test_all_1533_and_immutability(self):
        f=self.fixture()
        before=copy.deepcopy(f)
        out=build(f,source_digest=SOURCE_SHA)
        self.assertEqual(out["summary"]["missing_cases"],37)
        self.assertEqual(out["summary"]["cohorts"]["P390"],390)
        self.assertEqual(len(out["records"]),1533)
        self.assertEqual(out["summary"]["verified_complete_visit_parity_cases"],0)
        self.assertEqual(out["summary"]["scalar_compatibility_without_ordered_children"],275)
        self.assertFalse(any(x["approved_for_write"] for x in out["records"]))
        self.assertFalse(any(d["authorized"] for x in out["records"]
                             for d in x["field_decisions"].values()))
        self.assertEqual(f,before)
        bad=self.fixture()
        bad["records"][0]["comparisons"]["inspection_children"]="ORDERED_CHILDREN_EXACT"
        with self.assertRaisesRegex(ValueError,"MISSING_CHILD_PROTECTION"):
            build(bad,source_digest=SOURCE_SHA)
        bad=self.fixture()
        bad["records"][0]["legacy_inspection_id"]=2
        with self.assertRaisesRegex(ValueError,"SOURCE_ID"):
            build(bad,source_digest=SOURCE_SHA)
        with self.assertRaisesRegex(ValueError,"SOURCE_HASH"):
            build(f,source_digest="wrong")
        bad=self.fixture()
        bad["records"][1]["case_id"]=bad["records"][0]["case_id"]
        with self.assertRaisesRegex(ValueError,"DUPLICATE_CASE_ID"):
            build(bad,source_digest=SOURCE_SHA)
        bad=self.fixture()
        bad["summary"]["classifications"]={"submitted_on:EMPTY_BOTH":999999}
        with self.assertRaisesRegex(ValueError,"CLASSIFICATION_SUMMARY"):
            build(bad,source_digest=SOURCE_SHA)
        bad=self.fixture()
        bad["records"][914]["comparisons"]["inspection_period"]="SOURCE_UNRESOLVED"
        with self.assertRaisesRegex(ValueError,"EXACT_SINGLE_SOURCE_COUNT"):
            build(bad,source_digest=SOURCE_SHA)

if __name__=="__main__":
    unittest.main()
