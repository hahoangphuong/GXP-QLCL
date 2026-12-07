"""Alternate import artifact root search: bounded, aggregate-only evidence gates."""
import json
import pytest

from tools import discover_inspection_alternate_import_roots_iap as audit


def result():
    return {
        "schema_version": "gxp-inspection-alternate-import-roots/v1",
        "base_count": 2, "visited_directories": 32,
        "visit_limit": 12000,
        "alternate_root_count": 1,
        "alternate_report_count": 3,
        "alternate_readable_count": 2,
        "alternate_rehearsal_count": 1,
        "alternate_start_days": {"2026-09-09": 1, "2026-08-29": 1},
        "alternate_rehearsal_start_days": {"2026-09-09": 1},
        "sep9_rehearsal_evidence_flags": {
            "receipt_on_creation_day": 1,
            "git_sha_well_formed": 1,
            "snapshot_sha_well_formed": 1,
            "status_pass": 1,
        },
        "search_truncated": False,
    }


def test_genuine_receipt_not_root_cause_approval():
    value = audit.validate_result(result())
    assert value["historical_importer_commit_confirmed"] is False
    assert value["migration_authorized"] is False
    assert value["database_mutated"] is False
    assert "report.json" not in json.dumps(value)
    assert "database_url" not in json.dumps(value)


@pytest.mark.parametrize("change,code", [
    ("extra", "FIELDS"),
    ("base", "SCHEMA"),
    ("visited", "COUNTS"),
    ("readable", "COUNTS"),
    ("date", "PARTITION"),
    ("total", "DATE_TOTAL"),
    ("overcount", "PARTITION"),
    ("rehearsal", "REHEARSAL_TOTAL"),
    ("secret", "EVIDENCE_FLAGS"),
    ("flags", "EVIDENCE_FLAGS"),
])
def test_input_drift_fails_closed(change, code):
    data = result()
    if change == "extra":
        data["private_path"] = "/private"
    elif change == "base":
        data["base_count"] = 100
    elif change == "visited":
        data["visited_directories"] = 12002
    elif change == "readable":
        data["alternate_readable_count"] = 5
    elif change == "date":
        data["alternate_start_days"]["PRIVATE_DAY"] = 0
    elif change == "total":
        # Keep the partition subtotal within the declared upper bound,
        # but deliberately less than the required exact row count.
        # An overcount is rejected earlier by the PARTITION guard.
        data["alternate_start_days"]["2026-09-09"] = 0
    elif change == "overcount":
        data["alternate_start_days"]["2026-09-09"] = 2
    elif change == "rehearsal":
        data["alternate_rehearsal_start_days"] = {}
    elif change == "secret":
        data["sep9_rehearsal_evidence_flags"]["password"] = 0
    elif change == "flags":
        data["sep9_rehearsal_evidence_flags"]["status_pass"] = 2
    with pytest.raises(audit.AlternateRootError, match=code):
        audit.validate_result(data)


def test_zero_alternate_artifacts_is_not_negative_execution_evidence():
    data = result()
    data.update({
        "alternate_root_count": 0, "alternate_report_count": 0,
        "alternate_readable_count": 0, "alternate_rehearsal_count": 0,
        "alternate_start_days": {},
        "alternate_rehearsal_start_days": {},
        "sep9_rehearsal_evidence_flags": {},
    })
    value = audit.validate_result(data)
    assert value["historical_importer_commit_confirmed"] is False


def test_remote_scope_is_narrow_and_has_no_write_or_env_read():
    code = audit.REMOTE
    assert "/opt/gxp" in code and "/var/lib/gxp" in code
    assert "MAX_DEPTH = 7" in code
    assert "MAX_VISITED = 12000" in code
    assert "MAX_REPORTS = 300" in code
    assert "followlinks=False" in code
    assert "is_symlink()" in code
    assert "report.json" in code
    assert "database_url" not in code
    assert "runtime.env" not in code
    for forbidden in ("os.environ", "write_text(", "unlink(", "remove(",
                      "subprocess.run", "os.system(", "shutil."):
        assert forbidden not in code


def test_remote_failure_does_not_reveal_vm_stderr(monkeypatch):
    class Result:
        returncode = 2
        stdout = ""
        stderr = "PRIVATE_CREDENTIAL"
    monkeypatch.setattr(audit.subprocess, "run", lambda *a, **kw: Result())
    with pytest.raises(audit.AlternateRootError,
                       match="IAP_COMMAND_FAILED") as stopped:
        audit.collect()
    assert "PRIVATE_CREDENTIAL" not in str(stopped.value)
