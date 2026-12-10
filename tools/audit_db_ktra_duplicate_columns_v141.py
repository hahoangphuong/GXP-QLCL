"""V141 independent XLSB/V1 coordinate reconciliation, offline read-only."""
from __future__ import annotations
import argparse,json,re,sys
from collections import Counter
from datetime import date,timedelta
from hashlib import sha256
from pathlib import Path
from pyxlsb import open_workbook

WORKBOOK_SHA="c12537ea5a5c9f470e42fb5bdbe214f36983e310fceac7c560ad38885209fe3d"
V1_SHA="b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"
HEADERS={"Ngày nộp":(8,19,22),"Ngày T. định":(20,23),"Thẩm định HSĐK":(38,46),"Cấp CC":(44,53),"Cấp ĐĐK":(45,54)}
EXPECTED={"H_ONLY":851,"H_AND_V":169,"V_ONLY":10,"NEITHER":503}

def require(ok,label):
    if not ok: raise ValueError("BLOCKED=V141_"+label)

def populated(v):
    return v is not None and str(v).strip() not in ("","-","???","\\")

def literal(v):
    if v is None:return ""
    if isinstance(v,(int,float)) and not isinstance(v,bool):
        if v==int(v) and 1<=v<=2958465:
            return (date(1899,12,30)+timedelta(days=int(v))).isoformat()
        return str(v)
    s=str(v).strip()
    if re.match(r"^\d{4}-\d\d-\d\d(?:$|[ T])",s):return s[:10]
    m=re.fullmatch(r"(\d\d?)[/-](\d\d?)[/-](\d{4})",s)
    return date(int(m[3]),int(m[2]),int(m[1])).isoformat() if m else s

def legacy_id(v):
    if isinstance(v,bool):return None
    if isinstance(v,(int,float)) and v>0 and v==int(v):return int(v)
    if isinstance(v,str) and re.fullmatch(r"[0-9]+(?:\.0+)?",v.strip()):
        n=int(v.split(".")[0]);return n if n>0 else None
    return None

def classify(source,old):
    h,s,v=(source.get(i) for i in (8,19,22))
    require(literal(v)==literal(old.get("Ngày nộp","")),"V1_LAST_COLUMN_DRIFT")
    hv,vv=populated(h),populated(v)
    name="H_AND_V" if hv and vv else "H_ONLY" if hv else "V_ONLY" if vv else "NEITHER"
    return {"class":name,"registration":literal(h) if hv else None,
            "capa1":literal(s) if populated(s) else None,
            "capa2":literal(v) if vv else None,
            "historical_write_authorized":False}

def audit(workbook,v1):
    require(sha256(workbook.read_bytes()).hexdigest()==WORKBOOK_SHA,"WORKBOOK_SHA")
    require(sha256(v1.read_bytes()).hexdigest()==V1_SHA,"V1_SHA")
    source={};seen_header=False
    with open_workbook(workbook) as wb,wb.get_sheet("db.ktra") as sheet:
        for cells in sheet.rows(sparse=True):
            raw={c.c+1:c.v for c in cells}
            number=cells[0].r+1 if cells else 0
            if number==4:
                require(raw.get(1)=="ID","HEADER")
                for title,positions in HEADERS.items():
                    require(tuple(i for i,v in raw.items() if v==title)==positions,"HEADER_POSITIONS")
                seen_header=True
            if number<=4:continue
            ident=legacy_id(raw.get(1))
            if ident is None:continue
            require(ident not in source,"SOURCE_DUPLICATE_ID")
            source[ident]=(number,raw)
    require(seen_header and len(source)==1533,"SOURCE_COHORT")
    rows=json.loads(v1.read_text(encoding="utf-8"))["db.ktra"]
    old={}
    for row in rows:
        ident=legacy_id(row.get("ID"))
        if ident is None:continue
        require(ident not in old,"V1_DUPLICATE_ID")
        old[ident]=row
    require(set(old)==set(source),"ID_SET")
    classes=Counter();worklist=[]
    for ident,(row_number,raw) in sorted(source.items()):
        frozen=old[ident]
        require(str(row_number)==str(frozen.get("__excel_row_number")),"PHYSICAL_ROW")
        item=classify(raw,frozen)
        classes[item["class"]]+=1
        if item["class"]!="NEITHER":
            worklist.append({"legacy_inspection_id":ident,"source_row":row_number,**item})
    require(dict(classes)==EXPECTED,"CATEGORY_COUNTS")
    report={"schema":"gxp-ktra-source-coordinate/v141","workbook_sha256":WORKBOOK_SHA,
            "frozen_v1_sha256":V1_SHA,"case_count":len(source),
            "classes":dict(sorted(classes.items())),"submission_present":1020,
            "reconciliation_count":len(worklist),"automatic_repairs":0,
            "historical_write_authorized":False,"database_mutated":False}
    return report,worklist

def private_write(path,report,worklist):
    require(path.parent.is_dir() and path.parent.stat().st_mode&0o077==0
            and not path.is_symlink() and not path.exists(),"PRIVATE_OUTPUT")
    with path.open("x",encoding="utf-8") as file:
        json.dump({"schema":"gxp-private-coordinate-worklist/v141","report":report,
                   "rows":worklist,"migration_authorized":False},file,
                  ensure_ascii=False,indent=2)
    path.chmod(0o600)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workbook",type=Path,required=True)
    p.add_argument("--frozen-v1",type=Path,required=True)
    p.add_argument("--private-output",type=Path)
    args=p.parse_args()
    try:
        report,rows=audit(args.workbook,args.frozen_v1)
        if args.private_output:private_write(args.private_output,report,rows)
    except Exception as exc:
        s=str(exc)
        print(s if s.startswith("BLOCKED=V141_") else
              "BLOCKED=V141_"+type(exc).__name__,file=sys.stderr)
        return 2
    print(json.dumps(report,indent=2,sort_keys=True))
    return 0

if __name__=="__main__":raise SystemExit(main())
