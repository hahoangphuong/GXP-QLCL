"""V196 root-cause forensic gates; no database mutations."""
import unittest
from tools.forensic_legacy_copy_rootcause_v196 import (
    extract_writer,check_v195,analyze_copy,gate,OLD_CREATED,OLD_UPDATED
)

BUGGY_CODE='''
FIELD_ALIASES = {"assessment_result":{"Kết quả","Káº¿t quáº£"}}
def import_case(row):
    a_expected=_ensure_single_child(model=CaseAssessment,expected_fields={"assessment_result":row.get("assessment_result") or None})
    o_expected=_ensure_single_child(model=InspectionOutcome,expected_fields={"outcome_result":row.get("assessment_result") or None})
    aa=CaseAssessment(assessment_result=row.get("assessment_result") or None)
    oo=InspectionOutcome(outcome_result=row.get("assessment_result") or None)
'''
FIXED_CODE='''
FIELD_ALIASES = {"assessment_result":{"Kết quả"},"outcome_result":{"Đ. giá"}}
def import_case(row):
    a_expected=_ensure_single_child(model=CaseAssessment,expected_fields={"assessment_result":row.get("assessment_result") or None})
    o_expected=_ensure_single_child(model=InspectionOutcome,expected_fields={"outcome_result":row.get("outcome_result") or None})
    aa=CaseAssessment(assessment_result=row.get("assessment_result") or None)
    oo=InspectionOutcome(outcome_result=row.get("outcome_result") or None)
'''
def report195():
    return {"schema":"gxp-v195-importer-chronology/no-write/v1",
      "database_writes":0,"write_authorizations":0,"import_receipt_proven":False,
      "chronology":{"code_snapshots_as_of_dates":[
          {"event":"OUTCOME_CREATED_2026_09_09","git_history_commit":OLD_CREATED},
          {"event":"OUTCOME_UPDATED_2026_09_13","git_history_commit":OLD_UPDATED}]}}

def report192():
    shapes=(["GRADE"]*528+["KH_DAT"]*19+["REMEDIATION"]*7+["OTHER"])
    conflict=[]
    for n,shape in enumerate(shapes,1):
        conflict.append({"legacy_id":n,"source_category":shape,
             "case_id":str(n),"outcome_id":str(n),"outcome_version":2,
             "legacy_assessment":"Đạt","current_assessment":"Đạt",
             "current_outcome":"Đạt","legacy_grade":"B",
             "source_at_original_import_proven":False,
             "overwrite_authorized":False})
    holds=[{"legacy_id":k} for k in range(556,562)]
    return {"schema":"gxp-v192-owner-copy-evidence/read-only/v1",
      "database_writes":0,"fields_approved_for_write":0,
      "conflicts_with_copy_signature":555,"complex_text_held":6,
      "conflict_rows":conflict,"complex_held_rows":holds}

class V196Tests(unittest.TestCase):
    def test_two_wrong_owner_writers_detected(self):
        x=extract_writer(BUGGY_CODE)
        self.assertTrue(x["shared_field_to_both_models"])
        self.assertFalse(x["legacy_outcome_alias_present"])
    def test_corrected_outcome_writer_must_fail(self):
        with self.assertRaisesRegex(RuntimeError,"V196_OUTCOME_EXPECTED_FIELDS"):
            extract_writer(FIXED_CODE)
    def test_missing_case_assessment_writer_fails(self):
        with self.assertRaisesRegex(RuntimeError,"V196_CASE_ASSESSMENT_WRITER"):
            extract_writer(BUGGY_CODE.replace(
               'CaseAssessment(assessment_result=row.get("assessment_result") or None)',
               'CaseAssessment(assessment_result=row.get("other") or None)'))
    def test_missing_source_alias_fails(self):
        with self.assertRaisesRegex(RuntimeError,"V196_KET_QUA_ALIAS"):
            extract_writer(BUGGY_CODE.replace('"Kết quả"','"Wrong"'))
    def test_expected_fields_also_copies_wrong_owner(self):
        x=extract_writer(BUGGY_CODE)
        self.assertTrue(x["both_existing_and_new_paths_verified"])
    def test_mixed_new_and_existing_paths_block(self):
        wrong=BUGGY_CODE.replace(
            '"outcome_result":row.get("assessment_result") or None',
            '"outcome_result":row.get("outcome_result") or None')
        with self.assertRaisesRegex(RuntimeError,"V196_OUTCOME_EXPECTED_FIELDS"):
            extract_writer(wrong)
    def test_duplicate_owner_paths_block(self):
        wrong=BUGGY_CODE.replace(
            '    oo=InspectionOutcome(outcome_result=row.get("assessment_result") or None)',
            '    extra=_ensure_single_child(model=InspectionOutcome,expected_fields={"outcome_result":row.get("assessment_result") or None})\n    oo=InspectionOutcome(outcome_result=row.get("assessment_result") or None)')
        with self.assertRaisesRegex(RuntimeError,"V196_OUTCOME_EXPECTED_FIELDS"):
            extract_writer(wrong)
    def test_unrelated_dict_does_not_count_as_expected_fields(self):
        extra=BUGGY_CODE.replace("def import_case(row):",
            'OTHER_MAP={"outcome_result":"anything","assessment_result":"anything"}\ndef import_case(row):')
        self.assertTrue(extract_writer(extra)["both_existing_and_new_paths_verified"])
    def test_wrong_model_expected_fields_rejected(self):
        wrong=BUGGY_CODE.replace(
            'model=InspectionOutcome,expected_fields=',
            'model=CaseAssessment,expected_fields=')
        with self.assertRaisesRegex(RuntimeError,"V196_ASSESSMENT_EXPECTED_FIELDS"):
            extract_writer(wrong)
    def test_555_match_historical_writer(self):
        r=analyze_copy(report192())
        self.assertEqual(r["copy_signature_count"],555)
        self.assertEqual(r["held_complex_count"],6)
        self.assertEqual(r["source_shapes"],{
          "GRADE":528,"KH_DAT":19,"REMEDIATION":7,"OTHER":1})
        self.assertFalse(r["private_copy_rows"][0]["overwrite_authorized"])
    def test_current_grade_conflict_must_exist(self):
        p=report192()
        p["conflict_rows"][0]["legacy_grade"]="Đạt"
        with self.assertRaisesRegex(RuntimeError,"V196_GRADE_CONFLICT"):
            analyze_copy(p)
    def test_assessment_copy_signature_must_hold(self):
        p=report192()
        p["conflict_rows"][0]["current_assessment"]="B"
        with self.assertRaisesRegex(RuntimeError,"V196_COPY_SIGNATURE"):
            analyze_copy(p)
    def test_protected_six_do_not_overlap(self):
        p=report192()
        p["complex_held_rows"][0]["legacy_id"]=1
        with self.assertRaisesRegex(RuntimeError,"V196_HELD_PROTECTION"):
            analyze_copy(p)
    def test_old_v195_requires_receipt_unproven(self):
        p=report195()
        p["import_receipt_proven"]=True
        with self.assertRaisesRegex(RuntimeError,"V196_V195_CONTRACT"):
            check_v195(p)
    def test_old_v195_commit_date_pins(self):
        p=report195()
        self.assertTrue(check_v195(p))
        p["chronology"]["code_snapshots_as_of_dates"][0]["git_history_commit"]="bad"
        with self.assertRaisesRegex(RuntimeError,"V196_GIT_DATE_DRIFT"):
            check_v195(p)
    def test_no_approval_without_source_proof(self):
        p=report192()
        p["conflict_rows"][0]["overwrite_authorized"]=True
        with self.assertRaisesRegex(RuntimeError,"V196_WRITE_DENIAL"):
            analyze_copy(p)
    def test_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,"V196_TEST"):
            gate(False,"TEST")

if __name__=="__main__":
    unittest.main()
