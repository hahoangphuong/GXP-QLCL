"""Historical import report discoverer: privacy and read-only shape tests."""
import copy
import pytest

from tools import discover_inspection_historic_import_receipts_iap as auditor


def baseline():
    return {
        "schema_version": "inspection-import-receipt-discovery/v1",
        "searched_roots": 3,
        "report_files_found": 2,
        "all_parsed_reports_count": 2,
        "all_report_start_days": {"2026-09-09": 1, "2026-08-26": 1},
        "all_report_modes": {"rehearsal": 1, "validation": 1},
        "all_report_target_classes": {"REHEARSAL": 1, "OTHER": 1},
        "rehearsal_reports": [{
            "started_at_utc": "2026-09-09T07:00:00+00:00",
            "completed_at_utc": "2026-09-09T07:22:00+00:00",
            "deployment_git_sha": "a" * 40,
            "snapshot_sha256": "b" * 64,
            "alembic_head_revision": "20260907_0009",
            "alembic_current_revision": "20260907_0009",
            "validation_status": "passed",
        }],
    }


def test_allowlisted_metadata_only_and_no_causal_confirmation():
    original = baseline()
    before = copy.deepcopy(original)
    report = auditor.validate_result(original)
    assert original == before
    assert report["historical_importer_commit_confirmed"] is False
    assert report["report_discovery_is_not_execution_proof"] is True
    assert report["database_mutated"] is False
    assert report["report_files_found"] == 2
    assert report["all_report_start_days"]["2026-09-09"] == 1
    assert report["all_report_modes"]["validation"] == 1
    assert report["rehearsal_reports"][0]["snapshot_sha256"] == "b" * 64
    assert "database_url" not in str(report)
    assert "snapshot_path" not in str(report)


def test_no_report_is_unknown_not_negative_proof():
    result = baseline()
    result["report_files_found"] = 0
    result["all_parsed_reports_count"] = 0
    result["all_report_start_days"] = {}
    result["all_report_modes"] = {}
    result["all_report_target_classes"] = {}
    result["rehearsal_reports"] = []
    output = auditor.validate_result(result)
    assert output["report_files_found"] == 0
    assert output["historical_importer_commit_confirmed"] is False


@pytest.mark.parametrize("tamper,code", [
    ("wrong_schema", "SCHEMA"), ("wrong_roots", "SCHEMA"),
    ("bad_count", "COUNTS"), ("bad_sha", "COMMIT"),
    ("bad_snapshot", "SNAPSHOT"), ("extra_field", "FIELDS"),
    ("dangerous_metadata", "METADATA"), ("bad_timestamp", "TIMESTAMP"),
    ("incomplete_inventory", "INVENTORY_PARTITION"),
    ("secret_mode", "INVENTORY_PARTITION"),
    ("secret_day", "INVENTORY_DAY"),
    ("secret_top_level", "FIELDS"),
])
def test_forensic_metadata_fails_closed(tamper, code):
    obj = baseline()
    row = obj["rehearsal_reports"][0]
    if tamper == "wrong_schema":
        obj["schema_version"] = "forged"
    elif tamper == "wrong_roots":
        obj["searched_roots"] = 1
    elif tamper == "bad_count":
        obj["report_files_found"] = 0
    elif tamper == "bad_sha":
        row["deployment_git_sha"] = "not-a-commit"
    elif tamper == "bad_snapshot":
        row["snapshot_sha256"] = "bad"
    elif tamper == "extra_field":
        row["database_url"] = "sensitive://user:pwd@host"
    elif tamper == "dangerous_metadata":
        row["validation_status"] = "ok;cat /etc/passwd"
    elif tamper == "bad_timestamp":
        row["started_at_utc"] = "private-user-name"
    elif tamper == "incomplete_inventory":
        obj["all_report_start_days"]["2026-09-09"] = 2
    elif tamper == "secret_mode":
        obj["all_report_modes"]["password=abc"] = 0
    elif tamper == "secret_day":
        obj["all_report_start_days"]["PRIVATE_SOURCE"] = 1
        obj["all_report_start_days"].pop("2026-08-26")
    elif tamper == "secret_top_level":
        obj["database_url"] = "postgres://PRIVATE_USER:PRIVATE_PASSWORD@host/db"
    with pytest.raises(auditor.ReceiptAuditError, match=code):
        auditor.validate_result(obj)


def test_empty_git_sha_is_allowed_as_unknown():
    obj = baseline()
    obj["rehearsal_reports"][0]["deployment_git_sha"] = ""
    output = auditor.validate_result(obj)
    assert output["historical_importer_commit_confirmed"] is False


def test_remote_payload_never_reads_secrets_or_modifies_files():
    code = auditor.REMOTE
    assert 'report.json' in code
    assert 'target_database' in code
    assert 'gxp_legacy_rehearsal' in code
    assert 'read_text' in code
    assert 'database_url' not in code
    assert 'runtime_env' not in code
    assert 'unlink(' not in code
    assert 'write_text(' not in code
    assert 'shutil' not in code


def test_cli_redacts_remote_error(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(auditor, "collect",
        lambda: (_ for _ in ()).throw(RuntimeError("PRIVATE_VM_PATH")))
    monkeypatch.setattr(sys, "argv", ["audit"])
    with pytest.raises(SystemExit) as stopped:
        auditor.main()
    assert stopped.value.code == 2
    assert "PRIVATE_VM_PATH" not in capsys.readouterr().err
