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

@pytest.mark.parametrize("rows,verdict",[
 ([], "CHILDREN_MISSING"),
 ([{"ordinal":1,"started_on":date(2025,10,15),"ended_on":date(2025,10,17)}],"ORDERED_CHILDREN_EXACT"),
 ([{"ordinal":1,"started_on":date(2025,10,16),"ended_on":date(2025,10,17)}],"CHILD_CONTENT_DIFFERENT"),
 ([{"ordinal":1,"started_on":date(2025,10,15),"ended_on":date(2025,10,17)},
   {"ordinal":2,"started_on":date(2025,10,18),"ended_on":date(2025,10,19)}],"CHILD_COUNT_DIFFERENT"),
])
def test_visit_children(rows,verdict):
    from tools.audit_db_ktra_source_owner_v143 import segment_category
    assert segment_category("15-17/10/2025",rows)==verdict

def test_scalar_match_does_not_prove_children():
    row=_owner()
    row["inspected_on"]=date(2025,10,15)
    row["inspected_to_on"]=date(2025,10,17)
    summary,details=compare_source_owner(_source(),[row],segment_rows=[])
    assert summary["classifications"]["inspection_children:CHILDREN_MISSING"]==1
    assert details[1454]["visit_parity_confirmed"] is False

def test_matching_scalar_and_child_prove_single_visit():
    row=_owner()
    row["inspected_on"]=date(2025,10,15)
    row["inspected_to_on"]=date(2025,10,17)
    children=[{"inspection_outcome_id":"outcome","ordinal":1,
               "started_on":date(2025,10,15),"ended_on":date(2025,10,17)}]
    summary,details=compare_source_owner(_source(),[row],segment_rows=children)
    assert summary["classifications"]["inspection_children:ORDERED_CHILDREN_EXACT"]==1
    assert details[1454]["visit_parity_confirmed"] is True

def test_multivisit_child_order():
    from tools.audit_db_ktra_source_owner_v143 import segment_category
    children=[{"ordinal":1,"started_on":date(2025,10,15),"ended_on":date(2025,10,16)},
              {"ordinal":2,"started_on":date(2025,10,20),"ended_on":date(2025,10,21)}]
    assert segment_category("15-16/10/2025; 20-21/10/2025",children)=="ORDERED_CHILDREN_EXACT"
    children[1]["started_on"]=date(2025,10,19)
    assert segment_category("15-16/10/2025; 20-21/10/2025",children)=="CHILD_CONTENT_DIFFERENT"

@pytest.mark.parametrize("children",[
 [{"inspection_outcome_id":"outcome","ordinal":1},{"inspection_outcome_id":"outcome","ordinal":1}],
 [{"inspection_outcome_id":"outcome","ordinal":2},{"inspection_outcome_id":"outcome","ordinal":1}],
])
def test_invalid_child_ordinals_rejected(children):
    with pytest.raises(ValueError,match="BLOCKED=V143_CHILD_ORDER_INVALID"):
        compare_source_owner(_source(),[_owner()],segment_rows=children)

def test_multivisit_with_empty_scalars_can_be_full_source_parity():
    from tools.audit_db_ktra_source_owner_v143 import segment_category
    raw="15-16/10/2025; 20-21/10/2025"
    row=_owner()
    row["inspected_on"]=None
    row["inspected_to_on"]=None
    assert inspection_category(raw,row)=="MULTIVISIT_SCALARS_EMPTY"
    assert inspection_category(raw,{"inspected_on":date(2025,10,15),"inspected_to_on":None})=="MULTIVISIT_SCALARS_PRESENT_REVIEW"
    visits=[{"ordinal":1,"started_on":date(2025,10,15),"ended_on":date(2025,10,16)},
            {"ordinal":2,"started_on":date(2025,10,20),"ended_on":date(2025,10,21)}]
    assert segment_category(raw,visits)=="ORDERED_CHILDREN_EXACT"


def test_full_multivisit_case_with_ordered_children():
    src=_source()
    src[1454]["source_inspection_period"]="15-16/10/2025; 20-21/10/2025"
    row=_owner()
    row["inspected_on"]=None
    row["inspected_to_on"]=None
    visits=[{"inspection_outcome_id":"outcome","ordinal":1,
             "started_on":date(2025,10,15),"ended_on":date(2025,10,16)},
            {"inspection_outcome_id":"outcome","ordinal":2,
             "started_on":date(2025,10,20),"ended_on":date(2025,10,21)}]
    summary,detail=compare_source_owner(src,[row],segment_rows=visits)
    assert summary["classifications"]["inspection_period:MULTIVISIT_SCALARS_EMPTY"]==1
    assert summary["classifications"]["inspection_children:ORDERED_CHILDREN_EXACT"]==1
    assert detail[1454]["visit_parity_confirmed"] is True

@pytest.mark.parametrize("raw,wanted",[
    ("2025-09-03",("2025-09-03",False)),
    (None,(None,False)),
    ("-",(None,False)),
    ("12-01-2018\\n22-01-2018",(None,True)),
    ("13/01/216",(None,True)),
    (45903,(None,True)),
])
def test_v145_strict_source_date(raw,wanted):
    from tools.audit_db_ktra_source_owner_v143 import source_calendar_date
    assert source_calendar_date(raw)==wanted

@pytest.mark.parametrize("raw,actual,expected",[
    ("2025-09-03",date(2025,9,3),"EXACT"),
    ("12-01-2018\\n22-01-2018",None,"SOURCE_DATE_UNRESOLVED_REVIEW"),
    ("13/01/216",None,"SOURCE_DATE_UNRESOLVED_REVIEW"),
    ("-",date(2025,9,3),"SOURCE_EMPTY_CANONICAL_PRESENT_REVIEW"),
])
def test_v145_date_comparison_does_not_guess(raw,actual,expected):
    from tools.audit_db_ktra_source_owner_v143 import calendar_date_category
    assert calendar_date_category(raw,actual)==expected

def test_v145_ambiguous_date_in_source_owner_remains_review():
    source=_source()
    source[1454]["submitted_on"]="12-01-2018\\n22-01-2018"
    summary,details=compare_source_owner(source,[_owner()])
    assert summary["classifications"]["submitted_on:SOURCE_DATE_UNRESOLVED_REVIEW"]==1
    assert summary["source_date_unresolved"]=={"submitted_on":1}
    assert details[1454]["comparisons"]["submitted_on"]=="SOURCE_DATE_UNRESOLVED_REVIEW"
