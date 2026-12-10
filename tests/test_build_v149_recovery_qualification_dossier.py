import copy
import unittest
from hashlib import sha256
from tools.build_v149_recovery_qualification_dossier import (
    build, EVIDENCE, MISSING_CASE_EVIDENCE
)
from tools.build_v148_reconciliation_admission_barriers import (
    aggregate, PACK_SHA
)
from test_build_v148_reconciliation_admission_barriers import AdmissionBarriersTests

class RecoveryQualificationDossierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p=AdmissionBarriersTests().fixture()
        other=p["records"][914:1496]
        # Full production-like field totals without exposing any private rows.
        for x in other[:325]:
            x["field_decisions"]["submitted_on"]["classification"]="SOURCE_PRESENT_CANONICAL_MISSING"
            x["field_decisions"]["submitted_on"]["disposition"]="SOURCE_PRESENT_TARGET_MISSING_REVIEW"
        for x in other[325:499]:
            x["field_decisions"]["submitted_on"]["classification"]="DIFFERENT_REVIEW"
            x["field_decisions"]["submitted_on"]["disposition"]="PRESERVE_CURRENT_PENDING_PROVENANCE"
        for x in other[499:512]:
            x["field_decisions"]["submitted_on"]["classification"]="SOURCE_DATE_UNRESOLVED_REVIEW"
            x["field_decisions"]["submitted_on"]["disposition"]="SOURCE_AMBIGUOUS_REVIEW"
        for x in other[:374]:
            x["field_decisions"]["assessment_result"]["classification"]="SOURCE_PRESENT_CANONICAL_MISSING"
            x["field_decisions"]["assessment_result"]["disposition"]="SOURCE_PRESENT_TARGET_MISSING_REVIEW"
        for x in other[:284]:
            x["field_decisions"]["outcome_result"]["classification"]="DIFFERENT_REVIEW"
            x["field_decisions"]["outcome_result"]["disposition"]="PRESERVE_CURRENT_PENDING_PROVENANCE"
        for x in other[284:399]:
            x["field_decisions"]["outcome_result"]["classification"]="SOURCE_PRESENT_CANONICAL_MISSING"
            x["field_decisions"]["outcome_result"]["disposition"]="SOURCE_PRESENT_TARGET_MISSING_REVIEW"
        from collections import Counter
        counts=Counter()
        for x in p["records"]:
            for k,d in x["field_decisions"].items():
                counts[k+":"+d["disposition"]]+=1
        p["summary"]["field_dispositions"]=dict(counts)
        cls.template=p

    def inputs(self):
        pack=copy.deepcopy(self.template)
        return pack,aggregate(pack)

    def test_private_dossier_and_no_write(self):
        pack,admission=self.inputs()
        before=copy.deepcopy(pack)
        output=build(pack,admission,pack_hash=PACK_SHA,admission_hash="example")
        self.assertEqual(output["status"],"QUALIFICATION_EVIDENCE_NOT_PROVIDED_NO_WRITE")
        self.assertEqual(len(output["cases"]),1533)
        self.assertEqual(output["counts"]["JOINED_CASE_REVIEW"],1496)
        self.assertEqual(output["counts"]["CASE_MISSING"],37)
        self.assertEqual(output["counts"]["FIELD_REVIEW_inspection_children"],1496)
        self.assertEqual(output["counts"]["FIELD_REVIEW_assessment_result"],764)
        self.assertEqual(output["approved_fields"],0)
        self.assertFalse(any(x["write_authorized"] for x in output["cases"]))
        self.assertTrue(all(d["write_authorized"] is False
            and all(v=="NOT_PROVIDED" for v in d["required_evidence"].values())
            for x in output["cases"] for d in x["field_reviews"].values()))
        self.assertEqual(pack,before)

    def test_tampering_or_authorization_fails(self):
        pack,admission=self.inputs()
        bad=copy.deepcopy(admission)
        bad["case_totals"]["approved_for_repair"]=1
        with self.assertRaisesRegex(ValueError,"ADMISSION_AGGREGATES_MISMATCH"):
            build(pack,bad,pack_hash=PACK_SHA,admission_hash="example")
        pack,admission=self.inputs()
        pack["records"][0]["approved_for_write"]=True
        with self.assertRaises(ValueError):
            build(pack,admission,pack_hash=PACK_SHA,admission_hash="example")
        pack,admission=self.inputs()
        with self.assertRaisesRegex(ValueError,"PINNED_PACK_SHA"):
            build(pack,admission,pack_hash="forged",admission_hash="example")
        pack,admission=self.inputs()
        pack["records"][0]["field_decisions"]["outcome_result"]["authorized"]=True
        with self.assertRaises(ValueError):
            build(pack,admission,pack_hash=PACK_SHA,admission_hash="example")

if __name__=="__main__":
    unittest.main()
