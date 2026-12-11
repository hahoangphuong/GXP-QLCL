"""V198 semantic evidence matrix: fail-closed 555-row regression."""
import unittest
from tools.qualify_legacy_semantic_matrix_v198 import build,gate,index_ktra

def fixtures():
    source={"db.ktra":[]}
    for i in range(1,1534):
        source["db.ktra"].append({"ID":i,
           "Kết quả":"Đạt",
           "Đ. giá":"B",
           "ĐÁNH GIÁ CUỐI":None})
    rows=[]
    for i in range(1,556):
        ver=3 if i in (7,555) else 2
        rows.append({"legacy_id":i,"case_id":str(i),"outcome_id":str(i),
           "observed_outcome_version":ver,"observed_outcome":"Đạt",
           "legacy_assessment":"Đạt","legacy_grade":"B",
           "outcome_updated_at":"2026-09-13T01:00:00",
           "approved_for_update":False,
           "historical_import_executed_proven":False,
           "semantic_owner_adjudicated":False,
           "decision":"HOLD_EXTRA_ROW_VERSION_PROVENANCE" if ver==3
                 else "HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE"})
    packet={"schema":"gxp-v197-restoration-decision-manifest/read-only/v1",
      "v196_sha256":"6280e56d1f404a4b9faa8814e392438efddc1848c0501d8bceb9d59d99edb57f",
      "write_authorizations":0,"database_writes":0,
      "total_review":561,"row_version_2_held":553,
      "row_version_3_held":2,"held_complex_text":6,
      "semantic_mapping_adjudicated":False,"rows":rows}
    return source,packet

class V198Tests(unittest.TestCase):
    def test_all_rows_hold(self):
        r=build(*fixtures())
        self.assertEqual(r["protected_cohort"],555)
        self.assertEqual(len(r["version_3_private_cases"]),2)
        self.assertEqual(r["write_approved_count"],0)
        self.assertTrue(all(not x["update_approved"] for x in r["protected_rows"]))
    def test_exact_source_fields(self):
        a,b=fixtures()
        a["db.ktra"][0]["Đ. giá"]="D"
        with self.assertRaisesRegex(RuntimeError,"V198_SOURCE_FIELD_DRIFT"):
            build(a,b)
    def test_assessment_field_drift(self):
        a,b=fixtures();a["db.ktra"][0]["Kết quả"]="Khác"
        with self.assertRaisesRegex(RuntimeError,"V198_SOURCE_FIELD_DRIFT"):
            build(a,b)
    def test_duplicate_source_id(self):
        a,b=fixtures()
        a["db.ktra"][1]["ID"]=1
        with self.assertRaisesRegex(RuntimeError,"V198_SOURCE_DUP"):
            build(a,b)
    def test_missing_source_id(self):
        a,b=fixtures();a["db.ktra"][0]["ID"]=""
        with self.assertRaisesRegex(RuntimeError,"V198_SOURCE_COUNT"):
            build(a,b)
    def test_hold_cannot_be_promoted(self):
        a,b=fixtures()
        b["rows"][0]["approved_for_update"]=True
        with self.assertRaisesRegex(RuntimeError,"V198_WRITE_PROVENANCE"):
            build(a,b)
    def test_version_3_requires_extra_provenance(self):
        a,b=fixtures();b["rows"][6]["decision"]="HOLD_SEMANTIC_MAPPING_AND_EXECUTION_PROVENANCE"
        with self.assertRaisesRegex(RuntimeError,"V198_HOLD_REASON"):
            build(a,b)
    def test_version_drift(self):
        a,b=fixtures();b["rows"][0]["observed_outcome_version"]=4
        with self.assertRaisesRegex(RuntimeError,"V198_VERSION"):
            build(a,b)
    def test_duplicate_cohort_id(self):
        a,b=fixtures();b["rows"][1]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V198_SOURCE_OWNER"):
            build(a,b)
    def test_missing_verification_contract(self):
        a,b=fixtures();b["semantic_mapping_adjudicated"]=True
        with self.assertRaisesRegex(RuntimeError,"V198_V197_CONTRACT"):
            build(a,b)
    def test_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V198_NEGATIVE"):
            gate(False,"NEGATIVE")

if __name__=="__main__":
    unittest.main()
