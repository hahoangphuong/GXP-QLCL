"""V193 isolated source-owner temporal forensic boundary tests."""
import unittest
from datetime import datetime, timezone
from tools.forensic_legacy_owner_origin_v193 import timeline, gate

def fixture():
    t=datetime(2026,9,24,tzinfo=timezone.utc)
    rows=[]
    protected=[]
    for n in range(1,1500):
        rows.append({"legacy_inspection_id":n,
          "case_id":str(n),"outcome_id":str(n),
          "assessment_id":"a"+str(n),
          "assessment_version":3,"outcome_version":2,
          "assessment_created_at":t,"assessment_updated_at":t,
          "outcome_created_at":t,"outcome_updated_at":t})
        if n<=555:
            protected.append({"legacy_id":n,"case_id":str(n),
             "outcome_id":str(n),"outcome_version":2,
             "legacy_grade":"A","current_outcome":"Đạt"})
    # exactly 1496 live row baseline
    return rows[:1496],protected

class V193Tests(unittest.TestCase):
    def test_full_cohort(self):
        rows,protected=fixture()
        summary,out=timeline(rows,protected)
        self.assertEqual(len(out),555)
        self.assertTrue(any(x["dimension"]=="OUTCOME_CREATED_DAY"
           and x["value"]=="2026-09-24" and x["count"]==555 for x in summary))
        self.assertTrue(all(x["write_authorized"] is False for x in out))
    def test_wrong_live_population(self):
        rows,protected=fixture()
        with self.assertRaisesRegex(RuntimeError,"V193_TIMESTAMP_POPULATION"):
            timeline(rows[:-1],protected)
    def test_case_owner_mismatch(self):
        rows,protected=fixture()
        protected[0]["outcome_id"]="wrong"
        with self.assertRaisesRegex(RuntimeError,"V193_TIMESTAMP_OWNER_DRIFT"):
            timeline(rows,protected)
    def test_missing_timestamp(self):
        rows,protected=fixture()
        rows[0]["outcome_updated_at"]=None
        with self.assertRaisesRegex(RuntimeError,"V193_TIMESTAMPS_MISSING"):
            timeline(rows,protected)
    def test_duplicate_live_ids(self):
        rows,protected=fixture()
        rows[1]["legacy_inspection_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V193_TIMESTAMP_DUPLICATE"):
            timeline(rows,protected)
    def test_gate(self):
        with self.assertRaisesRegex(RuntimeError,"V193_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
