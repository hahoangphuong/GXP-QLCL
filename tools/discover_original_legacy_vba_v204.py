"""V204 — locate and independently fingerprint original private VBA source.

Searches ONLY explicit local roots. No network, DB, Git mutation, or approvals.
The tool does NOT assume a filename, mention in documentation, or VBA control
presence proves historical workbook version or an executed database import.
Private report includes file paths and minimal matching lines; terminal aggregate only.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import zipfile

SCHEMA="gxp-v204-vba-source-provenance/local-read-only/v1"
SKIP_DIR={".git",".venv","venv","node_modules","__pycache__",
          ".cache","site-packages","dist","build","logs"}
VBA_SUFFIX={".frm",".bas",".cls"}
ARCHIVE_SUFFIX={".zip"}
WORKBOOK_SUFFIX={".xlsm",".xlsb",".xlsx",".xls",".mdb",".accdb"}
CONTROL_NAMES=("edDKKetqua","edKTKetqua","edDanhgiaCuoi")
BINDING_TOKENS=("SetDataControl","DataKTCl","ColDB_DGiaC_Ktra")
MAX_FILE=64*1024*1024
MAX_MEMBER=4*1024*1024
MAX_FILES=60000
MAX_HITS=100
MAX_LINES=6000

def gate(condition,code):
    if not condition:
        raise RuntimeError("BLOCKED=V204_"+code)

def fingerprint_stream(path):
    h=sha256()
    with path.open("rb") as handle:
        while True:
            data=handle.read(1024*1024)
            if not data: break
            h.update(data)
    return h.hexdigest()

def decode_vba(raw):
    # Latin-1 guarantees a text rendering of historical VBA exports while
    # correctly preserving all ASCII identifiers/control coordinates.
    return raw.decode("utf-8-sig") if _utf8(raw) else raw.decode("latin-1")

def _utf8(raw):
    try: raw.decode("utf-8-sig");return True
    except UnicodeDecodeError:return False

def inspect_vba(raw,source_label):
    gate(len(raw)<=MAX_MEMBER,"VBA_TOO_LARGE")
    source=decode_vba(raw)
    lines=source.splitlines()
    gate(len(lines)<=MAX_LINES,"VBA_LINES")
    named={name:[] for name in (*CONTROL_NAMES,*BINDING_TOKENS)}
    for n,line in enumerate(lines,1):
        for name in named:
            if re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",line,re.IGNORECASE):
                named[name].append(n)
    # Bounded context for reviewer; no other source contents emitted.
    evidence=[]
    for name,nums in named.items():
        for n in nums[:MAX_HITS]:
            line=lines[n-1]
            evidence.append({"term":name,"line":n,
                "excerpt":line[:180],"excerpt_truncated":len(line)>180})
    # Control presence is a useful forensic clue, not an exact numeric
    # binding: DataKTCl mappings can be indirect and require human reading.
    return {"source":source_label,
      "sha256":sha256(raw).hexdigest(),
      "byte_size":len(raw),
      "line_count":len(lines),
      "controls_present":sorted(n for n in CONTROL_NAMES if named[n]),
      "binding_symbols_present":sorted(n for n in BINDING_TOKENS if named[n]),
      "evidence_lines":sorted(evidence,key=lambda x:(x["line"],x["term"])),
      "control_presence_proven":all(named[n] for n in CONTROL_NAMES),
      "column_12_17_28_bindings_proven":False,
      "source_version_at_import_proven":False,
      "original_import_executed_proven":False,
      "business_owner_approved":False}

def scan(roots):
    gate(roots and len(roots)<=6,"ROOT_COUNT")
    items=[];counts=Counter();seen=set(); scanned=0
    for root in roots:
        gate(root.is_dir() and not root.is_symlink(),"ROOT")
        for base,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=[x for x in dirs
                 if x not in SKIP_DIR
                 and not (Path(base)/x).is_symlink()]
            for filename in names:
                scanned+=1
                gate(scanned<=MAX_FILES,"SCAN_FILE_LIMIT")
                path=Path(base)/filename
                if path.is_symlink(): continue
                suffix=path.suffix.lower()
                if suffix not in VBA_SUFFIX|ARCHIVE_SUFFIX|WORKBOOK_SUFFIX:continue
                try:
                    st=path.stat()
                    if not stat.S_ISREG(st.st_mode):continue
                    identity=(st.st_dev,st.st_ino)
                    if identity in seen: continue
                    seen.add(identity)
                    if st.st_size>MAX_FILE:
                        counts["OVERSIZE_CANDIDATE"]+=1
                        continue
                    digest=fingerprint_stream(path)
                    entry={"path":str(path),"file_sha256":digest,
                           "size":st.st_size,"kind":suffix,
                           "candidate_not_approved":True}
                    if suffix in VBA_SUFFIX:
                        try:
                            entry["vba"]=inspect_vba(path.read_bytes(),str(path))
                            counts["VBA_TEXT_PARSED"]+=1
                        except (UnicodeError,RuntimeError):
                            entry["vba"]="VBA_UNPARSED_FAIL_CLOSED"
                            counts["VBA_UNPARSED"]+=1
                    elif suffix in ARCHIVE_SUFFIX:
                        members=[]
                        try:
                            with zipfile.ZipFile(path) as z:
                                for info in z.infolist():
                                    if Path(info.filename).suffix.lower() not in VBA_SUFFIX:
                                        continue
                                    if len(members)>=50:
                                        counts["ARCHIVE_MEMBER_LIMIT"]+=1;break
                                    if info.file_size>MAX_MEMBER:
                                        counts["ARCHIVE_MEMBER_TOO_LARGE"]+=1;continue
                                    try:
                                        raw=z.read(info)
                                        members.append(inspect_vba(raw,info.filename))
                                    except (RuntimeError,ValueError,zipfile.BadZipFile,
                                            OSError,EOFError):
                                        counts["ARCHIVE_MEMBER_REJECTED"]+=1
                            counts["ZIP_PARSED"]+=1
                        except (OSError,zipfile.BadZipFile,RuntimeError):
                            counts["ZIP_UNREADABLE"]+=1
                        entry["vba_members"]=members
                    else:
                        counts["WORKBOOK_OR_DB_BINARY_NOT_PARSED"]+=1
                    items.append(entry)
                except (OSError,PermissionError):
                    counts["UNREADABLE_CANDIDATE"]+=1
    texts=[x["vba"] for x in items
           if isinstance(x.get("vba"),dict)]
    for x in items:
        texts.extend(x.get("vba_members",[]))
    controls=Counter()
    for rec in texts:
        for name in rec["controls_present"]:
            controls[name]+=1
    return {"schema":SCHEMA,"searched_roots":[str(p) for p in roots],
      "filesystem_entries_seen":scanned,
      "candidate_files":len(items),
      "vba_sources_parsed":len(texts),
      "control_source_counts":dict(sorted(controls.items())),
      "counters":dict(sorted(counts.items())),
      "private_candidates":items,
      "original_vba_version_attested":False,
      "source_workbook_version_at_import_attested":False,
      "source_to_column_binding_independently_proven":False,
      "business_owner_approved":False,
      "database_writes":0,"rollback_authorizations":0,
      "write_authorizations":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",action="append",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    report=scan(a.root)
    folder=a.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
        and stat.S_IMODE(folder.stat().st_mode)&0o077==0
        and not a.output.is_symlink() and not a.output.exists(),
        "PRIVATE_OUTPUT")
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as handle:
        json.dump(report,handle,ensure_ascii=False,indent=2,sort_keys=True)
        handle.flush();os.fsync(handle.fileno())
    print("V204_VBA_SOURCE_DISCOVERY=PASS")
    print("SCAN_ENTRIES="+str(report["filesystem_entries_seen"]))
    print("CANDIDATE_FILES="+str(report["candidate_files"]))
    print("VBA_TEXTS="+str(report["vba_sources_parsed"]))
    print("CONTROL_COUNTS="+json.dumps(report["control_source_counts"],sort_keys=True))
    print("SCAN_COUNTS="+json.dumps(report["counters"],sort_keys=True))
    print("SOURCE_VERSION_AT_IMPORT_PROVEN=FALSE")
    print("ORIGINAL_VBA_BINDINGS_VERIFIED=FALSE")
    print("OWNER_ADJUDICATION_APPROVED=FALSE")
    print("PRIVATE_REPORT="+str(a.output))
    print("REPORT_SHA256="+sha256(a.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 WRITE_APPROVALS=0")

if __name__=="__main__":main()
