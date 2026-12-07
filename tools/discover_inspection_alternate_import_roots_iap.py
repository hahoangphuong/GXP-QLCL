"""Bounded, read-only alternate-root discovery for 09/09/2026 import receipts.

No reading env/secrets, no unrestricted filesystem search, no report paths
or nonrehearsal per-run metadata in returned output. Not finding receipts
never establishes that an import did not occur.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys

REMOTE = r'''
from collections import Counter
import json
import os
from pathlib import Path

BASES = (Path("/opt/gxp"), Path("/var/lib/gxp"))
KNOWN = {
    "/opt/gxp/src/GXP-QLCL/artifacts/legacy-production",
    "/opt/gxp/artifacts/legacy-production",
    "/var/lib/gxp/artifacts/legacy-production",
}
MAX_DEPTH = 7
MAX_VISITED = 12000
MAX_REPORTS = 300
visited = 0
found_roots = 0
reports = 0
readable = 0
rehearsal = 0
truncated = False
days = Counter()
rehearsal_days = Counter()
sep9 = Counter()

for base in BASES:
    if not base.is_dir() or base.is_symlink():
        continue
    base_depth = len(base.parts)
    for dirpath, names, files in os.walk(base, topdown=True, followlinks=False):
        visited += 1
        if visited > MAX_VISITED:
            truncated = True
            break
        path = Path(dirpath)
        depth = len(path.parts) - base_depth
        # Avoid known credential, container, environment and database stores.
        names[:] = sorted(name for name in names if (
            not (path / name).is_symlink()
            and name not in {"venv", ".venv", ".git", "node_modules",
                             "postgresql", "pgdata", "secrets", "credentials",
                             "private", "runtime", "tmp", "logs"}
            and depth < MAX_DEPTH))
        if path.name != "legacy-production" or str(path) in KNOWN:
            continue
        found_roots += 1
        # Only direct timestamp children of a root, never arbitrary files.
        try:
            children = sorted(path.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or child.is_symlink():
                continue
            report = child / "report.json"
            if not report.is_file() or report.is_symlink():
                continue
            reports += 1
            if reports > MAX_REPORTS:
                truncated = True
                break
            try:
                if report.stat().st_size > 5_000_000:
                    continue
                entry = json.loads(report.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeError):
                continue
            if type(entry) is not dict:
                continue
            readable += 1
            day = str(entry.get("started_at_utc") or "")[:10]
            if len(day) != 10 or any(
                (not char.isdigit() if i not in (4,7) else char != "-")
                for i, char in enumerate(day)
            ):
                day = "UNKNOWN"
            days[day] += 1
            if (entry.get("import_mode") == "rehearsal"
                and entry.get("target_database") == "gxp_legacy_rehearsal"):
                rehearsal += 1
                rehearsal_days[day] += 1
                if day == "2026-09-09":
                    sha = entry.get("deployment_git_sha")
                    snap = entry.get("snapshot_sha256")
                    # Only presence/format, never assert the SHAs identify
                    # an actual import until independently corroborated.
                    sep9["receipt_on_creation_day"] += 1
                    if isinstance(sha, str) and len(sha) == 40 and all(
                        ch in "0123456789abcdef" for ch in sha):
                        sep9["git_sha_well_formed"] += 1
                    if isinstance(snap, str) and len(snap) == 64 and all(
                        ch in "0123456789abcdef" for ch in snap):
                        sep9["snapshot_sha_well_formed"] += 1
                    if entry.get("validation_status") == "pass":
                        sep9["status_pass"] += 1
        if truncated:
            break
    if truncated:
        break

print(json.dumps({
    "schema_version":"gxp-inspection-alternate-import-roots/v1",
    "base_count":len(BASES),
    "visited_directories":visited,
    "visit_limit":MAX_VISITED,
    "alternate_root_count":found_roots,
    "alternate_report_count":reports,
    "alternate_readable_count":readable,
    "alternate_rehearsal_count":rehearsal,
    "alternate_start_days":dict(sorted(days.items())),
    "alternate_rehearsal_start_days":dict(sorted(rehearsal_days.items())),
    "sep9_rehearsal_evidence_flags":dict(sorted(sep9.items())),
    "search_truncated":truncated,
}, sort_keys=True))
'''

class AlternateRootError(RuntimeError):
    pass


def _guard(ok, code):
    if not ok:
        raise AlternateRootError("BLOCKED=ALTERNATE_IMPORT_" + code)


def _partitions(value, max_total):
    _guard(type(value) is dict
           and all(type(k) is str
                   and (k == "UNKNOWN" or bool(re.fullmatch(
                       r"[0-9]{4}-[0-9]{2}-[0-9]{2}", k)))
                   and type(n) is int and n >= 0 for k, n in value.items())
           and sum(value.values()) <= max_total,
           "PARTITION")
    return sum(value.values())


def validate_result(result):
    fields = {"schema_version", "base_count", "visited_directories",
              "visit_limit", "alternate_root_count",
              "alternate_report_count", "alternate_readable_count",
              "alternate_rehearsal_count", "alternate_start_days",
              "alternate_rehearsal_start_days",
              "sep9_rehearsal_evidence_flags", "search_truncated"}
    _guard(type(result) is dict and set(result) == fields, "FIELDS")
    _guard(result["schema_version"] == "gxp-inspection-alternate-import-roots/v1"
           and result["base_count"] == 2
           and result["visit_limit"] == 12000
           and type(result["search_truncated"]) is bool, "SCHEMA")
    for key in ("visited_directories", "alternate_root_count",
                "alternate_report_count", "alternate_readable_count",
                "alternate_rehearsal_count"):
        _guard(type(result[key]) is int and result[key] >= 0, "COUNTS")
    _guard(result["visited_directories"] <= 12001
           and result["alternate_root_count"] <= result["visited_directories"]
           and result["alternate_report_count"] <= 301
           and result["alternate_rehearsal_count"] <=
           result["alternate_readable_count"] <=
           result["alternate_report_count"], "COUNTS")
    _guard(_partitions(result["alternate_start_days"],
                       result["alternate_readable_count"])
           == result["alternate_readable_count"], "DATE_TOTAL")
    _guard(_partitions(result["alternate_rehearsal_start_days"],
                       result["alternate_rehearsal_count"])
           == result["alternate_rehearsal_count"], "REHEARSAL_TOTAL")
    flags = result["sep9_rehearsal_evidence_flags"]
    allowed = {"receipt_on_creation_day", "git_sha_well_formed",
               "snapshot_sha_well_formed", "status_pass"}
    _guard(type(flags) is dict and set(flags) <= allowed
           and all(type(v) is int and v >= 0 for v in flags.values())
           and all(flags.get(k, 0) <= flags.get("receipt_on_creation_day", 0)
                   for k in allowed)
           and flags.get("receipt_on_creation_day", 0) ==
           result["alternate_rehearsal_start_days"].get("2026-09-09", 0),
           "EVIDENCE_FLAGS")
    return {**result,
            "historical_importer_commit_confirmed": False,
            "migration_authorized": False,
            "database_mutated": False}


def collect():
    command = "python3 -c " + shlex.quote(REMOTE)
    proc = subprocess.run([
        "gcloud", "compute", "ssh", "gxp-web-prod",
        "--project=gxp-qlcl-vm", "--zone=asia-southeast1-a",
        "--tunnel-through-iap", "--quiet", "--command=" + command,
    ], capture_output=True, text=True, timeout=180, check=False)
    _guard(proc.returncode == 0, "IAP_COMMAND_FAILED")
    return validate_result(json.loads(proc.stdout.strip()))


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        result = collect()
    except Exception as exc:
        if isinstance(exc, AlternateRootError):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=ALTERNATE_IMPORT_FAILED:" +
                  type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
