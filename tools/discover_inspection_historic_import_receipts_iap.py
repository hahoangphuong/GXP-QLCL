"""Read-only, allowlisted search for historic rehearsal importer run receipts.

Only public, non-secret metadata keys are returned. Never print raw reports,
connection strings, account names or source paths. No DB connection or writes.
Not finding a report is an absence of evidence, never proof import didn't run.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys

REMOTE = r'''
import json
from collections import Counter
from pathlib import Path
roots = (
    Path("/opt/gxp/src/GXP-QLCL/artifacts/legacy-production"),
    Path("/opt/gxp/artifacts/legacy-production"),
    Path("/var/lib/gxp/artifacts/legacy-production"),
)
rows = []
found = 0
all_days = Counter()
all_modes = Counter()
all_targets = Counter()
for root in roots:
    if not root.is_dir() or root.is_symlink():
        continue
    for item in sorted(root.iterdir()):
        if not item.is_dir() or item.is_symlink():
            continue
        report = item / "report.json"
        if not report.is_file() or report.is_symlink():
            continue
        found += 1
        try:
            if report.stat().st_size > 5_000_000:
                continue
            obj = json.loads(report.read_text(encoding="utf-8"))
            if type(obj) is not dict:
                continue
            mode = obj.get("import_mode")
            target = obj.get("target_database")
            day = str(obj.get("started_at_utc") or "")[:10]
            if len(day) != 10 or not all(
                    ch.isdigit() or (i in (4, 7) and ch == "-")
                    for i, ch in enumerate(day)):
                day = "UNKNOWN"
            all_days[day] += 1
            all_modes[mode if mode in ("rehearsal", "validation", "final")
                      else "OTHER"] += 1
            all_targets["REHEARSAL" if target == "gxp_legacy_rehearsal"
                        else "OTHER"] += 1
            # No reports for production/candidate DBs or unrelated modes.
            if mode != "rehearsal" or target != "gxp_legacy_rehearsal":
                continue
            fields = ("started_at_utc", "completed_at_utc", "deployment_git_sha",
                      "snapshot_sha256", "alembic_head_revision",
                      "alembic_current_revision", "validation_status")
            rows.append({k: obj.get(k) for k in fields})
        except (OSError, ValueError, UnicodeError):
            continue
print(json.dumps({"schema_version":"inspection-import-receipt-discovery/v1",
                  "searched_roots":len(roots),
                  "report_files_found":found,
                  "all_parsed_reports_count":sum(all_days.values()),
                  "all_report_start_days":dict(sorted(all_days.items())),
                  "all_report_modes":dict(sorted(all_modes.items())),
                  "all_report_target_classes":dict(sorted(all_targets.items())),
                  "rehearsal_reports":rows},sort_keys=True))
'''

class ReceiptAuditError(RuntimeError):
    pass

def _guard(condition, code):
    if not condition:
        raise ReceiptAuditError("BLOCKED=IMPORT_RECEIPT_" + code)

def _sha(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{40}", value))

def _date(value):
    return isinstance(value, str) and len(value) <= 40 and bool(
        re.fullmatch(r"[0-9TZ:+.\-]+", value))

def validate_result(result):
    _guard(type(result) is dict and set(result) == {
               "schema_version", "searched_roots", "report_files_found",
               "all_parsed_reports_count", "all_report_start_days",
               "all_report_modes", "all_report_target_classes",
               "rehearsal_reports",
           }, "FIELDS")
    _guard(result.get("schema_version") ==
           "inspection-import-receipt-discovery/v1"
           and result.get("searched_roots") == 3,
           "SCHEMA")
    rows = result.get("rehearsal_reports")
    _guard(type(rows) is list and len(rows) <= 100
           and type(result.get("report_files_found")) is int
           and result["report_files_found"] >= len(rows), "COUNTS")
    parsed = result.get("all_parsed_reports_count")
    _guard(type(parsed) is int and 0 <= parsed <= result["report_files_found"],
           "INVENTORY_COUNT")
    categories = {
        "all_report_start_days": None,
        "all_report_modes": {"rehearsal", "validation", "final", "OTHER"},
        "all_report_target_classes": {"REHEARSAL", "OTHER"},
    }
    for name, allowed in categories.items():
        bucket = result.get(name)
        _guard(type(bucket) is dict and
               all(type(k) is str and type(v) is int and v >= 0
                   and (allowed is None or k in allowed)
                   for k, v in bucket.items())
               and sum(bucket.values()) == parsed,
               "INVENTORY_PARTITION")
        if name == "all_report_start_days":
            _guard(all(key == "UNKNOWN" or bool(re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}", key))
                for key in bucket), "INVENTORY_DAY")
    _guard(result["all_report_modes"].get("rehearsal", 0) >= len(rows)
           and result["all_report_target_classes"].get("REHEARSAL", 0) >= len(rows),
           "INVENTORY_REHEARSAL_BOUND")
    fields = {"started_at_utc", "completed_at_utc", "deployment_git_sha",
              "snapshot_sha256", "alembic_head_revision",
              "alembic_current_revision", "validation_status"}
    for row in rows:
        _guard(type(row) is dict and set(row) == fields, "FIELDS")
        for key in ("started_at_utc", "completed_at_utc"):
            _guard(row[key] is None or _date(row[key]), "TIMESTAMP")
        _guard(row["deployment_git_sha"] in (None, "")
               or _sha(row["deployment_git_sha"]), "COMMIT")
        _guard(row["snapshot_sha256"] is None
               or bool(re.fullmatch("[a-f0-9]{64}", row["snapshot_sha256"])),
               "SNAPSHOT")
        for key in ("alembic_head_revision", "alembic_current_revision",
                    "validation_status"):
            _guard(row[key] is None or (
                type(row[key]) is str and
                bool(re.fullmatch("[a-zA-Z0-9_-]{1,50}", row[key]))),
                "METADATA")
    return {
        **result,
        "report_discovery_is_not_execution_proof": True,
        "historical_importer_commit_confirmed": False,
        "database_mutated": False,
    }

def collect():
    command = (
        "python3 -c " + shlex.quote(REMOTE)
    )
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
        if isinstance(exc, ReceiptAuditError):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=IMPORT_RECEIPT_FAILED:" +
                  type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))

if __name__ == "__main__":
    main()
