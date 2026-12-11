"""V207 guards against treating collided headers as business approval."""
import unittest
from datetime import datetime,date,timezone
from tools.audit_legacy_duplicate_header_risk_v207 import (
    classify,parse_source_date,fnv1a,gate, SOURCE_HASHES, SOURCE_METRICS
)

class V207Tests(unittest.TestCase):
    def test_date_roundtrip(self):
        self.assertEqual(parse_source_date("2025-09-03 00:00:00+00:00"),"2025-09-03")
    def test_missing_source(self):
        for value in (None,"","-"):
            self.assertIsNone(parse_source_date(value))
    def test_unknown_source_not_parsed_as_date(self):
        self.assertEqual(parse_source_date("25/03/2020 và 17/08/2020"),"UNPARSEABLE")
    def test_invalid_iso_not_parsed(self):
        self.assertEqual(parse_source_date("2025-99-03"),"UNPARSEABLE")
    def test_source_collision_digest_known(self):
        self.assertEqual(SOURCE_HASHES["Ngày nộp"],"f5f09ea9")
        self.assertEqual(SOURCE_METRICS["total_distinct_at_risk"],1030)
    def test_readonly_coincidence_not_proof(self):
        source={1:{"Ngày nộp":"2025-09-03 00:00:00+00:00"}}
        rows=[{"legacy_inspection_id":1,"case_id":"case1",
              "submitted_on":datetime(2025,9,3,tzinfo=timezone.utc),
              "capa2_submitted_on":date(2025,9,3),"application_id":"a1",
              "application_row_version":2}]
        count,details=classify(source,rows)
        self.assertEqual(count["APP_MATCHES_FROZEN_CAPA2_NOT_PROOF"],1)
        self.assertFalse(details[0]["historical_import_causality_proven"])
        self.assertFalse(details[0]["update_authorized"])
    def test_capa2_owner_collision_signaled(self):
        source={1:{"Ngày nộp":"2025-09-03 00:00:00+00:00"}}
        rows=[{"legacy_inspection_id":1,"case_id":"case1",
              "submitted_on":None,"capa2_submitted_on":date(2025,9,3)}]
        count,_=classify(source,rows)
        self.assertEqual(count["CAPA2_OWNER_DATE_MATCHES_FROZEN"],1)
        self.assertEqual(count["FROZEN_CAPA2_APP_MISSING"],1)
    def test_app_value_from_other_source(self):
        source={1:{"Ngày nộp":""}}
        count,_=classify(source,[{"legacy_inspection_id":1,
            "case_id":"c1","submitted_on":date(2025,9,3),
            "capa2_submitted_on":None}])
        self.assertEqual(count["APP_PRESENT_FROZEN_CAPA2_MISSING"],1)
    def test_frozen_no_date_no_app(self):
        source={1:{"Ngày nộp":"-"}}
        count,_=classify(source,[{"legacy_inspection_id":1,
            "case_id":"c1","submitted_on":None,"capa2_submitted_on":None}])
        self.assertEqual(count["APP_MISSING_AND_FROZEN_CAPA2_MISSING"],1)
    def test_outcome_has_different_date(self):
        source={1:{"Ngày nộp":"2025-09-03 00:00:00+00:00"}}
        count,_=classify(source,[{"legacy_inspection_id":1,
            "case_id":"c1","submitted_on":date(2025,9,4),
            "capa2_submitted_on":None}])
        self.assertEqual(count["APP_DIFFERS_FROM_CAPA2"],1)
    def test_duplicate_db_case_rejected(self):
        source={1:{"Ngày nộp":""}}
        data=[{"legacy_inspection_id":1,"case_id":"c1"}]*2
        with self.assertRaisesRegex(RuntimeError,"V207_CASE_JOIN"):
            classify(source,data)
    def test_missing_source_case_is_not_counted_as_match(self):
        count,details=classify({},[{"legacy_inspection_id":1,"case_id":"c1"}])
        self.assertEqual(count["CASE_NO_FROZEN_SOURCE"],1)
        self.assertEqual(details,[])
    def test_missing_integer_key_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"V207_CASE_JOIN"):
            classify({1:{"Ngày nộp":""}},[{"legacy_inspection_id":"1","case_id":"c"}])
    def test_non_crypto_digest_does_not_grant_write(self):
        self.assertEqual(fnv1a(""),"811c9dc5")
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V207_TEST"):
            gate(False,"TEST")

if __name__=="__main__":unittest.main()
