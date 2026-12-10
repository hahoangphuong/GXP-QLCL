"""V176 source-policy fence; audit-only, never invokes legacy Batch 4 apply.

A successful report means the SHA-pinned candidate still has the intended
distinct source-owner mapping. Historical Batch 4 scripts remain contradictory
evidence, never a safe recovery mechanism.
"""
from __future__ import annotations
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from tools.qualify_db_ktra_grade_owner_v173 import require

OWNER_ALIASES = {
    "assessment_result": "Kết quả",
    "outcome_result": "Đ. giá",
}
OWNER_MODELS = {
    "assessment_result": "CaseAssessment",
    "outcome_result": "InspectionOutcome",
}

def key_values(tree: ast.AST, key: str):
    """Find literal alias sets and relevant row.get calls without executing code."""
    aliases = []
    getters = 0
    for n in ast.walk(tree):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == key:
                    if isinstance(v, (ast.Set, ast.Tuple, ast.List)):
                        try:
                            aliases.append(ast.literal_eval(v))
                        except (ValueError, TypeError):
                            pass
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "get" and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "row" and n.args
                and isinstance(n.args[0], ast.Constant)
                and n.args[0].value == key):
            getters += 1
    return aliases, getters


def qualification_contract(importer: str, planner: str, apply: str,
                           live: str) -> dict:
    itree = ast.parse(importer)
    ptree = ast.parse(planner)
    atree = ast.parse(apply)
    ltree = ast.parse(live)
    for key, label in OWNER_ALIASES.items():
        aliases, getter_count = key_values(itree, key)
        require(any(label in values for values in aliases), "ALIAS_" + key.upper())
        require(getter_count >= 2, "OWNER_IMPORT_" + key.upper())
    # No old-Batch4 cleanup is accepted as an owner contract.
    require(
        "Kết quả maps only to InspectionOutcome.outcome_result" in planner
        and "Kết quả is not a CaseAssessment source" in planner
        and "assessment_result_contamination" in planner
        and "assessment_result_contamination" in apply
        and 'operations.append((assessment, "assessment_result", None))' in apply,
        "HISTORICAL_POLICY_EVIDENCE",
    )
    require(
        '"Kết quả": "CaseAssessment.assessment_result"' not in planner
        and 'REPEATABLE READ READ ONLY' in live
        and 'UPDATE inspection_outcome' not in live.upper()
        and 'DELETE FROM' not in live.upper(),
        "READ_ONLY_SOURCE_POLICY",
    )
    # Scans are evidence, not proof that arbitrary imported code is harmless.
    return {
        "schema": "gxp-v176-import-owner-policy-audit/read-only/v1",
        "importer_owner_contract": {
            "Kết quả": "CaseAssessment.assessment_result",
            "Đ. giá": "InspectionOutcome.outcome_result",
        },
        "legacy_reconciliation_policy_conflict": True,
        "legacy_batch4_apply_safe_for_recovery": False,
        "static_source_scan_only": True,
        "automatic_write_authorized": False,
        "field_approvals": 0,
        "database_writes": 0,
        "historical_writes_authorized": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    repo = args.repo.resolve()
    paths = [
        "backend/app/domain/phase2_import.py",
        "tools/plan_db_ktra_reconciliation.py",
        "tools/apply_db_ktra_reconciliation.py",
        "tools/qualify_db_ktra_live_v175.py",
    ]
    require(all((repo / x).is_file() for x in paths), "CODE_FILES")
    sources = [(repo / x).read_text(encoding="utf-8") for x in paths]
    report = qualification_contract(*sources)
    report["source_digests"] = {
        name: sha256(source.encode("utf-8")).hexdigest()
        for name, source in zip(paths, sources)
    }
    parent = args.output.parent
    require(parent.is_dir() and not parent.is_symlink()
            and stat.S_IMODE(parent.stat().st_mode) & 0o077 == 0
            and not args.output.exists() and not args.output.is_symlink(), "PRIVATE_OUTPUT")
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    print("V176_SOURCE_POLICY=PASS")
    print("IMPORTER_DISTINCT_OWNER_MAPPING=PASS")
    print("HISTORICAL_BATCH4_APPLY_SAFE_FOR_RECOVERY=FALSE")
    print("PRIVATE_REPORT=" + str(args.output))
    print("REPORT_SHA256=" + sha256(args.output.read_bytes()).hexdigest())
    print("DATABASE_WRITES=0 HISTORICAL_WRITES_AUTHORIZED=FALSE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
