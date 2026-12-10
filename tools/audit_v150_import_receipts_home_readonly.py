"""V150: bounded, read-only historic import receipt discovery in /home/gxp.

No DB connection, no writes, no report paths, case IDs, URLs or secrets printed.
Prior /opt/gxp and /var/lib/gxp searches are NOT repeated.
"""
from __future__ import annotations
import argparse
from collections import Counter, deque
from datetime import date
import json
from pathlib import Path
import sys

HOME=Path("/home/gxp")
MAX_DIRS=3500
MAX_DEPTH=6
MAX_REPORTS=150
MAX_BYTES=1_000_000
DAY="2026-09-09"
SNAPSHOT_SHA="b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"
DENIED=frozenset({".ssh",".gnupg",".config",".cache",".local",".git","venv",".venv",
  "node_modules","secrets","credentials","runtime","postgresql","postgres",
  "pgdata","database","db","backups","backup","logs","log","tmp","temp",
  "certs","certificates","keys"})

def require(ok, code):
    if not ok:
        raise ValueError("BLOCKED=V150_"+code)

def in_home(p,home=HOME):
    return p.is_absolute() and p!=home and home in p.parents and ".." not in p.parts

def safe_dir(p,home=HOME):
    return (in_home(p,home) and
      all(x not in DENIED and not x.startswith(".") for x in p.relative_to(home).parts)
      and not p.is_symlink() and p.is_dir())

def inspect_report(p):
    if p.is_symlink() or not p.is_file() or not (0<p.stat().st_size<=MAX_BYTES):
        return None
    obj=json.loads(p.read_text(encoding="utf-8"))
    if type(obj) is not dict:
        return None
    day=str(obj.get("started_at_utc") or "")[:10]
    try:
        date.fromisoformat(day)
    except ValueError:
        day="UNKNOWN"
    mode=obj.get("import_mode")
    commit=obj.get("deployment_git_sha")
    snapshot=obj.get("snapshot_sha256")
    valid=lambda x,n:isinstance(x,str) and len(x)==n and all(c in "0123456789abcdef" for c in x)
    return {"day":day,"mode":mode if mode in ("rehearsal","validation","final") else "OTHER",
      "rehearsal_target":obj.get("target_database")=="gxp_legacy_rehearsal",
      "commit_sha_recorded":valid(commit,40),"snapshot_sha_recorded":valid(snapshot,64),
      "snapshot_matches_old_frozen":snapshot==SNAPSHOT_SHA,
      "validation_pass":obj.get("validation_status")=="pass"}

def summarize(root,*,configured_root=None,home=HOME):
    require(root==home and root.is_dir() and not root.is_symlink(),"HOME_ROOT")
    eligible=configured_root is not None and in_home(configured_root,home)
    allowed=bool(eligible and safe_dir(configured_root,home))
    queue=deque([(root,0)])
    visited=roots=examined=parsed=skipped=0
    truncated=False
    days,modes,targets,sept=Counter(),Counter(),Counter(),Counter()
    config_seen=False
    while queue:
        path,depth=queue.popleft()
        visited+=1
        if visited>MAX_DIRS:
            truncated=True
            break
        if allowed and (path==configured_root or configured_root in path.parents):
            config_seen=True
        if path.name=="legacy-production":
            roots+=1
            try:
                entries=sorted(path.iterdir())
            except OSError:
                skipped+=1
                continue
            for sub in entries:
                if examined>=MAX_REPORTS:
                    truncated=True
                    break
                if not sub.is_dir() or sub.is_symlink():
                    continue
                rp=sub/"report.json"
                if not rp.is_file() or rp.is_symlink():
                    continue
                examined+=1
                try:
                    info=inspect_report(rp)
                except (OSError,UnicodeError,ValueError,TypeError):
                    info=None
                if info is None:
                    skipped+=1
                    continue
                parsed+=1
                days[info["day"]]+=1
                modes[info["mode"]]+=1
                targets["REHEARSAL" if info["rehearsal_target"] else "OTHER"]+=1
                if info["day"]==DAY:
                    sept["ALL_REPORTS"]+=1
                    if info["rehearsal_target"] and info["mode"]=="rehearsal":
                        sept["REHEARSAL_TARGET_MODE"]+=1
                        for key in ("commit_sha_recorded","snapshot_sha_recorded",
                                    "snapshot_matches_old_frozen","validation_pass"):
                            if info[key]:
                                sept[key.upper()]+=1
            continue
        if depth>=MAX_DEPTH:
            continue
        try:
            for child in sorted(path.iterdir()):
                if safe_dir(child,home):
                    queue.append((child,depth+1))
        except OSError:
            skipped+=1
    return {"schema":"gxp-v150-import-receipt-home-discovery/v1",
      "scope":"BOUNDED_HOME_GXP_ONLY",
      "configured_artifacts_root_under_home":bool(eligible),
      "configured_artifacts_root_traversable":allowed,
      "configured_artifacts_root_encountered":config_seen,
      "visited_directories":min(visited,MAX_DIRS),
      "receipt_roots":roots,"report_files_examined":examined,
      "reports_parsed":parsed,"items_unreadable_or_skipped":skipped,
      "search_truncated":truncated,
      "report_days":dict(sorted(days.items())),"report_modes":dict(sorted(modes.items())),
      "target_classes":dict(sorted(targets.items())),
      "september_09_flags":dict(sorted(sept.items())),
      "historic_import_execution_proven":False,
      "source_at_import_proven":False,
      "field_level_edit_history_proven":False,
      "historical_writes_authorized":False,"database_writes":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime-env",choices=["/etc/gxp/runtime.env"],required=True)
    args=p.parse_args()
    try:
        from tools.env_utils import parse_env_file
        cfg=parse_env_file(Path(args.runtime_env))
        raw=str(cfg.get("GXP_ARTIFACTS_ROOT") or "").strip()
        result=summarize(HOME,configured_root=Path(raw) if raw else None)
        print(json.dumps(result,sort_keys=True,indent=2))
    except Exception as exc:
        value=str(exc)
        print(value if value.startswith("BLOCKED=V150_") else
              "BLOCKED=V150_READ_ONLY_DISCOVERY_FAILED:"+type(exc).__name__,file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    raise SystemExit(main())
