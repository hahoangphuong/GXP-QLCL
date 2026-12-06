"""Read-only import provenance: output contract and strict denial gates."""
import json
import pytest

from tools import audit_inspection_period_import_provenance_iap as provenance


def payload():
    return {
        "database": "gxp_legacy_rehearsal",
        "inspection_outcome_count": 3,
        "canonical_case_count": 3,
        "legacy_case_mapping_count": 3,
        "segment_count": 0,
        "audit_total": 7,
        "audit_import_or_migration_total": 4,
        "inspection_outcome_created_utc_day": [
            {"day": "2026-08-21", "count": 2},
            {"day": "2026-08-24", "count": 1},
        ],
        "inspection_outcome_updated_utc_day": [
            {"day": "2026-08-21", "count": 2, "later_updates": 0},
            {"day": "2026-09-02", "count": 1, "later_updates": 1},
        ],
        "case_created_utc_day": [
            {"day": "2026-08-21", "count": 3}
        ],
        "audit_import_migration_aggregate": [
            {"day": "2026-08-21", "action": "legacy_import",
             "entity_type": "system", "count": 4}
        ],
    }


def parse(p):
    return provenance.parse_read_only_result(
        ["READ_ONLY_CONFIRMED", json.dumps(p)],
        expected_cases=3, expected_outcomes=3,
        expected_mappings=3, expected_segments=0,
    )


def test_provenance_parser_reports_aggregates_without_false_commit_proof():
    result = parse(payload())
    assert result["owner_population_baseline"] == "MATCHED"
    assert result["inspection_outcome_count"] == 3
    assert result["audit_import_or_migration_total"] == 4
    assert result["historical_importer_commit_confirmed"] is False
    assert result["scalar_write_root_cause_confirmed"] is False
    assert result["write_authorized"] is False
    assert result["database_mutated"] is False
    serialized = json.dumps(result)
    assert "case_id" not in serialized
    assert "actor_user_id" not in serialized
    assert "old_values_json" not in serialized
    assert "entity_id" not in serialized


@pytest.mark.parametrize("mutate,code", [
    ("wrong_db", "WRONG_DATABASE"),
    ("case_drift", "OWNER_POPULATION_DRIFT"),
    ("outcome_drift", "OWNER_POPULATION_DRIFT"),
    ("mapping_drift", "OWNER_POPULATION_DRIFT"),
    ("segments_drift", "OWNER_POPULATION_DRIFT"),
    ("created_partition", "DATE_PARTITION_DRIFT"),
    ("case_partition", "DATE_PARTITION_DRIFT"),
    ("updated_partition", "UPDATE_PARTITION_DRIFT"),
    ("updated_amount", "UPDATE_PARTITION_DRIFT"),
    ("audit_partition", "AUDIT_PARTITION_DRIFT"),
    ("audit_total", "AUDIT_PARTITION_DRIFT"),
])
def test_provenance_parser_fails_closed_on_drift(mutate, code):
    p = payload()
    if mutate == "wrong_db":
        p["database"] = "gxp_qlcl"
    elif mutate == "case_drift":
        p["canonical_case_count"] += 1
    elif mutate == "outcome_drift":
        p["inspection_outcome_count"] += 1
    elif mutate == "mapping_drift":
        p["legacy_case_mapping_count"] += 1
    elif mutate == "segments_drift":
        p["segment_count"] += 1
    elif mutate == "created_partition":
        p["inspection_outcome_created_utc_day"][0]["count"] -= 1
    elif mutate == "case_partition":
        p["case_created_utc_day"][0]["count"] += 1
    elif mutate == "updated_partition":
        p["inspection_outcome_updated_utc_day"][0]["count"] += 1
    elif mutate == "updated_amount":
        p["inspection_outcome_updated_utc_day"][0]["later_updates"] = 4
    elif mutate == "audit_partition":
        p["audit_import_or_migration_total"] += 1
    elif mutate == "audit_total":
        p["audit_total"] = 0
    with pytest.raises(provenance.ProvenanceError, match=code):
        parse(p)


@pytest.mark.parametrize("lines", [
    [], ["BLOCKED", "{}"], ["READ_ONLY_CONFIRMED"],
    ["READ_ONLY_CONFIRMED", "{}", "unexpected"],
])
def test_read_only_attestation_is_required(lines):
    with pytest.raises(provenance.ProvenanceError,
                       match="READ_ONLY_UNCONFIRMED"):
        provenance.parse_read_only_result(lines)


def test_sql_contract_is_read_only_and_aggregate_without_sensitive_values():
    upper = provenance.SQL.upper()
    assert "BEGIN TRANSACTION READ ONLY" in upper
    assert "CURRENT_DATABASE()" in upper
    assert "TRANSACTION_READ_ONLY" in upper
    assert "ROLLBACK;" in upper
    assert "SET LOCAL STATEMENT_TIMEOUT" in upper
    for verb in ("INSERT INTO", "UPDATE INSPECTION", "DELETE FROM",
                 "DROP TABLE", "TRUNCATE", "ALTER TABLE", "CREATE TABLE",
                 "COPY "):
        assert verb not in upper
    assert "OLD_VALUES_JSON" not in upper
    assert "NEW_VALUES_JSON" not in upper
    assert "ACTOR_USER_ID" not in upper
    assert "ENTITY_ID" not in upper


def test_provenance_cli_never_echoes_sensitive_execution_errors(monkeypatch, capsys, tmp_path):
    import sys
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({
        "schema_version": "gxp-period-rehearsal-readonly-baseline/v1",
        "database_name": "gxp_legacy_rehearsal",
        "write_authorized": False,
        "counts": {
            "canonical_case_rows": 3,
            "inspection_outcome_rows": 3,
            "legacy_id_map_case_rows": 3,
            "inspection_segment_rows": 0,
        },
    }))
    monkeypatch.setattr(provenance, "fetch_rehearsal_aggregate",
                        lambda: (_ for _ in ()).throw(
                            RuntimeError("PRIVATE_INSTANCE_DETAILS")))
    monkeypatch.setattr(sys, "argv", ["provenance", "--baseline", str(baseline)])
    with pytest.raises(SystemExit) as stopped:
        provenance.main()
    assert stopped.value.code == 2
    assert "PRIVATE_INSTANCE_DETAILS" not in capsys.readouterr().err


def test_empty_audit_evidence_is_not_fabricated():
    p = payload()
    p["audit_import_migration_aggregate"] = []
    p["audit_import_or_migration_total"] = 0
    report = parse(p)
    assert report["audit_import_migration_aggregate"] == []
    assert report["audit_import_or_migration_total"] == 0
    assert report["historical_importer_commit_confirmed"] is False


def test_read_only_query_failure_never_returns_raw_stderr(monkeypatch):
    class Result:
        returncode = 2
        stdout = ""
        stderr = "PRIVATE_HOST_AND_QUERY"
    monkeypatch.setattr(provenance.subprocess, "run", lambda *a, **kw: Result())
    with pytest.raises(provenance.ProvenanceError,
                       match="BLOCKED=PROVENANCE_IAP_QUERY_FAILED") as raised:
        provenance.fetch_rehearsal_aggregate()
    assert "PRIVATE_HOST_AND_QUERY" not in str(raised.value)
