"""V202: offline forensic inventory of field semantics across Git-tracked source.

An occurrence is *evidence to review*, never proof of business approval.
Scans one pinned Git commit, leaves working tree and database untouched.
All excerpts and filenames stay in a private mode-0600 JSON file.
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
import subprocess

SCHEMA="gxp-v202-semantic-source-inventory/offline-read-only/v1"
SUFFIXES={".md",".txt",".json",".sql",".bas",".cls",".frm",".vba",".py",".yaml",".yml"}
KEYS=("Kết quả","Đ. giá","ĐÁNH GIÁ CUỐI","assessment_result",
      "outcome_result","final_evaluation")
MAX_BYTES=1024*1024
MAX_FILES=25000
MAX_HITS=20000
NOT_AUTHORIZED="UNADJUDICATED"

def gate(ok,code):
    if not ok: raise RuntimeError("BLOCKED=V202_"+code)

def git(repo,*args):
    p=subprocess.run(["git","-c","safe.directory="+str(repo),"-C",
       str(repo),*args],capture_output=True,timeout=120,check=False)
    gate(p.returncode==0,"GIT_"+args[0].upper().replace("-","_"))
    return p.stdout

def category(path):
    name=path.lower()
    if name.endswith((".bas",".cls",".frm",".vba")):
        return "LEGACY_FORM_OR_VBA_CODE_UNVERIFIED"
    if "db_ktra_domain_contract" in name:
        return "DESIGN_ONLY_DOCUMENT"
    if "phase2_import" in name:
        return "IMPORTER_CODE"
    if name.endswith(".py"):
        return "PYTHON_CODE_OR_TEST"
    if name.endswith(".sql"):
        return "SQL_SCRIPT_UNVERIFIED"
    return "TEXT_OR_SPEC_UNVERIFIED"

def inspect(paths,fetch):
    hits=[];totals=Counter(); skipped=Counter()
    gate(len(paths)<=MAX_FILES,"FILE_LIMIT")
    for path in paths:
        if Path(path).suffix.lower() not in SUFFIXES:
            skipped["UNSUPPORTED_SUFFIX"]+=1
            continue
        data=fetch(path)
        if data is None:
            skipped["MISSING_GIT_BLOB"]+=1
            continue
        if len(data)>MAX_BYTES:
            skipped["OVER_SIZE_LIMIT"]+=1
            continue
        if b"\0" in data:
            skipped["BINARY"]+=1
            continue
        try: content=data.decode("utf-8")
        except UnicodeDecodeError:
            skipped["NOT_UTF8"]+=1
            continue
        for num,line in enumerate(content.splitlines(),1):
            matches=[key for key in KEYS if key.casefold() in line.casefold()]
            if not matches: continue
            classification=category(path)
            totals[classification]+=1
            gate(len(hits)<MAX_HITS,"HIT_LIMIT")
            hits.append({
               "path":path,"line":num,"matching_terms":matches,
               "evidence_kind":classification,
               "excerpt":line[:500],
               "line_truncated":len(line)>500,
               "file_sha256":sha256(data).hexdigest(),
               "business_approved":False,
               "source_field_owner_verified":False})
    return {"matching_lines":len(hits),"files_matching":len({x["path"] for x in hits}),
      "evidence_types":[{"type":k,"line_count":v} for k,v in sorted(totals.items())],
      "skipped":dict(sorted(skipped.items())),
      "hits":sorted(hits,key=lambda x:(x["path"],x["line"]))}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--ref",required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    gate(args.repo.is_dir() and (args.repo/".git").exists(),"REPO")
    gate(re.fullmatch(r"[a-f0-9]{40}",args.ref) is not None,"REF")
    files=git(args.repo,"ls-tree","-r","--name-only",args.ref)
    paths=files.decode("utf-8").splitlines()
    def fetch(path):
        p=subprocess.run(["git","-c","safe.directory="+str(args.repo),
           "-C",str(args.repo),"show",args.ref+":"+path],
           stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
           timeout=30,check=False)
        return p.stdout if p.returncode==0 else None
    inventory=inspect(paths,fetch)
    report={"schema":SCHEMA,"source_ref":args.ref,
       "git_tracked_files":len(paths),**inventory,
       "approved_mapping":False,"runtime_execution_receipt_proven":False,
       "all_cited_locations_require_business_review":True,
       "database_writes":0,"write_authorizations":0}
    folder=args.output.parent
    gate(folder.is_dir() and not folder.is_symlink()
       and stat.S_IMODE(folder.stat().st_mode)&0o077==0
       and not args.output.exists() and not args.output.is_symlink(),
       "PRIVATE_DIR")
    fd=os.open(args.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2)
        f.flush();os.fsync(f.fileno())
    print("V202_SOURCE_INVENTORY=PASS")
    print("TRACKED_FILES="+str(len(paths)))
    print("MATCHING_FILES="+str(inventory["files_matching"]))
    print("EVIDENCE_CATEGORIES="+json.dumps(inventory["evidence_types"],sort_keys=True))
    print("SKIPPED="+json.dumps(inventory["skipped"],sort_keys=True))
    print("PRIVATE_REPORT="+str(args.output))
    print("REPORT_SHA256="+sha256(args.output.read_bytes()).hexdigest())
    print("SEMANTIC_MAPPING_APPROVED=FALSE DATABASE_WRITES=0")

if __name__=="__main__":main()
