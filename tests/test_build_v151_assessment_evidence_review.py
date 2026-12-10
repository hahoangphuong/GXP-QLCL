import copy
import unittest
from tools.build_v151_assessment_evidence_review import build,V149_SHA
from tools.build_v149_recovery_qualification_dossier import build as build_v149
from tools.build_v148_reconciliation_admission_barriers import aggregate,PACK_SHA
from test_build_v149_recovery_qualification_dossier import RecoveryQualificationDossierTests

class V151AssessmentReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        RecoveryQualificationDossierTests.setUpClass()
        cls.pack=copy.deepcopy(RecoveryQualificationDossierTests.template)
        cls.admission=aggregate(cls.pack)
        cls.dossier=build_v149(cls.pack,cls.admission,
                      pack_hash=PACK_SHA,
                      admission_hash="d89bd841916e57ba4bde0fce67ec45e8d9ce078ec1811561b9d19a9f128e5706")

    def sample(self):
        return copy.deepcopy(self.dossier)

    def test_all_764_packets_closed(self):
        dossier=self.sample()
        before=copy.deepcopy(dossier)
        result=build(dossier,v149_digest=V149_SHA)
        self.assertEqual(result["assessment_packets"],764)
        self.assertEqual(sum(result["cohort_packet_counts"].values()),764)
        self.assertEqual(sum(result["cross_owner_observations"].values()),764)
        self.assertEqual(result["approved_fields"],0)
        self.assertEqual(result["evidence_verified"],0)
        self.assertTrue(all(p["classification"]=="B_IMPORTER_PATTERN_ONLY_UNPROVEN"
          and p["write_authorized"] is False
          and p["proposed_replacement_value"] is None
          and all(v=="NOT_PROVIDED" for v in p["evidence_required"].values())
          for p in result["packets"]))
        self.assertEqual(dossier,before)

    def test_reject_unauthorized_adjudication(self):
        data=self.sample()
        for row in data["cases"]:
            target=row.get("field_reviews",{}).get("assessment_result")
            if target:
                target["write_authorized"]=True
                break
        with self.assertRaisesRegex(ValueError,"UNEXPECTED_FIELD_EVIDENCE"):
            build(data,v149_digest=V149_SHA)

    def test_reject_missing_packet_or_wrong_owner(self):
        data=self.sample()
        for row in data["cases"]:
            target=row.get("field_reviews",{}).get("assessment_result")
            if target:
                target["owner"]="inspection_outcome"
                break
        with self.assertRaisesRegex(ValueError,"ASSESSMENT_SCOPE"):
            build(data,v149_digest=V149_SHA)
        data=self.sample()
        for row in data["cases"]:
            target=row.get("field_reviews",{}).get("assessment_result")
            if target:
                row["field_reviews"].pop("assessment_result")
                break
        with self.assertRaisesRegex(ValueError,"ASSESSMENT_PACKETS"):
            build(data,v149_digest=V149_SHA)

    def test_bad_sha_duplicate_and_provided_evidence(self):
        data=self.sample()
        with self.assertRaisesRegex(ValueError,"V149_SHA"):
            build(data,v149_digest="forged")
        data=self.sample()
        data["cases"][1]["case_id"]=data["cases"][0]["case_id"]
        with self.assertRaisesRegex(ValueError,"JOIN_IDENTITY"):
            build(data,v149_digest=V149_SHA)
        data=self.sample()
        for row in data["cases"]:
            target=row.get("field_reviews",{}).get("assessment_result")
            if target:
                first=next(iter(target["required_evidence"]))
                target["required_evidence"][first]="VERIFIED"
                break
        with self.assertRaisesRegex(ValueError,"UNEXPECTED_FIELD_EVIDENCE"):
            build(data,v149_digest=V149_SHA)

if __name__=="__main__":
    unittest.main()
