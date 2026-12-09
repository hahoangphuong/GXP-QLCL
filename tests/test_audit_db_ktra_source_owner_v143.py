"""Synthetic source-to-owner parity tests, no runtime/database access."""
import copy
from datetime import date
import pytest
from tools.audit_db_ktra_source_owner_v143 import (
    category, inspection_category, compare_source_owner, EXPECTED_SOURCE_IDS,
)

@pytest.mark.parametrize("source,observed,label",[
    (None,None,"EMPTY_BOTH"),
    ("-",None,"EMPTY_BOTH"),
    (None,date(2025,9,3),"SOURCE_EMPTY_CANONICAL_PRESENT_REVIEW"),
    ("2025-09-03",None,"SOURCE_PRESENT_CANONICAL_MISSING"),
    ("2025-09-03",date(2025,9,3),"EXACT"),
    ("2025-09-03",date(2025,9,4),"DIFFERENT_REVIEW"),
])
def test_submission_outcomes(source,observed,label):
    assert category(source,observed)==label

@pytest.mark.parametrize("start,end,label",[
    (date(2025,10,15),date(2025,10,17),"EXACT_SINGLE_PERIOD"),
    (date(2025,10,17),None,"SOURCE_END_AS_SCALAR_START_REVIEW"),
    (date(2025,10,15),None,"SOURCE_SINGLE_PERIOD_DIFFERS_REVIEW"),
])
def test_period_source_is_not_capa_date(start,end,label):
    assert inspection_category("15-17/10/2025",{
        "inspected_on":start,"inspected_to_on":end})==label

def _source():
    return [{"legacy_inspection_id":i,"legacy_site_id":2,
             "submitted_on":"2025-09-03","assessed_on":"2025-10-06",
             "assessment_result":"Đạt","outcome_result":"A",
             "source_inspection_period":"15-17/10/2025",
             "excel_row_number":i+6} for i in range(1,EXPECTED_SOURCE_IDS+1)]

def _owner(ident=1455,site=2):
    return {"legacy_inspection_id":ident,"case_id":"case-1455",
            "legacy_site_id":site,"case_application_id":"app",
            "case_assessment_id":"assessment","inspection_outcome_id":"outcome",
            "submitted_on":date(2025,9,3),
            "assessed_on":date(2025,10,6),
            "assessment_result":"Đạt","outcome_result":"A",
            "inspected_on":date(2025,10,17),"inspected_to_on":None}

def test_joined_source_owner_and_separate_outcome_fields():
    result,details=compare_source_owner(_source(),[_owner()])
    assert result["source_ids"]==EXPECTED_SOURCE_IDS
    assert result["canonical_cases"]==1
    assert result["classifications"]["OWNER:CASE_MISSING"]==EXPECTED_SOURCE_IDS-1
    assert result["classifications"]["OWNER:JOIN_MATCH"]==1
    assert result["classifications"]["submitted_on:EXACT"]==1
    assert result["classifications"]["assessed_on:EXACT"]==1
    assert result["classifications"]["assessment_result:EXACT"]==1
    assert result["classifications"]["outcome_result:EXACT"]==1
    assert result["classifications"]["inspection_period:SOURCE_END_AS_SCALAR_START_REVIEW"]==1
    assert result["historical_writes_authorized"]==0
    assert not result["database_mutated"]
    assert details[1454]["comparisons"]["submitted_on"]=="EXACT"

def test_site_identity_drift_blocks_all_field_comparisons():
    result,details=compare_source_owner(_source(),[_owner(site=3)])
    assert result["classifications"]["OWNER:SITE_MISMATCH"]==1
    assert not any(k.startswith("submitted_on:") for k in result["classifications"])
    assert details[1454]["status"]=="SITE_MISMATCH"

@pytest.mark.parametrize("mutation,code",[
    ("duplicate_source","SOURCE_IDENTITY"),
    ("missing_source","SOURCE_POPULATION"),
    ("duplicate_target","CANONICAL_OWNER_CARDINALITY"),
    ("unrelated_target","UNEXPECTED_CANONICAL_ID"),
])
def test_bad_population_blocks(mutation,code):
    source=_source();targets=[_owner()]
    if mutation=="duplicate_source":source[0]["legacy_inspection_id"]=1455
    if mutation=="missing_source":source.pop()
    if mutation=="duplicate_target":targets.append(copy.deepcopy(targets[0]))
    if mutation=="unrelated_target":targets[0]["legacy_inspection_id"]=99999
    with pytest.raises(ValueError,match="BLOCKED=V143_"+code):
        compare_source_owner(source,targets)

@pytest.mark.parametrize("raw,observed,expected", [
    (41501, date(2013,8,15), "EXACT_SINGLE_PERIOD"),
    (41501.0, date(2013,8,15), "EXACT_SINGLE_PERIOD"),
    (0, None, "SOURCE_UNRESOLVED"),
    (41501.5, None, "SOURCE_UNRESOLVED"),
])
def test_v143_excel_serial_inspection_day(raw, observed, expected):
    assert inspection_category(raw, {"inspected_on": observed,
                                     "inspected_to_on": observed}) == expected
