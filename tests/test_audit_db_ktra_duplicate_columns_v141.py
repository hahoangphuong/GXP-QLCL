"""V141 coordinate regression; no workbook or DB writes."""
import json
import pytest
from tools.audit_db_ktra_duplicate_columns_v141 import HEADERS,classify,literal,private_write

@pytest.mark.parametrize("h,v,name",[
    (45903,None,"H_ONLY"),(45903,45945,"H_AND_V"),
    (None,45945,"V_ONLY"),(None,None,"NEITHER")])
def test_source_classes(h,v,name):
    row=classify({8:h,19:45940,22:v},{"Ngày nộp":literal(v)})
    assert row["class"]==name
    assert row["historical_write_authorized"] is False
    assert row["capa1"] is not None

@pytest.mark.parametrize("bad",["2024-01-01","0","invalid","2025-09-03"])
def test_mismatched_frozen_v1_rejected(bad):
    with pytest.raises(ValueError,match="V141_V1_LAST_COLUMN_DRIFT"):
        classify({8:45903,22:45945},{"Ngày nộp":bad})

def test_true_columns_and_excel_date():
    assert HEADERS=={"Ngày nộp":(8,19,22),"Ngày T. định":(20,23),
                     "Thẩm định HSĐK":(38,46),"Cấp CC":(44,53),"Cấp ĐĐK":(45,54)}
    assert literal(45903)=="2025-09-03"
    assert literal("2025-09-03 00:00:00+00:00")=="2025-09-03"

def test_private_exclusive_file(tmp_path):
    private=tmp_path/"private";private.mkdir(mode=0o700)
    target=private/"records.json"
    private_write(target,{"historical_write_authorized":False},[{"legacy_inspection_id":1455}])
    assert target.stat().st_mode&0o077==0
    assert json.loads(target.read_text())["migration_authorized"] is False
    with pytest.raises(ValueError,match="V141_PRIVATE_OUTPUT"):
        private_write(target,{},[])

def test_shared_dir_not_allowed(tmp_path):
    shared=tmp_path/"shared";shared.mkdir(mode=0o755)
    with pytest.raises(ValueError,match="V141_PRIVATE_OUTPUT"):
        private_write(shared/"file.json",{},[])
