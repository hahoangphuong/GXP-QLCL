"""No-write admission and JSON contracts for legacy rehearsal dossier diagnostics."""
from datetime import date, datetime
from uuid import UUID

import pytest
from sqlalchemy.engine import URL

from tools.audit_legacy_case_parity_readonly import (
    _json_safe,
    validate_database_url,
)


def test_rehearsal_audit_only_accepts_exact_psycopg_target():
    validate_database_url(URL.create("postgresql+psycopg", database="gxp_legacy_rehearsal"))
    for dialect, database in [
        ("postgresql+psycopg", "gxp_qlcl"),
        ("postgresql", "gxp_legacy_rehearsal"),
        ("sqlite", "gxp_legacy_rehearsal"),
    ]:
        with pytest.raises(ValueError, match="BLOCKED=NOT_EXACT_REHEARSAL_DATABASE"):
            validate_database_url(URL.create(dialect, database=database))


def test_source_audit_serialization_preserves_calendar_precision():
    assert _json_safe(date(2025, 10, 15)) == "2025-10-15"
    assert _json_safe(datetime(2025, 10, 17, 16, 30)) == "2025-10-17T16:30:00"
    assert _json_safe(UUID("00000000-0000-4000-8000-000000000001")) == "00000000-0000-4000-8000-000000000001"
    assert _json_safe(None) is None


def test_rehearsal_audit_collects_all_search_source_owners_without_writes(monkeypatch):
    """A single dossier audit must inspect independent search contributors."""
    import tools.audit_legacy_case_parity_readonly as audit

    executed = []

    class Result:
        def __init__(self, rows=(), scalar=None):
            self.rows, self.scalar = list(rows), scalar

        def scalar_one(self):
            return self.scalar

        def mappings(self):
            return self

        def all(self):
            return self.rows

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def exec_driver_sql(self, statement):
            executed.append(statement)
            if statement == "SHOW transaction_read_only":
                return Result(scalar="on")
            if statement == "SELECT current_database()":
                return Result(scalar=audit.REHEARSAL_DB)
            if statement == "SELECT version_num FROM alembic_version":
                return Result(scalar=audit.REQUIRED_REVISION)
            assert statement == "SET TRANSACTION READ ONLY"
            return Result()

        def execute(self, statement, params):
            sql = str(statement)
            executed.append(sql)
            if 'FROM case_application AS a' in sql:
                return Result([{
                    "case_id": UUID("00000000-0000-4000-8000-000000000001"),
                    "site_id": UUID("00000000-0000-4000-8000-000000000002"),
                    "legacy_inspection_id": 1455,
                }])
            return Result()

        def rollback(self):
            executed.append("ROLLBACK")

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            executed.append("DISPOSE")

    monkeypatch.setattr(audit, "database_url_from_environment", lambda: None)
    monkeypatch.setattr(audit, "create_engine", lambda *a, **kw: Engine())
    result = audit.inspect_dossier(dossier_code="468/TT47")
    assert result["schema"] == "GXP_LEGACY_CASE_DB_ONLY_AUDIT_V2"
    assert result["case_count"] == 1
    for key in ("physical_production_lines", "certificate_contexts", "change_request_contexts"):
        assert result[key] == []
    for owner in ("FROM production_line AS p", "FROM certificate AS ct", "FROM change_request AS cr"):
        assert any(owner in query for query in executed)
    assert executed[0] == "SET TRANSACTION READ ONLY"
    assert "ROLLBACK" in executed
    assert not any(query.lstrip().upper().startswith(("UPDATE ", "DELETE ", "INSERT ", "TRUNCATE ")) for query in executed)
    assert result["database_writes"] == 0

def test_sql_failure_diagnostic_is_stage_only_and_never_echoes_credentials(monkeypatch, capsys):
    from sqlalchemy.exc import OperationalError
    import tools.audit_legacy_case_parity_readonly as audit

    def raise_secret(**kwargs):
        raise OperationalError("SELECT secret_password", {"password": "TOPSECRET"}, Exception("TOPSECRET"))

    monkeypatch.setattr(audit, "inspect_dossier", raise_secret)
    monkeypatch.setattr("sys.argv", ["audit", "--dossier-code", "468/TT47"])
    assert audit.main() == 2
    printed = capsys.readouterr().out
    assert "BLOCKED=DATABASE_OPERATION_FAILED" in printed
    assert "TOPSECRET" not in printed
    assert "SELECT secret_password" not in printed


def test_runtime_file_uses_shared_parser_and_rehearsal_database_fence(monkeypatch):
    import tools.audit_legacy_case_parity_readonly as audit
    import tools.env_utils as env_utils

    seen = []
    def parsed(path):
        seen.append(str(path))
        return {
            "DB_NAME": "gxp_legacy_rehearsal",
            "DB_USER": "gxp_app",
            "DB_PASSWORD": "secret with `backtick and = equals",
            "DB_HOST": "127.0.0.1",
            "DB_PORT": "5432",
            "DB_MODE": "local_postgres",
        }

    monkeypatch.setattr(env_utils, "parse_env_file", parsed)
    url = audit.database_url_from_runtime_file("/etc/gxp/runtime.env")
    assert url.database == "gxp_legacy_rehearsal"
    assert url.password == "secret with `backtick and = equals"
    assert seen == ["/etc/gxp/runtime.env"]

    with pytest.raises(ValueError, match="BLOCKED=RUNTIME_ENV_PATH_NOT_APPROVED"):
        audit.database_url_from_runtime_file("/tmp/runtime.env")

    monkeypatch.setattr(env_utils, "parse_env_file", lambda path: {
        **parsed(path), "DATABASE_URL": "postgresql+psycopg://gxp_app:pass@127.0.0.1/gxp_qlcl"
    })
    with pytest.raises(ValueError, match="BLOCKED=NOT_EXACT_REHEARSAL_DATABASE"):
        audit.database_url_from_runtime_file("/etc/gxp/runtime.env")


def test_safe_connection_classification_has_no_secret_echo():
    from sqlalchemy.exc import OperationalError
    from tools.audit_legacy_case_parity_readonly import safe_connect_failure

    for raw_message, expected in [
        ("password authentication failed for user gxp_app", "PASSWORD_AUTH_FAILED"),
        ("connection refused at 127.0.0.1", "CONNECTION_REFUSED"),
        ("could not translate host name", "HOST_RESOLUTION_FAILED"),
        ("connection timed out", "CONNECT_TIMEOUT"),
        ("sensitive unexpected libpq exception", "UNKNOWN"),
    ]:
        error = OperationalError("SELECT secret", {"password": "secret"}, RuntimeError(raw_message))
        assert safe_connect_failure(error) == expected

def test_source_cohort_field_differences_are_never_approved_for_apply():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "1455", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025", "Kết quả": "Đạt", "Đ. giá": "A"}]
    target = [{"legacy_inspection_id": 1455, "legacy_site_id": 2,
               "inspected_on": "2025-10-17", "inspected_to_on": None,
               "assessment_result": None, "outcome_result": "Đạt"}]
    report = compare_legacy_source_rows(source, target)
    assert report["field_counts"]["outcome_result"]["SOURCE_PRESENT_TARGET_WRONG"] == 1
    assert report["field_counts"]["inspected_on"]["SOURCE_PRESENT_TARGET_WRONG"] == 1
    assert report["historical_corrections_authorized"] == 0


def test_source_cohort_blocks_cross_site_owner_and_duplicate_source_ids():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [{"ID": "21", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}]
    target = [{"legacy_inspection_id": 21, "legacy_site_id": 3}]
    report = compare_legacy_source_rows(src, target)
    assert report["eligible_matched_cases"] == 0
    assert report["mismatch_counts"]["OWNER_MISMATCH"] == 1
    with pytest.raises(ValueError, match="BLOCKED=DUPLICATE_LEGACY_SOURCE_ID"):
        compare_legacy_source_rows(src + src, target)


def test_source_cohort_separates_multiple_visits_from_single_scalar_date():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [{"ID": "22", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15/10/2025"}]
    report = compare_legacy_source_rows(src, [{
        "legacy_inspection_id": 22,
        "legacy_site_id": 2,
        "inspected_on": "2025-10-10",
        "inspected_to_on": "2025-10-15",
    }])
    assert report["field_counts"]["inspected_on"]["UNSUPPORTED_SHAPE"] == 1
    assert report["field_counts"]["inspected_to_on"]["UNSUPPORTED_SHAPE"] == 1
    assert report["historical_corrections_authorized"] == 0


def test_cohort_v1_exact_headers_override_stale_deployed_importer(monkeypatch):
    from backend.app.domain import phase2_import
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows

    monkeypatch.delitem(phase2_import.FIELD_ALIASES, "outcome_result", raising=False)
    source = [{
        "ID": "1455", "ID CƠ SỞ": "2", "Mã hồ sơ": "468/TT47",
        "Kết quả": "Đạt", "Đ. giá": "A", "Ngày K.tra": "15-17/10/2025",
        "Q. định": "463/QĐ-QLD ngày 18/9/2025",
    }]
    target = [{
        "legacy_inspection_id": 1455, "legacy_site_id": 2,
        "dossier_code": "468/TT47", "assessment_result": None,
        "outcome_result": "Đạt",
        "inspected_on": "2025-10-17", "inspected_to_on": None,
        "decision_reference": "463/QĐ-QLD",
        "decision_date": "2025-09-18",
    }]
    report = compare_legacy_source_rows(source, target)
    assert report["field_counts"]["outcome_result"]["SOURCE_PRESENT_TARGET_WRONG"] == 1
    assert "SOURCE_MISSING_TARGET_PRESENT" not in report["field_counts"]["outcome_result"]
    assert report["field_counts"]["decision_reference"]["MATCH"] == 1
    assert report["field_counts"]["decision_date"]["MATCH"] == 1
    assert report["field_counts"]["assessment_result"]["SOURCE_PRESENT_TARGET_MISSING"] == 1
    assert report["historical_corrections_authorized"] == 0


def test_cohort_decision_multiplicity_is_unresolved_not_reduced_to_one():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    report = compare_legacy_source_rows([{
        "ID": "100", "ID CƠ SỞ": "10",
        "Q. định": "12/QĐ-QLD ngày 15/01/2025; 13/QĐ-QLD ngày 20/02/2025",
    }], [{
        "legacy_inspection_id": 100, "legacy_site_id": 10,
        "decision_reference": "12/QĐ-QLD", "decision_date": "2025-01-15",
    }])
    assert report["field_counts"]["decision_reference"]["UNSUPPORTED_SHAPE"] == 1
    assert report["field_counts"]["decision_date"]["UNSUPPORTED_SHAPE"] == 1


def test_committed_v1_case_1455_exact_result_grade_and_decision_contract():
    import json
    from pathlib import Path
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows

    source = json.loads(Path("artifacts/phase3c/legacy_snapshot.json").read_text(encoding="utf-8"))
    row, = (item for item in source["db.ktra"] if item.get("ID") == "1455")
    assert row["Kết quả"] == "Đạt"
    assert row["Đ. giá"] == "A"
    assert row["Ngày K.tra"] == "15-17/10/2025"

    report = compare_legacy_source_rows([row], [{
        "legacy_inspection_id": 1455,
        "legacy_site_id": 2,
        "assessment_result": None,
        "outcome_result": "Đạt",
        "inspected_on": "2025-10-17",
        "inspected_to_on": None,
        "decision_reference": "463/QĐ-QLD",
        "decision_date": "2025-09-18",
    }])
    assert report["field_counts"]["outcome_result"]["SOURCE_PRESENT_TARGET_WRONG"] == 1
    assert report["field_counts"]["decision_reference"]["MATCH"] == 1
    assert report["field_counts"]["decision_date"]["MATCH"] == 1


def test_source_dash_placeholders_are_not_false_positive_mismatches():
    from tools.audit_legacy_case_parity_readonly import (
        classify_source_target, compare_legacy_source_rows,
    )
    assert classify_source_target(None, "-", source_raw="-") == "SOURCE_PLACEHOLDER_TARGET_LITERAL"
    assert classify_source_target(None, None, source_raw="-") == "SOURCE_PLACEHOLDER_TARGET_NULL"
    assert classify_source_target(None, "-", source_raw="") == "SOURCE_MISSING_TARGET_PRESENT"
    assert classify_source_target("A", "-", source_raw="A") == "SOURCE_PRESENT_TARGET_WRONG"
    report = compare_legacy_source_rows([
        {"ID": "2", "ID CƠ SỞ": "1", "Mã hồ sơ": "-",
         "Người thẩm định": "-", "Kết quả": "-"}
    ], [{
        "legacy_inspection_id": 2, "legacy_site_id": 1,
        "dossier_code": "-", "assessor_name": "-", "assessment_result": "-",
    }])
    assert report["affected_case_count"] == 0
    for field in ("dossier_code", "assessor_name", "assessment_result"):
        assert report["field_counts"][field]["SOURCE_PLACEHOLDER_TARGET_LITERAL"] == 1
    assert report["historical_corrections_authorized"] == 0


def test_source_nonplaceholder_values_are_never_falsely_reclassified_as_dash():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    report = compare_legacy_source_rows([
        {"ID": "1455", "ID CƠ SỞ": "2", "Kết quả": "Đạt",
         "Đ. giá": "A", "Ngày K.tra": "15-17/10/2025"}
    ], [{
        "legacy_inspection_id": 1455, "legacy_site_id": 2,
        "assessment_result": None, "outcome_result": "Đạt",
        "inspected_on": "2025-10-17", "inspected_to_on": None,
    }])
    assert report["affected_case_count"] == 1
    assert report["field_counts"]["assessment_result"]["SOURCE_PRESENT_TARGET_MISSING"] == 1
    assert report["field_counts"]["outcome_result"]["SOURCE_PRESENT_TARGET_WRONG"] == 1
    assert report["field_counts"]["inspected_on"]["SOURCE_PRESENT_TARGET_WRONG"] == 1
    assert report["field_counts"]["inspected_to_on"]["SOURCE_PRESENT_TARGET_MISSING"] == 1


def test_cohort_v3_counts_period_shape_and_explicit_dash_provenance():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    sources = [
        {"ID": "1", "ID CƠ SỞ": "1", "Ngày K.tra": "15-17/10/2025", "Kết quả": "-"},
        {"ID": "2", "ID CƠ SỞ": "1", "Ngày K.tra": "10/10/2025; 15/10/2025", "Kết quả": "Đạt"},
    ]
    targets = [
        {"legacy_inspection_id": 1, "legacy_site_id": 1, "assessment_result": "-",
         "inspected_on": "2025-10-15", "inspected_to_on": "2025-10-17"},
        {"legacy_inspection_id": 2, "legacy_site_id": 1, "assessment_result": None,
         "inspected_on": "2025-10-10", "inspected_to_on": "2025-10-15"},
    ]
    result = compare_legacy_source_rows(sources, targets)
    assert result["source_field_presence"]["assessment_result"]["SOURCE_PLACEHOLDER_DASH"] == 1
    assert result["source_field_presence"]["assessment_result"]["SOURCE_HAS_VALUE"] == 1
    assert result["field_counts"]["assessment_result"]["SOURCE_PLACEHOLDER_TARGET_LITERAL"] == 1
    assert result["field_counts"]["assessment_result"]["SOURCE_PRESENT_TARGET_MISSING"] == 1
    assert sum(result["inspection_period_source_shapes"].values()) == 2
    assert result["field_counts"]["inspected_to_on"]["UNSUPPORTED_SHAPE"] == 1
    assert result["historical_corrections_authorized"] == 0


def test_cohort_v4_distinct_case_impacts_and_missing_target_ids():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "1", "Kết quả": "Đạt", "Đ. giá": "A"},
        {"ID": "2", "ID CƠ SỞ": "1", "Kết quả": "Đạt"},
        {"ID": "3", "ID CƠ SỞ": "1", "Kết quả": "Đạt"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 1, "assessment_result": None,
         "outcome_result": "Đạt"},
        {"legacy_inspection_id": 2, "legacy_site_id": 1, "assessment_result": None},
    ]
    result = compare_legacy_source_rows(source, target)
    assert result["field_impact_case_counts"]["assessment_result"] == 2
    assert result["field_impact_case_counts"]["outcome_result"] == 1
    assert result["field_impact_sample_legacy_ids"]["assessment_result"] == [1, 2]
    assert result["missing_target_legacy_ids"] == [3]
    assert result["mismatch_class_distinct_case_counts"]["SOURCE_PRESENT_TARGET_MISSING"] == 2
    assert result["mismatch_class_distinct_case_counts"]["SOURCE_WITHOUT_TARGET_CASE"] == 1
    assert result["affected_case_count"] == 2
    assert result["historical_corrections_authorized"] == 0


def test_runtime_url_preserves_encoded_symbols_and_rejects_remote_database(monkeypatch):
    from sqlalchemy.engine import make_url
    import tools.audit_legacy_case_parity_readonly as audit
    import tools.env_utils as env_utils

    credential = "spaces + literal percent% and backtick`"
    url = make_url("postgresql+psycopg://gxp_app@127.0.0.1/gxp_legacy_rehearsal")
    url = url.set(password=credential)
    monkeypatch.setattr(env_utils, "parse_env_file", lambda _: {
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "DB_NAME": "gxp_qlcl",
    })
    assert audit.database_url_from_runtime_file("/etc/gxp/runtime.env").password == credential

    monkeypatch.setattr(env_utils, "parse_env_file", lambda _: {
        "DB_NAME": "gxp_legacy_rehearsal", "DB_USER": "gxp_app",
        "DB_PASSWORD": credential, "DB_HOST": "remote.example.org",
    })
    with pytest.raises(ValueError, match="BLOCKED=NOT_LOCAL_REHEARSAL_DATABASE"):
        audit.database_url_from_runtime_file("/etc/gxp/runtime.env")


def test_period_projection_shape_classification_keeps_one_day_and_end_only_distinct():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "1", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "1", "Ngày K.tra": "20/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "1", "Ngày K.tra": "21-22/10/2025"},
        {"ID": "4", "ID CƠ SỞ": "1", "Ngày K.tra": "23-24/10/2025"},
        {"ID": "5", "ID CƠ SỞ": "1", "Ngày K.tra": "26-27/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 1,
         "inspected_on": "2025-10-17", "inspected_to_on": None},
        {"legacy_inspection_id": 2, "legacy_site_id": 1,
         "inspected_on": "2025-10-20", "inspected_to_on": None},
        {"legacy_inspection_id": 3, "legacy_site_id": 1,
         "inspected_on": "2025-10-21", "inspected_to_on": None},
        {"legacy_inspection_id": 4, "legacy_site_id": 1,
         "inspected_on": None, "inspected_to_on": None},
        {"legacy_inspection_id": 5, "legacy_site_id": 1,
         "inspected_on": "2025-10-26", "inspected_to_on": "2025-10-27"},
    ]
    result = compare_legacy_source_rows(src, target)
    assert result["inspection_period_projection_shapes"] == {
        "BOTH_DATES_MISSING": 1,
        "END_ONLY_LEGACY_PROJECTION": 1,
        "FULL_PERIOD_MATCH": 1,
        "MULTIDAY_END_MISSING": 1,
        "SINGLE_DAY_END_MISSING": 1,
    }
    assert result["inspection_period_projection_sample_legacy_ids"]["END_ONLY_LEGACY_PROJECTION"] == [1]
    assert result["inspection_period_projection_sample_legacy_ids"]["SINGLE_DAY_END_MISSING"] == [2]
    assert result["historical_corrections_authorized"] == 0


def test_v6_readonly_reconciliation_groups_keep_source_and_target_owners_separate():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    sources = [
        {"ID": "1455", "ID CƠ SỞ": "2", "Kết quả": "Đạt", "Đ. giá": "A",
         "Ngày K.tra": "15-17/10/2025"},
        {"ID": "1456", "ID CƠ SỞ": "2", "Kết quả": "-",
         "Đ. giá": "-", "Ngày K.tra": "???"},
        {"ID": "1457", "ID CƠ SỞ": "99", "Kết quả": "Đạt", "Đ. giá": "A"},
    ]
    targets = [
        {"legacy_inspection_id": 1455, "legacy_site_id": 2,
         "assessment_result": None, "outcome_result": "Đạt",
         "inspected_on": "2025-10-17", "inspected_to_on": None},
        {"legacy_inspection_id": 1456, "legacy_site_id": 2,
         "assessment_result": "-", "outcome_result": "-",
         "inspected_on": None, "inspected_to_on": None},
        {"legacy_inspection_id": 1457, "legacy_site_id": 2,
         "assessment_result": None, "outcome_result": None},
    ]
    report = compare_legacy_source_rows(sources, targets)
    groups = report["reconciliation_readonly_groups"]
    assert groups["PERIOD_END_ONLY_LEGACY_PROJECTION"]["candidate_cases"] == 1
    assert groups["ASSESSMENT_MISSING_SOURCE_PRESENT"]["sample_legacy_ids"] == [1455]
    assert groups["OUTCOME_VALUE_DIFFERENT"]["sample_legacy_ids"] == [1455]
    assert all(group["candidate_cases"] == 1 for group in groups.values())
    assert all(not example["write_authorized"]
               for group in groups.values() for example in group["samples"])
    assert report["mismatch_counts"]["OWNER_MISMATCH"] == 1
    assert report["reconciliation_policy"]["any_update_authorized"] is False
    assert report["historical_corrections_authorized"] == 0


def test_v7_source_site_id_missing_blocks_owner_grouping():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    rows = [{"ID": "7", "ID CƠ SỞ": "", "Kết quả": "Đạt",
             "Đ. giá": "A", "Ngày K.tra": "10-12/10/2025"}]
    target = [{"legacy_inspection_id": 7, "legacy_site_id": 1,
               "assessment_result": None, "outcome_result": "Đạt",
               "inspected_on": "2025-10-12", "inspected_to_on": None}]
    result = compare_legacy_source_rows(rows, target)
    assert result["mismatch_counts"]["SOURCE_SITE_ID_UNRESOLVED"] == 1
    assert result["eligible_matched_cases"] == 0
    assert result["reconciliation_readonly_groups"] == {}
    assert result["historical_corrections_authorized"] == 0


def test_v7_owner_snapshots_are_exact_and_never_allow_writes():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "1455", "ID CƠ SỞ": "2", "Kết quả": "Đạt",
               "Đ. giá": "A", "Ngày K.tra": "15-17/10/2025"}]
    target = [{"legacy_inspection_id": 1455, "legacy_site_id": 2,
               "case_id": "case-uuid", "assessment_id": "assessment-uuid",
               "assessment_updated_at": "2025-10-18T12:00:00+00:00",
               "outcome_id": "outcome-uuid",
               "outcome_updated_at": "2025-10-18T13:00:00+00:00",
               "assessment_result": None, "outcome_result": "Đạt",
               "inspected_on": "2025-10-17", "inspected_to_on": None}]
    groups = compare_legacy_source_rows(source, target)["reconciliation_readonly_groups"]
    for group_name, expected_owner in [
        ("ASSESSMENT_MISSING_SOURCE_PRESENT", "assessment-uuid"),
        ("OUTCOME_VALUE_DIFFERENT", "outcome-uuid"),
        ("PERIOD_END_ONLY_LEGACY_PROJECTION", "outcome-uuid"),
    ]:
        proof, = groups[group_name]["samples"]
        assert proof["owner_snapshot"]["case_id"] == "case-uuid"
        assert proof["owner_snapshot"]["owner_id"] == expected_owner
        assert proof["owner_snapshot"]["owner_identity_verified"] is True
        assert proof["owner_snapshot"]["write_authorized"] is False
        assert proof["write_authorized"] is False


def test_v7_missing_child_identity_cannot_be_mistaken_for_verified_owner():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    result = compare_legacy_source_rows(
        [{"ID": "1", "ID CƠ SỞ": "1", "Kết quả": "Đạt"}],
        [{"legacy_inspection_id": 1, "legacy_site_id": 1,
          "case_id": "case-uuid", "assessment_result": None}],
    )
    group = result["reconciliation_readonly_groups"]["ASSESSMENT_MISSING_SOURCE_PRESENT"]
    sample, = group["samples"]
    assert sample["owner_snapshot"]["owner_id"] is None
    assert sample["owner_snapshot"]["owner_identity_verified"] is False
    assert result["historical_corrections_authorized"] == 0


def test_v7_missing_qd_reference_and_date_keeps_inspection_plan_identity():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    result = compare_legacy_source_rows(
        [{"ID": "76", "ID CƠ SỞ": "2",
          "Q. định": "463/QĐ-QLD ngày 18/9/2025"}],
        [{"legacy_inspection_id": 76, "legacy_site_id": 2,
          "case_id": "case-id", "inspection_plan_id": "plan-id",
          "inspection_plan_updated_at": "2026-01-01T00:00:00Z",
          "decision_reference": None, "decision_date": None}],
    )
    proof, = result["reconciliation_readonly_groups"][
        "DECISION_REFERENCE_AND_DATE_BOTH_MISSING"
    ]["samples"]
    assert proof["owner_snapshot"]["owner_id"] == "plan-id"
    assert proof["owner_snapshot"]["owner_identity_verified"] is True
    assert proof["source_reference"] == "463/QĐ-QLD"
    assert proof["source_date"] == "2025-09-18"
    assert proof["write_authorized"] is False
    assert result["historical_corrections_authorized"] == 0


def test_v7_multiple_qd_events_are_excluded_from_scalar_restore_group():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    report = compare_legacy_source_rows(
        [{"ID": "76", "ID CƠ SỞ": "2",
          "Q. định": "1/QĐ-QLD ngày 01/01/2025; 2/QĐ-QLD ngày 02/01/2025"}],
        [{"legacy_inspection_id": 76, "legacy_site_id": 2,
          "case_id": "case-id", "inspection_plan_id": "plan-id",
          "decision_reference": None, "decision_date": None}],
    )
    assert report["reconciliation_readonly_groups"] == {}
    assert report["field_counts"]["decision_reference"]["UNSUPPORTED_SHAPE"] == 1
    assert report["historical_corrections_authorized"] == 0


def test_v8_group_owner_counts_include_all_candidates_not_only_twelve_samples():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": str(i), "ID CƠ SỞ": "2", "Kết quả": "Đạt"}
        for i in range(1, 18)
    ]
    target = [
        {"legacy_inspection_id": i, "legacy_site_id": 2,
         "case_id": f"case-{i}" if i != 17 else None,
         "assessment_id": f"assessment-{i}" if i != 16 else None,
         "assessment_result": None}
        for i in range(1, 18)
    ]
    summary = compare_legacy_source_rows(source, target)
    group = summary["reconciliation_readonly_groups"]["ASSESSMENT_MISSING_SOURCE_PRESENT"]
    assert group["candidate_cases"] == 17
    assert len(group["samples"]) == 12
    assert group["owner_identity_evidence_counts"] == {
        "CASE_AND_CHILD_ID_PRESENT": 15, "CASE_OR_CHILD_ID_MISSING": 2,
    }
    assert summary["historical_corrections_authorized"] == 0


def test_v9_preflight_rejects_stale_identity_version_value_and_cross_owner_fields():
    from tools.audit_legacy_case_parity_readonly import reconciliation_preflight_guard
    proposal = {
        "group": "PERIOD_END_ONLY_LEGACY_PROJECTION",
        "legacy_inspection_id": 1455, "site_legacy_id": 2,
        "owner": "inspection_outcome", "case_id": "case-uuid",
        "owner_id": "outcome-uuid", "owner_updated_at": "2026-09-13T00:00:00Z",
        "before": {"inspected_on": "2025-10-17", "inspected_to_on": None},
        "after": {"inspected_on": "2025-10-15", "inspected_to_on": "2025-10-17"},
    }
    now = {
        **{key: proposal[key] for key in (
            "legacy_inspection_id", "site_legacy_id", "case_id",
            "owner_id", "owner_updated_at")},
        **proposal["before"],
    }
    assert reconciliation_preflight_guard(proposal, now) == "PREFLIGHT_CONSISTENT_NOT_AUTHORIZED"
    assert reconciliation_preflight_guard(
        proposal, {**now, "owner_updated_at": "2026-10-14T00:00:00Z"}
    ) == "BLOCKED_STALE_IDENTITY_OR_VERSION"
    assert reconciliation_preflight_guard(
        proposal, {**now, "inspected_on": "2025-10-15"}
    ) == "BLOCKED_BEFORE_VALUE_CHANGED"
    assert reconciliation_preflight_guard(
        proposal, {**now, "site_legacy_id": 3}
    ) == "BLOCKED_STALE_IDENTITY_OR_VERSION"
    assert reconciliation_preflight_guard(
        {**proposal, "owner_id": None}, now
    ) == "BLOCKED_OWNER_ID_MISSING"
    assert reconciliation_preflight_guard(
        {**proposal, "before": {"assessment_result": None},
         "after": {"assessment_result": "Đạt"}}, now
    ) == "BLOCKED_CROSS_OWNER_FIELD_SET"
    assert reconciliation_preflight_guard(
        {**proposal, "before": {"inspected_on": "2025-10-17"},
         "after": {"inspected_on": "2025-10-15"}}, now
    ) == "BLOCKED_PARTIAL_PERIOD_PAIR"


def test_v9_manifest_has_all_cases_and_fails_closed_on_missing_plan():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1455", "ID CƠ SỞ": "2", "Kết quả": "Đạt",
         "Đ. giá": "A", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "260", "ID CƠ SỞ": "2", "Q. định": "289/QĐ-QLD ngày 08/08/2011"},
    ]
    target = [
        {"legacy_inspection_id": 1455, "legacy_site_id": 2,
         "case_id": "case1455", "assessment_id": "assessment1455",
         "assessment_updated_at": "2026-09-13T02:32:28+00:00",
         "outcome_id": "outcome1455",
         "outcome_updated_at": "2026-09-13T02:32:28+00:00",
         "assessment_result": None, "outcome_result": "Đạt",
         "inspected_on": "2025-10-17", "inspected_to_on": None},
        {"legacy_inspection_id": 260, "legacy_site_id": 2,
         "case_id": "case260", "inspection_plan_id": None,
         "decision_reference": None, "decision_date": None},
    ]
    first = compare_legacy_source_rows(source, target)["read_only_preflight"]
    second = compare_legacy_source_rows(source, list(reversed(target)))["read_only_preflight"]
    assert first["proposal_sha256"] == second["proposal_sha256"]
    assert first["proposal_count"] == 4
    assert first["by_group"]["DECISION_REFERENCE_AND_DATE_BOTH_MISSING"] == {
        "BLOCKED_OWNER_ID_MISSING": 1,
    }
    for group in (
        "ASSESSMENT_MISSING_SOURCE_PRESENT", "OUTCOME_VALUE_DIFFERENT",
        "PERIOD_END_ONLY_LEGACY_PROJECTION",
    ):
        assert first["by_group"][group] == {"SELF_CONSISTENT_NOT_INDEPENDENT": 1}
    assert first["transactional_writer_implemented"] is False
    assert first["rollback_writer_implemented"] is False
    assert first["historical_writes_authorized"] == 0


def test_v9_preflight_duplicates_fail_closed_and_never_emit_writer():
    import pytest
    from tools.audit_legacy_case_parity_readonly import summarize_reconciliation_preflight
    proposal = {
        "group": "OUTCOME_MISSING", "legacy_inspection_id": 10,
        "site_legacy_id": 2, "owner": "inspection_outcome",
        "case_id": "case10", "owner_id": "outcome10",
        "owner_updated_at": "timestamp",
        "before": {"outcome_result": None},
        "after": {"outcome_result": "A"},
    }
    with pytest.raises(ValueError, match="BLOCKED_DUPLICATE_PREFLIGHT_PROPOSAL"):
        summarize_reconciliation_preflight([proposal, dict(proposal)])


def test_v9_owner_freshness_timestamp_required_even_with_matching_values():
    from tools.audit_legacy_case_parity_readonly import reconciliation_preflight_guard
    proposal = {
        "legacy_inspection_id": 7, "site_legacy_id": 1,
        "case_id": "case7", "owner_id": "assessment7",
        "owner": "case_assessment", "owner_updated_at": None,
        "before": {"assessment_result": None},
        "after": {"assessment_result": "Đạt"},
    }
    current = {
        "legacy_inspection_id": 7, "site_legacy_id": 1,
        "case_id": "case7", "owner_id": "assessment7",
        "owner_updated_at": None, "assessment_result": None,
    }
    assert reconciliation_preflight_guard(
        proposal, current
    ) == "BLOCKED_OWNER_VERSION_MISSING"


def test_v10_independent_second_snapshot_detects_stale_case_owner_and_values():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{
        "ID": "1455", "ID CƠ SỞ": "2", "Kết quả": "Đạt",
        "Đ. giá": "A", "Ngày K.tra": "15-17/10/2025",
    }]
    first = {
        "legacy_inspection_id": 1455, "legacy_site_id": 2,
        "case_id": "case1455", "assessment_id": "assessment1455",
        "assessment_updated_at": "v1", "outcome_id": "outcome1455",
        "outcome_updated_at": "v1",
        "assessment_result": None, "outcome_result": "Đạt",
        "inspected_on": "2025-10-17", "inspected_to_on": None,
    }
    def inspect(fresh):
        return compare_legacy_source_rows(
            source, [first], verification_rows=[fresh],
        )["read_only_preflight"]
    pass_report = inspect(dict(first))
    assert pass_report["verification_mode"] == "SECOND_INDEPENDENT_DB_SELECT"
    assert pass_report["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "PREFLIGHT_CONSISTENT_NOT_AUTHORIZED": 1
    }
    changed = inspect({**first, "outcome_updated_at": "v2"})
    assert changed["by_group"]["OUTCOME_VALUE_DIFFERENT"] == {
        "BLOCKED_STALE_IDENTITY_OR_VERSION": 1
    }
    assert changed["by_group"]["PERIOD_END_ONLY_LEGACY_PROJECTION"] == {
        "BLOCKED_STALE_IDENTITY_OR_VERSION": 1
    }
    assert changed["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "PREFLIGHT_CONSISTENT_NOT_AUTHORIZED": 1
    }
    changed_value = inspect({**first, "assessment_result": "Đạt"})
    assert changed_value["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "BLOCKED_BEFORE_VALUE_CHANGED": 1
    }
    changed_identity = inspect({**first, "case_id": "other-case"})
    assert changed_identity["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "BLOCKED_STALE_IDENTITY_OR_VERSION": 1
    }


def test_v10_second_snapshot_blocks_missing_and_duplicated_targets():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [{"ID": "1", "ID CƠ SỞ": "2", "Kết quả": "Đạt"}]
    row = {
        "legacy_inspection_id": 1, "legacy_site_id": 2,
        "case_id": "case1", "assessment_id": "assessment1",
        "assessment_updated_at": "v1", "assessment_result": None,
    }
    disappeared = compare_legacy_source_rows(
        src, [row], verification_rows=[],
    )["read_only_preflight"]
    assert disappeared["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "BLOCKED_INDEPENDENT_TARGET_DISAPPEARED": 1
    }
    duplicated = compare_legacy_source_rows(
        src, [row], verification_rows=[row, row],
    )["read_only_preflight"]
    assert duplicated["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "BLOCKED_INDEPENDENT_TARGET_AMBIGUOUS": 1
    }
    self_only = compare_legacy_source_rows(src, [row])["read_only_preflight"]
    assert self_only["verification_mode"] == "UNIT_SELF_CONSISTENCY_ONLY"
    assert self_only["by_group"]["ASSESSMENT_MISSING_SOURCE_PRESENT"] == {
        "SELF_CONSISTENT_NOT_INDEPENDENT": 1
    }


def test_v11_owner_bundle_merges_nonoverlapping_outcome_and_period_fields():
    from tools.audit_legacy_case_parity_readonly import summarize_owner_bundle_conflicts
    common = {
        "legacy_inspection_id": 1455, "site_legacy_id": 2,
        "case_id": "case1455", "owner_id": "outcome1455",
        "owner": "inspection_outcome", "owner_updated_at": "version1",
    }
    proposals = [
        {**common, "group": "OUTCOME_VALUE_DIFFERENT",
         "before": {"outcome_result": "Đạt"}, "after": {"outcome_result": "A"}},
        {**common, "group": "PERIOD_END_ONLY_LEGACY_PROJECTION",
         "before": {"inspected_on": "2025-10-17", "inspected_to_on": None},
         "after": {"inspected_on": "2025-10-15", "inspected_to_on": "2025-10-17"}},
    ]
    first = summarize_owner_bundle_conflicts(proposals)
    second = summarize_owner_bundle_conflicts(list(reversed(proposals)))
    assert first["owner_bundle_count"] == 1
    assert first["bundle_status_counts"] == {"BUNDLE_CONSISTENT_NOT_AUTHORIZED": 1}
    assert first["unique_field_counts"] == {
        "inspected_on": 1, "inspected_to_on": 1, "outcome_result": 1,
    }
    assert first["bundle_sha256"] == second["bundle_sha256"]
    assert first["owner_bundle_writes_authorized"] == 0


def test_v11_bundle_blocks_same_field_conflict_and_owner_version_drift():
    from tools.audit_legacy_case_parity_readonly import summarize_owner_bundle_conflicts
    base = {
        "legacy_inspection_id": 10, "site_legacy_id": 1,
        "case_id": "case10", "owner_id": "outcome10",
        "owner": "inspection_outcome", "owner_updated_at": "v1",
        "group": "OUTCOME_VALUE_DIFFERENT",
        "before": {"outcome_result": "B"}, "after": {"outcome_result": "A"},
    }
    disagree = {
        **base, "group": "ANOTHER_GROUP",
        "before": {"outcome_result": "C"}, "after": {"outcome_result": "D"},
    }
    report = summarize_owner_bundle_conflicts([base, disagree])
    assert report["bundle_status_counts"] == {"BLOCKED_OVERLAPPING_FIELD_CONFLICT": 1}
    changed = summarize_owner_bundle_conflicts([
        base, {**base, "group": "OTHER", "owner_updated_at": "v2"},
    ])
    assert changed["bundle_status_counts"] == {"BLOCKED_OWNER_IDENTITY_CONFLICT": 1}
    missing = summarize_owner_bundle_conflicts([
        {**base, "owner_id": None, "owner_updated_at": None},
    ])
    assert missing["bundle_status_counts"] == {
        "BLOCKED_MISSING_CHILD+BLOCKED_MISSING_VERSION": 1
    }
    assert all(
        report["owner_bundle_writes_authorized"] == 0
        for report in (report, changed, missing)
    )


def test_v12_bundle_gate_requires_all_independent_fields_and_rejects_partial_staleness():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "1455", "ID CƠ SỞ": "2", "Kết quả": "Đạt",
               "Đ. giá": "A", "Ngày K.tra": "15-17/10/2025"}]
    first = {
        "legacy_inspection_id": 1455, "legacy_site_id": 2,
        "case_id": "case1455", "assessment_id": "assessment1455",
        "assessment_updated_at": "v1", "outcome_id": "outcome1455",
        "outcome_updated_at": "v1", "assessment_result": None,
        "outcome_result": "Đạt", "inspected_on": "2025-10-17",
        "inspected_to_on": None,
    }
    def audit(fresh):
        return compare_legacy_source_rows(
            source, [first], verification_rows=[fresh],
        )["read_only_preflight"]["owner_bundle_independent_guard"]
    stable = audit(dict(first))
    assert stable["counts"] == {
        "OWNER_ALL_FIELDS_INDEPENDENTLY_CONSISTENT_NOT_AUTHORIZED": 2,
    }
    changed = audit({**first, "outcome_result": "A"})
    assert changed["counts"] == {
        "OWNER_ALL_FIELDS_INDEPENDENTLY_CONSISTENT_NOT_AUTHORIZED": 1,
        "OWNER_BLOCKED_OR_UNVERIFIED": 1,
    }
    details, = changed["bounded_examples"]["OWNER_BLOCKED_OR_UNVERIFIED"]
    assert details["owner"] == "inspection_outcome"
    assert details["field_guard_results"] == [
        "BLOCKED_BEFORE_VALUE_CHANGED", "PREFLIGHT_CONSISTENT_NOT_AUTHORIZED"
    ]
    assert changed["write_authorized"] is False
    self_check = compare_legacy_source_rows(
        source, [first],
    )["read_only_preflight"]["owner_bundle_independent_guard"]
    assert self_check["counts"] == {"OWNER_SELF_CHECK_ONLY_NOT_AUTHORIZED": 2}


def test_v13_persisted_segment_crosscheck_distinguishes_match_conflict_and_missing():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "20/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "21-22/10/2025"},
        {"ID": "4", "ID CƠ SỞ": "2", "Ngày K.tra": "23-24/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": i, "legacy_site_id": 2,
         "outcome_id": f"outcome{i}", "inspected_on": None,
         "inspected_to_on": None}
        for i in range(1, 5)
    ]
    segs = [
        {"inspection_outcome_id": "outcome1", "ordinal": 1,
         "started_on": "2025-10-15", "ended_on": "2025-10-17"},
        {"inspection_outcome_id": "outcome2", "ordinal": 1,
         "started_on": "2025-10-21", "ended_on": "2025-10-21"},
        {"inspection_outcome_id": "outcome3", "ordinal": 1,
         "started_on": "2025-10-21", "ended_on": "2025-10-22"},
        {"inspection_outcome_id": "outcome3", "ordinal": 2,
         "started_on": "2025-10-24", "ended_on": "2025-10-24"},
    ]
    result = compare_legacy_source_rows(
        source, target, segment_rows=segs,
    )["persisted_period_segment_evidence"]
    assert result["verification_mode"] == "READ_ONLY_PERSISTED_SEGMENT_QUERY"
    assert result["counts"] == {
        "EXACT_SINGLE_SEGMENT_MATCH": 1,
        "SINGLE_SEGMENT_CONFLICT": 1,
        "MULTIPLE_PERSISTED_SEGMENTS": 1,
        "NO_PERSISTED_SEGMENTS": 1,
    }
    assert result["sample_legacy_ids"]["NO_PERSISTED_SEGMENTS"] == [4]
    assert result["historical_writes_authorized"] == 0
    unknown = compare_legacy_source_rows(source, target)[
        "persisted_period_segment_evidence"
    ]
    assert unknown["verification_mode"] == "SEGMENTS_NOT_QUERIED"
    assert unknown["counts"] == {"SEGMENTS_NOT_QUERIED": 4}


def test_v14_inventory_detects_missing_source_visits_for_single_and_disconnected_cases():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15/10/2025"},
    ]
    targets = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "outcome_id": "outcome1"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "outcome_id": "outcome2"},
    ]
    report = compare_legacy_source_rows(src, targets, segment_rows=[])
    inventory = report["source_visit_sequence_inventory"]
    assert inventory["status_counts"] == {
        "1_VISITS:MISSING_ALL_SOURCE_VISITS": 1,
        "2_VISITS:MISSING_ALL_SOURCE_VISITS": 1,
    }
    assert inventory["bounded_legacy_ids"]["2_VISITS:MISSING_ALL_SOURCE_VISITS"] == [2]
    second, = [
        item for item in inventory["bounded_source_witnesses"]
        if item["legacy_inspection_id"] == 2
    ]
    assert len(second["expected_visits"]) == 2
    assert second["persisted_visits"] == []
    assert second["write_authorized"] is False
    assert inventory["historical_writes_authorized"] == 0


def test_v14_inventory_proves_exact_source_sequence_and_detects_extra_visit():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15/10/2025"},
    ]
    targets = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2, "outcome_id": "o1"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2, "outcome_id": "o2"},
    ]
    segments = [
        {"inspection_outcome_id": "o1", "ordinal": 1,
         "started_on": "2025-10-15", "ended_on": "2025-10-17"},
        {"inspection_outcome_id": "o2", "ordinal": 1,
         "started_on": "2025-10-10", "ended_on": "2025-10-10"},
        {"inspection_outcome_id": "o2", "ordinal": 2,
         "started_on": "2025-10-15", "ended_on": "2025-10-15"},
        {"inspection_outcome_id": "o2", "ordinal": 3,
         "started_on": "2025-10-16", "ended_on": "2025-10-16"},
    ]
    report = compare_legacy_source_rows(src, targets, segment_rows=segments)
    assert report["source_visit_sequence_inventory"]["status_counts"] == {
        "1_VISITS:EXACT_SOURCE_VISIT_SEQUENCE": 1,
        "2_VISITS:VISIT_SEQUENCE_CONFLICT": 1,
    }
    assert report["historical_corrections_authorized"] == 0


def test_v15_visit_admission_proves_1437_segments_for_stable_missing_owners():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15/10/2025"},
    ]
    rows = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "case_id": "case1", "outcome_id": "outcome1", "outcome_updated_at": "v1",
         "inspected_on": "2025-10-17", "inspected_to_on": None,
         "inspection_period_state": None},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "case_id": "case2", "outcome_id": "outcome2", "outcome_updated_at": "v1",
         "inspected_on": None, "inspected_to_on": None,
         "inspection_period_state": None},
    ]
    result = compare_legacy_source_rows(
        src, rows, verification_rows=list(reversed(rows)),
        segment_rows=[], verification_segment_rows=[],
    )["source_visit_restore_preview"]
    assert result["status_counts"] == {"SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED": 2}
    assert result["expected_segment_counts_by_status"] == {
        "SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED": 3,
    }
    assert result["writes_authorized"] == 0
    assert result["transactional_writer_implemented"] is False
    assert result["rollback_writer_implemented"] is False


def test_v15_visit_admission_blocks_owner_state_drift_and_independent_segment_insert():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}]
    row = {
        "legacy_inspection_id": 1, "legacy_site_id": 2, "case_id": "case1",
        "outcome_id": "o1", "outcome_updated_at": "v1",
        "inspected_on": "2025-10-17", "inspected_to_on": None,
        "inspection_period_state": "KNOWN",
    }
    def inventory(fresh, second_segments):
        return compare_legacy_source_rows(
            src, [row], verification_rows=[fresh],
            segment_rows=[], verification_segment_rows=second_segments,
        )["source_visit_restore_preview"]["status_counts"]
    assert inventory({**row, "inspection_period_state": "PENDING_INPUT"}, []) == {
        "BLOCKED_OWNER_OR_PROJECTION_STALE": 1
    }
    new_segment = [{"inspection_outcome_id": "o1", "ordinal": 1,
                    "started_on": "2025-10-15", "ended_on": "2025-10-17"}]
    assert inventory(row, new_segment) == {
        "BLOCKED_SEGMENTS_CHANGED_BETWEEN_READS": 1
    }
    assert inventory({**row, "outcome_updated_at": "v2"}, []) == {
        "BLOCKED_OWNER_OR_PROJECTION_STALE": 1
    }


def test_v15_visit_admission_rejects_existing_or_missing_owner_and_without_second_read():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}]
    row = {"legacy_inspection_id": 1, "legacy_site_id": 2,
           "case_id": "case1", "outcome_id": "o1",
           "outcome_updated_at": "v1"}
    seg = {"inspection_outcome_id": "o1", "ordinal": 1,
           "started_on": "2025-10-15", "ended_on": "2025-10-17"}
    present = compare_legacy_source_rows(
        src, [row], verification_rows=[row],
        segment_rows=[seg], verification_segment_rows=[seg],
    )["source_visit_restore_preview"]
    assert present["status_counts"] == {"BLOCKED_PERSISTED_VISITS_EXIST": 1}
    missing_child = compare_legacy_source_rows(
        src, [{**row, "outcome_id": None}],
        verification_rows=[{**row, "outcome_id": None}],
        segment_rows=[], verification_segment_rows=[],
    )["source_visit_restore_preview"]
    assert missing_child["status_counts"] == {
        "BLOCKED_MISSING_CASE_OR_OUTCOME_OWNER": 1
    }
    no_second = compare_legacy_source_rows(
        src, [row], segment_rows=[],
    )["source_visit_restore_preview"]
    assert no_second["status_counts"] == {"BLOCKED_NO_INDEPENDENT_SNAPSHOT": 1}


def test_v16_lifecycle_risk_distinguishes_active_case_and_same_site_certificate():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "19/10/2025"},
    ]
    common = {
        "legacy_site_id": 2,
        "case_state": "APPLICATION_RECEIVED",
        "inspection_event_count": 0, "inspection_decision_count": 0,
        "site_certificate_context_count": 0,
        "outcome_final_evaluation": None,
        "outcome_minutes_recorded_on": None,
    }
    rows = [
        {**common, "legacy_inspection_id": 1, "case_id": "case1",
         "outcome_id": "outcome1", "outcome_updated_at": "v1"},
        {**common, "legacy_inspection_id": 2, "case_id": "case2",
         "outcome_id": "outcome2", "outcome_updated_at": "v2",
         "case_state": "CERTIFIED", "inspection_event_count": 3,
         "site_certificate_context_count": 2,
         "outcome_final_evaluation": "Đạt"},
    ]
    report = compare_legacy_source_rows(
        source, rows, verification_rows=list(reversed(rows)),
        segment_rows=[], verification_segment_rows=[],
    )
    risk = report["lifecycle_provenance_risk"]
    assert risk["guard_counts"] == {
        "NO_FLAGGED_SIGNALS_STILL_NOT_AUTHORIZED": 1,
        "REQUIRES_INDEPENDENT_LIFECYCLE_REVIEW": 1,
    }
    assert risk["signal_counts"]["NONINITIAL_CASE_STATE"] == 1
    assert risk["signal_counts"]["INSPECTION_EVENTS_PRESENT"] == 1
    assert risk["signal_counts"]["SITE_CERTIFICATE_CONTEXT_NOT_CASE_LINK"] == 1
    assert risk["absence_of_signals_proves_unchanged"] is False
    assert risk["historical_writes_authorized"] == 0
    assert report["source_visit_restore_preview"]["status_counts"] == {
        "SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED": 2,
    }


def test_v16_lifecycle_review_never_reclassifies_source_placeholder_into_visit():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    report = compare_legacy_source_rows(
        [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "-"}],
        [{"legacy_inspection_id": 1, "legacy_site_id": 2,
          "case_state": "CERTIFIED", "inspection_event_count": 9,
          "case_id": "case1", "outcome_id": "outcome1"}],
        verification_rows=[], segment_rows=[], verification_segment_rows=[],
    )
    assert report["source_visit_restore_preview"]["status_counts"] == {}
    assert report["lifecycle_provenance_risk"]["signal_counts"] == {}
    assert report["historical_corrections_authorized"] == 0


def test_v17_lifecycle_patterns_distinguish_identical_guard_with_different_signals():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "19/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "20/10/2025"},
    ]
    first = {
        "legacy_site_id": 2, "case_state": "APPLICATION_RECEIVED",
        "inspection_event_count": 0, "inspection_decision_count": 0,
        "site_certificate_context_count": 0,
        "outcome_final_evaluation": None, "outcome_minutes_recorded_on": None,
    }
    target = [
        {**first, "legacy_inspection_id": 1, "case_id": "case1",
         "outcome_id": "o1", "outcome_updated_at": "v1",
         "inspection_period_state": "KNOWN", "inspected_on": "2025-10-15",
         "inspected_to_on": "2025-10-17"},
        {**first, "legacy_inspection_id": 2, "case_id": "case2",
         "outcome_id": "o2", "outcome_updated_at": "v1",
         "inspection_event_count": 1, "inspection_period_state": None,
         "inspected_on": "2025-10-19", "inspected_to_on": None},
        {**first, "legacy_inspection_id": 3, "case_id": "case3",
         "outcome_id": "o3", "outcome_updated_at": "v1",
         "case_state": "CERTIFIED", "inspection_period_state": "UNRESOLVED",
         "inspected_on": "2025-10-20", "inspected_to_on": "2025-10-20"},
    ]
    report = compare_legacy_source_rows(
        src, target, verification_rows=target,
        segment_rows=[], verification_segment_rows=[],
    )
    risk = report["lifecycle_provenance_risk"]
    assert risk["signal_pattern_counts"] == {
        "NO_CHECKED_LIFECYCLE_SIGNAL": 1,
        "INSPECTION_EVENTS_PRESENT": 1,
        "NONINITIAL_CASE_STATE": 1,
    }
    assert risk["visit_context_strata"] == {
        "SCALAR_PERIOD_EXACT_SEGMENT_MISSING": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING": 1,
        "PERIOD_STATE_NOT_KNOWN_REQUIRES_REVIEW": 1,
    }
    assert risk["visit_context_segments"] == {
        "SCALAR_PERIOD_EXACT_SEGMENT_MISSING": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING": 1,
        "PERIOD_STATE_NOT_KNOWN_REQUIRES_REVIEW": 1,
    }
    assert sum(risk["visit_context_strata"].values()) == 3
    assert risk["strata_are_approval"] is False
    assert risk["historical_writes_authorized"] == 0


def test_v17_multivisit_context_remains_distinct_from_scalar_date_projections():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "2", "ID CƠ SỞ": "2",
               "Ngày K.tra": "10/10/2025; 15/10/2025"}]
    target = [{
        "legacy_inspection_id": 2, "legacy_site_id": 2,
        "case_id": "case2", "outcome_id": "outcome2",
        "outcome_updated_at": "v1", "inspected_on": None,
        "inspected_to_on": None, "inspection_period_state": "KNOWN",
    }]
    v = compare_legacy_source_rows(
        source, target, verification_rows=target,
        segment_rows=[], verification_segment_rows=[],
    )["lifecycle_provenance_risk"]
    assert v["visit_context_strata"] == {
        "MULTIVISIT_REQUIRES_SEQUENCE_REVIEW": 1,
    }
    assert v["visit_context_segments"] == {
        "MULTIVISIT_REQUIRES_SEQUENCE_REVIEW": 2,
    }
    assert v["strata_are_approval"] is False


def test_v18_single_visit_scalar_subtypes_are_exclusive_and_preserve_unexplained_review():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    dates = [
        ("2025-10-15", "2025-10-17"),  # exact
        ("2025-10-17", None),          # old end-only projection
        ("2025-10-15", None),          # multiday end missing
        (None, None),                  # both missing
        ("2025-10-16", "2025-10-17"),  # genuinely different
    ]
    src = [
        {"ID": str(i), "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}
        for i in range(1, 6)
    ]
    src.append({"ID": "6", "ID CƠ SỞ": "2", "Ngày K.tra": "18/10/2025"})
    rows = [
        {"legacy_inspection_id": i, "legacy_site_id": 2,
         "case_id": f"case{i}", "outcome_id": f"outcome{i}",
         "outcome_updated_at": "v1", "inspection_period_state": None,
         "case_state": "APPLICATION_RECEIVED", "inspected_on": start,
         "inspected_to_on": end}
        for i, (start, end) in enumerate(dates, 1)
    ]
    rows.append({
        "legacy_inspection_id": 6, "legacy_site_id": 2,
        "case_id": "case6", "outcome_id": "outcome6",
        "outcome_updated_at": "v1", "inspection_period_state": None,
        "inspected_on": "2025-10-18", "inspected_to_on": None,
    })
    risk = compare_legacy_source_rows(
        src, rows, verification_rows=rows,
        segment_rows=[], verification_segment_rows=[],
    )["lifecycle_provenance_risk"]
    subt = risk["single_visit_scalar_subtypes"]
    counts = subt["counts"]
    assert counts == {
        "SCALAR_PERIOD_EXACT_SEGMENT_MISSING:FULL_PERIOD_MATCH": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:END_ONLY_LEGACY_PROJECTION": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:MULTIDAY_END_MISSING": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:BOTH_DATES_MISSING": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW": 1,
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:SINGLE_DAY_END_MISSING": 1,
    }
    assert sum(counts.values()) == 6
    assert subt["sample_legacy_ids"][
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW"
    ] == [5]
    assert subt["other_mismatch_requires_individual_review"] is True
    assert subt["writes_authorized"] == 0
    assert risk["strata_are_approval"] is False


def test_v18_multivisit_never_enters_scalar_subtype_inventory():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "2", "ID CƠ SỞ": "2",
               "Ngày K.tra": "10/10/2025; 15/10/2025"}]
    target = [{"legacy_inspection_id": 2, "legacy_site_id": 2,
               "case_id": "case2", "outcome_id": "outcome2",
               "outcome_updated_at": "v1", "inspected_on": None,
               "inspected_to_on": None, "inspection_period_state": None}]
    risk = compare_legacy_source_rows(
        source, target, verification_rows=target,
        segment_rows=[], verification_segment_rows=[],
    )["lifecycle_provenance_risk"]
    assert risk["single_visit_scalar_subtypes"]["counts"] == {}
    assert risk["visit_context_strata"] == {
        "MULTIVISIT_REQUIRES_SEQUENCE_REVIEW": 1
    }


def test_v19_unexplained_period_review_covers_all_temporal_relations():
    import pytest
    from tools.audit_legacy_case_parity_readonly import classify_unexplained_period_mismatch
    source_start, source_end = "2025-10-15", "2025-10-17"
    cases = [
        (None, "2025-10-16", "TARGET_END_WITHOUT_START"),
        ("2025-10-18", "2025-10-16", "TARGET_REVERSED_RANGE"),
        ("2025-10-14", None, "START_ONLY_EARLIER_THAN_SOURCE"),
        ("2025-10-18", None, "START_ONLY_LATER_THAN_SOURCE"),
        ("2025-10-16", None, "START_ONLY_WITHIN_SOURCE_RANGE"),
        ("2025-10-14", "2025-10-14", "SINGLE_DAY_BEFORE_SOURCE"),
        ("2025-10-18", "2025-10-18", "SINGLE_DAY_AFTER_SOURCE"),
        ("2025-10-16", "2025-10-16", "SINGLE_DAY_WITHIN_SOURCE_RANGE"),
        ("2025-10-11", "2025-10-12", "RANGE_ENTIRELY_BEFORE_SOURCE"),
        ("2025-10-19", "2025-10-20", "RANGE_ENTIRELY_AFTER_SOURCE"),
        ("2025-10-14", "2025-10-18", "TARGET_RANGE_CONTAINS_SOURCE"),
        ("2025-10-16", "2025-10-17", "TARGET_RANGE_WITHIN_SOURCE"),
        ("2025-10-14", "2025-10-16", "PARTIALLY_OVERLAPPING_RANGE"),
    ]
    for start, end, expected in cases:
        assert classify_unexplained_period_mismatch(
            source_start, source_end, start, end,
        ) == expected


def test_v19_explained_projection_cannot_enter_unexplained_review():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2025-10-17", "inspected_to_on": None},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2025-10-15", "inspected_to_on": None},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "inspected_on": "2025-10-16", "inspected_to_on": "2025-10-18"},
    ]
    report = compare_legacy_source_rows(source, target)
    review = report["lifecycle_provenance_risk"]["unexplained_scalar_period_review"]
    assert review["category_counts"] == {"PARTIALLY_OVERLAPPING_RANGE": 1}
    assert review["category_legacy_ids"] == {"PARTIALLY_OVERLAPPING_RANGE": [3]}
    assert review["bounded_witnesses"][0]["persisted_dates"] == [
        "2025-10-16", "2025-10-18",
    ]
    assert review["category_is_auto_repair"] is False
    assert review["historical_writes_authorized"] == 0
    assert report["historical_corrections_authorized"] == 0


def test_v19_disconnected_source_visits_remain_outside_scalar_review():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    report = compare_legacy_source_rows(
        [{"ID": "1", "ID CƠ SỞ": "2",
          "Ngày K.tra": "10/10/2025; 15/10/2025"}],
        [{"legacy_inspection_id": 1, "legacy_site_id": 2,
          "inspected_on": "2025-10-12", "inspected_to_on": None}],
        segment_rows=[], verification_segment_rows=[],
    )
    review = report["lifecycle_provenance_risk"]["unexplained_scalar_period_review"]
    assert review["category_counts"] == {}
    assert report["historical_corrections_authorized"] == 0


def test_v20_lifecycle_context_freshness_flags_changes_even_when_period_owner_is_stable():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}]
    row = {
        "legacy_inspection_id": 1, "legacy_site_id": 2,
        "case_id": "case1", "case_updated_at": "v1",
        "case_state": "APPLICATION_RECEIVED",
        "outcome_id": "outcome1", "outcome_updated_at": "out-v1",
        "inspection_event_count": 0,
        "inspection_decision_count": 0,
        "site_certificate_context_count": 0,
        "outcome_final_evaluation": None,
        "outcome_minutes_recorded_on": None,
        "inspection_period_state": None,
        "inspected_on": "2025-10-17", "inspected_to_on": None,
    }
    def freshness(new):
        return compare_legacy_source_rows(
            source, [row], verification_rows=[new],
            segment_rows=[], verification_segment_rows=[],
        )["lifecycle_provenance_risk"]["independent_context_freshness"]["counts"]
    assert freshness(dict(row)) == {"LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED": 1}
    assert freshness({**row, "case_state": "CERTIFIED"}) == {
        "LIFECYCLE_CONTEXT_CHANGED_REQUIRES_NEW_AUDIT": 1,
    }
    assert freshness({**row, "case_updated_at": "v2"}) == {
        "LIFECYCLE_CONTEXT_CHANGED_REQUIRES_NEW_AUDIT": 1,
    }
    assert freshness({**row, "inspection_event_count": 1}) == {
        "LIFECYCLE_CONTEXT_CHANGED_REQUIRES_NEW_AUDIT": 1,
    }
    assert freshness({**row, "site_certificate_context_count": 1}) == {
        "LIFECYCLE_CONTEXT_CHANGED_REQUIRES_NEW_AUDIT": 1,
    }


def test_v20_lifecycle_without_independent_observation_cannot_be_considered_fresh():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}]
    row = {"legacy_inspection_id": 1, "legacy_site_id": 2,
           "case_id": "case1", "outcome_id": "o1"}
    without = compare_legacy_source_rows(
        source, [row],
    )["lifecycle_provenance_risk"]["independent_context_freshness"]
    assert without["counts"] == {"LIFECYCLE_SECOND_READ_MISSING": 1}
    assert without["writes_authorized"] == 0
    missing = compare_legacy_source_rows(
        source, [row], verification_rows=[],
    )["lifecycle_provenance_risk"]["independent_context_freshness"]
    assert missing["counts"] == {"LIFECYCLE_SECOND_READ_CASE_DISAPPEARED": 1}
    duplicate = compare_legacy_source_rows(
        source, [row], verification_rows=[row, row],
    )["lifecycle_provenance_risk"]["independent_context_freshness"]
    assert duplicate["counts"] == {"LIFECYCLE_SECOND_READ_AMBIGUOUS": 1}


def test_v21_unexplained_date_lineage_is_evidence_only_and_counts_multiple_exact_matches():
    from tools.audit_legacy_case_parity_readonly import (
        classify_unexplained_date_lineage, compare_legacy_source_rows,
    )
    details = classify_unexplained_date_lineage(
        actual_start="2025-10-25",
        source_start="2025-10-15", source_end="2025-10-17",
        candidate_dates={
            "minutes_recorded_on": "2025-10-25",
            "inspection_decision_date": "2025-10-25",
            "assessment_date": "2025-10-20T12:00:00",
            "application_submitted_on": None,
        },
    )
    assert details["exact_other_owner_matches"] == [
        "inspection_decision_date", "minutes_recorded_on",
    ]
    assert details["gap_from_source_end_days"] == 8
    assert details["review_required"] is True
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2025-10-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-25",
         "decision_date": "2025-10-25"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2025-10-10", "inspected_to_on": None},
    ]
    info = compare_legacy_source_rows(src, target)[
        "lifecycle_provenance_risk"]["unexplained_scalar_period_review"]
    assert info["category_counts"] == {
        "START_ONLY_EARLIER_THAN_SOURCE": 1,
        "START_ONLY_LATER_THAN_SOURCE": 1,
    }
    assert info["other_owner_date_match_counts"] == {
        "inspection_decision_date+minutes_recorded_on": 1,
        "NO_EXACT_OTHER_FIELD_DATE_MATCH": 1,
    }
    assert info["gap_from_source_end_bands"] == {
        "8_30_DAYS": 1, "NEGATIVE": 1,
    }
    assert info["date_matches_do_not_prove_causation"] is True
    assert info["historical_writes_authorized"] == 0


def test_v21_date_lineage_does_not_conclude_error_from_calendar_coincidence():
    from tools.audit_legacy_case_parity_readonly import classify_unexplained_date_lineage
    d = classify_unexplained_date_lineage(
        actual_start="2013-09-11", source_start="2003-09-10",
        source_end="2003-09-11", candidate_dates={
            "inspection_decision_date": "2013-09-11",
            "minutes_recorded_on": "nonsense",
        },
    )
    assert d["same_month_day_as_source_end"] is True
    assert d["gap_from_source_end_days"] > 365
    assert d["exact_other_owner_matches"] == ["inspection_decision_date"]
    assert d["review_required"] is True


def test_v22_all_unexplained_dates_alias_minutes_without_implying_write_authority():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2025-10-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-25"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2025-10-10", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-10"},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "inspected_on": "2025-10-20", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-21"},
    ]
    report = compare_legacy_source_rows(source, target)
    e = report["lifecycle_provenance_risk"]["unexplained_scalar_period_review"]
    alias = e["minutes_date_alias_evidence"]
    assert alias["counts"] == {
        "TARGET_START_EQUALS_MINUTES_RECORDED": 2,
        "TARGET_START_NOT_MINUTES_RECORDED": 1,
    }
    assert alias["chronology_by_alias"]["TARGET_START_EQUALS_MINUTES_RECORDED"] == {
        "START_ONLY_EARLIER_THAN_SOURCE": 1,
        "START_ONLY_LATER_THAN_SOURCE": 1,
    }
    assert alias["legacy_ids"]["TARGET_START_EQUALS_MINUTES_RECORDED"] == [1, 2]
    assert alias["legacy_ids"]["TARGET_START_NOT_MINUTES_RECORDED"] == [3]
    assert alias["source_field_mapping_proven"] is False
    assert alias["same_day_does_not_prove_assignment"] is True
    assert alias["historical_writes_authorized"] == 0
    assert report["historical_corrections_authorized"] == 0


def test_v23_minutes_date_negative_control_covers_all_single_visit_scalar_shapes():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "4", "ID CƠ SỞ": "2",
         "Ngày K.tra": "10/10/2025; 15/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2025-10-15", "inspected_to_on": "2025-10-17",
         "outcome_minutes_recorded_on": "2025-10-19"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2025-10-17", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-17"},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "inspected_on": "2025-10-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-25"},
        {"legacy_inspection_id": 4, "legacy_site_id": 2,
         "inspected_on": None, "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-25"},
    ]
    report = compare_legacy_source_rows(source, target)
    controls = report["lifecycle_provenance_risk"][
        "single_visit_scalar_subtypes"]["minutes_date_negative_control"]
    by = controls["by_subtype"]
    assert by == {
        "SCALAR_PERIOD_EXACT_SEGMENT_MISSING:FULL_PERIOD_MATCH": {
            "START_DIFFERS_FROM_MINUTES": 1,
        },
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:END_ONLY_LEGACY_PROJECTION": {
            "START_EQUALS_MINUTES": 1,
        },
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW": {
            "START_EQUALS_MINUTES": 1,
        },
    }
    assert sum(sum(values.values()) for values in by.values()) == 3
    assert controls["control_cohort_is_all_single_visit_cases"] is True
    assert controls["historical_writes_authorized"] == 0
    assert report["historical_corrections_authorized"] == 0


def test_v23_missing_minutes_date_does_not_count_as_an_exact_alias():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    result = compare_legacy_source_rows(
        [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"}],
        [{"legacy_inspection_id": 1, "legacy_site_id": 2,
          "inspected_on": "2025-10-15",
          "inspected_to_on": "2025-10-17"}],
    )
    by = result["lifecycle_provenance_risk"]["single_visit_scalar_subtypes"][
        "minutes_date_negative_control"]["by_subtype"]
    assert by["SCALAR_PERIOD_EXACT_SEGMENT_MISSING:FULL_PERIOD_MATCH"] == {
        "MINUTES_DATE_ABSENT": 1,
    }


def test_operator_business_rule_minutes_and_inspection_dates_remain_independent():
    """Minutes may be later than actual visit; equality is not authority to change either."""
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2016-03-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2016-03-25"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2016-03-10", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2016-03-10"},
    ]
    result = compare_legacy_source_rows(src, target)
    evidence = result["lifecycle_provenance_risk"]["unexplained_scalar_period_review"]
    assert evidence["category_counts"] == {
        "START_ONLY_EARLIER_THAN_SOURCE": 1,
        "START_ONLY_LATER_THAN_SOURCE": 1,
    }
    assert evidence["minutes_date_alias_evidence"]["counts"] == {
        "TARGET_START_EQUALS_MINUTES_RECORDED": 2,
    }
    assert evidence["minutes_date_alias_evidence"]["source_field_mapping_proven"] is False
    assert evidence["category_is_auto_repair"] is False
    assert result["historical_corrections_authorized"] == 0
    assert result["read_only_preflight"]["historical_writes_authorized"] == 0


def test_v24_minutes_date_is_independent_and_earlier_minutes_only_flags_review():
    from tools.audit_legacy_case_parity_readonly import classify_minutes_chronology
    visits = [(1, "2025-10-10", "2025-10-10"),
              (2, "2025-10-15", "2025-10-17")]
    assert classify_minutes_chronology(visits, "2025-10-17") == (
        "MINUTES_ON_LAST_SOURCE_VISIT", 0,
    )
    assert classify_minutes_chronology(visits, "2025-10-25") == (
        "MINUTES_AFTER_LAST_SOURCE_VISIT", 8,
    )
    assert classify_minutes_chronology(visits, "2025-10-15") == (
        "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW", -2,
    )
    assert classify_minutes_chronology(visits, None) == (
        "MINUTES_DATE_NOT_RECORDED", None,
    )
    assert classify_minutes_chronology(visits, "invalid") == (
        "MINUTES_DATE_UNPARSEABLE_REVIEW", None,
    )


def test_v24_minutes_chronology_uses_last_visit_not_scalar_projection():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": None, "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2025-10-16"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2016-03-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2016-03-25"},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "inspected_on": "2016-03-12", "inspected_to_on": None,
         "outcome_minutes_recorded_on": None},
    ]
    audit = compare_legacy_source_rows(src, target)
    chronology = audit["independent_minutes_chronology"]
    assert chronology["status_counts"] == {
        "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW": 1,
        "MINUTES_AFTER_LAST_SOURCE_VISIT": 1,
        "MINUTES_DATE_NOT_RECORDED": 1,
    }
    assert chronology["by_source_visit_count"]["2"] == {
        "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW": 1,
    }
    assert chronology["reference_date"] == "LAST_SOURCE_VISIT_END_NOT_SCALAR_INSPECTED_ON"
    assert chronology["minutes_and_inspection_are_independent"] is True
    assert chronology["earlier_minutes_is_review_not_auto_correction"] is True
    assert chronology["writes_authorized"] == 0


def test_v25_minutes_before_final_visit_is_review_only_not_an_error():
    from tools.audit_legacy_case_parity_readonly import classify_early_minutes_evidence
    one = [(1, "2025-10-15", "2025-10-17")]
    assert classify_early_minutes_evidence(one, "2025-10-14") == (
        "MINUTES_BEFORE_ALL_VISITS_REVIEW"
    )
    assert classify_early_minutes_evidence(one, "2025-10-15") == (
        "MINUTES_DURING_SOURCE_VISIT_BEFORE_FINAL_DAY_REVIEW"
    )
    assert classify_early_minutes_evidence(one, "2025-10-16") == (
        "MINUTES_DURING_SOURCE_VISIT_BEFORE_FINAL_DAY_REVIEW"
    )
    assert classify_early_minutes_evidence(one, "2025-10-17") == (
        "NOT_EARLIER_THAN_LAST_VISIT"
    )
    two = [(1, "2025-10-10", "2025-10-10"),
           (2, "2025-10-15", "2025-10-17")]
    assert classify_early_minutes_evidence(two, "2025-10-10") == (
        "MINUTES_WITHIN_PRIOR_VISIT_REVIEW"
    )
    assert classify_early_minutes_evidence(two, "2025-10-12") == (
        "MINUTES_BETWEEN_SOURCE_VISITS_REVIEW"
    )
    assert classify_early_minutes_evidence(two, "2025-10-15") == (
        "MINUTES_DURING_SOURCE_VISIT_BEFORE_FINAL_DAY_REVIEW"
    )


def test_v25_earlier_minutes_cases_are_partitioned_without_writes():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    src = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15-17/10/2025"},
    ]
    target = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "outcome_minutes_recorded_on": "2025-10-15"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "outcome_minutes_recorded_on": "2025-10-11"},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "outcome_minutes_recorded_on": "2025-10-12"},
    ]
    report = compare_legacy_source_rows(src, target)
    chronology = report["independent_minutes_chronology"]
    assert chronology["status_counts"] == {
        "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW": 3,
    }
    review = chronology["early_minutes_evidence_review"]
    assert review["counts"] == {
        "MINUTES_BEFORE_ALL_VISITS_REVIEW": 1,
        "MINUTES_BETWEEN_SOURCE_VISITS_REVIEW": 1,
        "MINUTES_DURING_SOURCE_VISIT_BEFORE_FINAL_DAY_REVIEW": 1,
    }
    assert review["by_visit_count"]["2"] == {
        "MINUTES_BETWEEN_SOURCE_VISITS_REVIEW": 1,
    }
    assert review["earlier_is_review_not_invalid"] is True
    assert review["historical_writes_authorized"] == 0
    assert report["historical_corrections_authorized"] == 0


def test_v26_independent_source_minutes_prove_three_way_lineage_without_repair():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "2016-03-25 00:00:00+00:00"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "-"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "20-03-2016; 22-03-2016"},
        {"ID": "4", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "2016-03-12 00:00:00+00:00"},
    ]
    targets = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2016-03-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2016-03-25"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2016-03-12", "inspected_to_on": None,
         "outcome_minutes_recorded_on": None},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "inspected_on": "2016-03-12", "inspected_to_on": None,
         "outcome_minutes_recorded_on": None},
        {"legacy_inspection_id": 4, "legacy_site_id": 2,
         "inspected_on": "2016-03-25", "inspected_to_on": None,
         "outcome_minutes_recorded_on": "2016-03-25"},
    ]
    report = compare_legacy_source_rows(source, targets)
    provenance = report["independent_source_minutes_lineage"]
    assert provenance["minutes_source_target_counts"] == {
        "EXACT_SOURCE_MINUTES_MATCH": 1,
        "SOURCE_MINUTES_EMPTY_TARGET_EMPTY": 1,
        "SOURCE_MINUTES_COMPLEX_OR_UNPARSEABLE_REVIEW": 1,
        "SOURCE_MINUTES_DIFFER_TARGET_REVIEW": 1,
    }
    assert provenance["target_inspected_vs_source_minutes"] == {
        "TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES": 1,
        "TARGET_INSPECTED_DIFFERS_FROM_SOURCE_MINUTES": 1,
    }
    assert provenance["minutes_source_target_ids"][
        "SOURCE_MINUTES_COMPLEX_OR_UNPARSEABLE_REVIEW"
    ] == [3]
    assert provenance["complex_minutes_are_not_coerced_to_scalar"] is True
    assert provenance["identical_dates_do_not_prove_historical_writer"] is True
    assert provenance["historical_writes_authorized"] == 0
    assert report["historical_corrections_authorized"] == 0


def test_v26_source_minutes_must_not_override_stored_minutes_or_visit():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    result = compare_legacy_source_rows(
        [{"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
          "B. bản": "2016-03-25 00:00:00+00:00"}],
        [{"legacy_inspection_id": 1, "legacy_site_id": 2,
          "inspected_on": "2016-03-25", "inspected_to_on": None,
          "outcome_minutes_recorded_on": None}],
    )
    lineage = result["independent_source_minutes_lineage"]
    assert lineage["minutes_source_target_counts"] == {
        "SOURCE_MINUTES_KNOWN_TARGET_MISSING": 1,
    }
    assert lineage["target_inspected_vs_source_minutes"] == {
        "TARGET_INSPECTED_EQUALS_SOURCE_MINUTES_ONLY": 1,
    }
    assert lineage["historical_writes_authorized"] == 0


def test_v26_source_minutes_lineage_cross_tab_is_exclusive_per_single_visit_case():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "2016-03-25 00:00:00+00:00"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "-"},
    ]
    actual = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2016-03-25",
         "outcome_minutes_recorded_on": "2016-03-25"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2016-03-11",
         "inspected_to_on": "2016-03-12"},
    ]
    v = compare_legacy_source_rows(source, actual)["independent_source_minutes_lineage"]
    subtype_key = (
        "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING:"
        "OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW"
    )
    assert v["minutes_source_target_by_scalar_subtype"][subtype_key] == {
        "EXACT_SOURCE_MINUTES_MATCH": 1,
    }
    assert v["inspected_alias_to_source_minutes_by_scalar_subtype"][subtype_key] == {
        "TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES": 1,
    }
    assert sum(
        sum(c.values()) for c in
        v["minutes_source_target_by_scalar_subtype"].values()
    ) == 2
    assert v["historical_writes_authorized"] == 0


def test_v27_source_minutes_partition_is_exclusive_and_preserves_disconnected_visits():
    from tools.audit_legacy_case_parity_readonly import classify_source_minutes_vs_visits
    visits = [(1, "2025-10-10", "2025-10-10"),
              (2, "2025-10-15", "2025-10-17")]
    expected = {
        "2025-10-09": "SOURCE_MINUTES_BEFORE_ALL_VISITS_REVIEW",
        "2025-10-10": "SOURCE_MINUTES_WITHIN_PRIOR_VISIT_REVIEW",
        "2025-10-12": "SOURCE_MINUTES_BETWEEN_VISITS_REVIEW",
        "2025-10-15": "SOURCE_MINUTES_DURING_LAST_VISIT_REVIEW",
        "2025-10-16": "SOURCE_MINUTES_DURING_LAST_VISIT_REVIEW",
        "2025-10-17": "SOURCE_MINUTES_ON_LAST_VISIT_END",
        "2025-10-18": "SOURCE_MINUTES_AFTER_LAST_VISIT",
    }
    assert {day: classify_source_minutes_vs_visits(visits, day)
            for day in expected} == expected
    assert classify_source_minutes_vs_visits(visits, None) == "NOT_APPLICABLE"
    assert classify_source_minutes_vs_visits([], "2025-10-17") == "NOT_APPLICABLE"


def test_v27_triple_equal_minutes_are_partitioned_against_source_not_target_date():
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "1", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "2016-03-25 00:00:00+00:00"},
        {"ID": "2", "ID CƠ SỞ": "2", "Ngày K.tra": "10/10/2025; 15-17/10/2025",
         "B. bản": "2025-10-10 00:00:00+00:00"},
        {"ID": "3", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "2016-03-12 00:00:00+00:00"},
        {"ID": "4", "ID CƠ SỞ": "2", "Ngày K.tra": "11-12/03/2016",
         "B. bản": "2016-03-12 00:00:00+00:00"},
    ]
    actual = [
        {"legacy_inspection_id": 1, "legacy_site_id": 2,
         "inspected_on": "2016-03-25", "outcome_minutes_recorded_on": "2016-03-25"},
        {"legacy_inspection_id": 2, "legacy_site_id": 2,
         "inspected_on": "2025-10-10", "outcome_minutes_recorded_on": "2025-10-10"},
        {"legacy_inspection_id": 3, "legacy_site_id": 2,
         "inspected_on": "2016-03-12", "outcome_minutes_recorded_on": "2016-03-12"},
        {"legacy_inspection_id": 4, "legacy_site_id": 2,
         "inspected_on": "2016-03-11", "outcome_minutes_recorded_on": "2016-03-12"},
    ]
    report = compare_legacy_source_rows(source, actual)
    lineage = report["independent_source_minutes_lineage"]
    assert lineage["triple_equal_source_minutes_vs_source_visits"] == {
        "SOURCE_MINUTES_AFTER_LAST_VISIT": 1,
        "SOURCE_MINUTES_ON_LAST_VISIT_END": 1,
        "SOURCE_MINUTES_WITHIN_PRIOR_VISIT_REVIEW": 1,
    }
    assert sum(lineage["triple_equal_source_minutes_vs_source_visits"].values()) == 3
    assert lineage["triple_equal_visit_relation_is_review_only"] is True
    assert lineage["historical_writes_authorized"] == 0
    assert report["historical_corrections_authorized"] == 0


def test_v28_chronology_independent_of_source_ordinal():
    from tools.audit_legacy_case_parity_readonly import (
        classify_source_minutes_vs_visits, classify_early_minutes_evidence,
    )
    visits = [(1, "2015-09-03", "2015-09-03"),
              (2, "2013-12-13", "2013-12-13")]
    for sequence in (visits, list(reversed(visits))):
        assert classify_source_minutes_vs_visits(sequence, "2013-12-13") == (
            "SOURCE_MINUTES_WITHIN_PRIOR_VISIT_REVIEW"
        )
        assert classify_early_minutes_evidence(sequence, "2013-12-13") == (
            "MINUTES_WITHIN_PRIOR_VISIT_REVIEW"
        )
    overlapping = [(1, "2025-01-01", "2025-01-20"),
                   (2, "2025-01-10", "2025-01-11")]
    assert classify_source_minutes_vs_visits(overlapping, "2025-01-10") == (
        "SOURCE_MINUTES_DURING_LAST_VISIT_REVIEW"
    )


def test_v32_case_review_ledger_is_complete_owner_bound_and_never_authorizes_write():
    from hashlib import sha256
    import json
    from tools.audit_legacy_case_parity_readonly import compare_legacy_source_rows
    source = [
        {"ID": "800", "ID CƠ SỞ": "2", "Ngày K.tra": "03/9/2015, 13/12/2013",
         "B. bản": "2013-12-13 00:00:00+00:00"},
        {"ID": "801", "ID CƠ SỞ": "2", "Ngày K.tra": "15-17/10/2025",
         "B. bản": "2025-10-18 00:00:00+00:00"},
    ]
    actual = [
        {"legacy_inspection_id": 800, "legacy_site_id": 2,
         "case_id": "case-800", "outcome_id": "outcome-800",
         "outcome_updated_at": "2026-01-01T00:00:00",
         "inspected_on": "2013-12-13", "outcome_minutes_recorded_on": "2013-12-13"},
        {"legacy_inspection_id": 801, "legacy_site_id": 2,
         "case_id": "case-801", "outcome_id": "outcome-801",
         "outcome_updated_at": "2026-01-01T00:00:00",
         "inspected_on": "2025-10-18", "outcome_minutes_recorded_on": "2025-10-18"},
    ]
    one = compare_legacy_source_rows(
        source, actual, verification_rows=[dict(x) for x in actual],
        segment_rows=[], verification_segment_rows=[],
    )
    two = compare_legacy_source_rows(
        source, actual, verification_rows=[dict(x) for x in actual],
        segment_rows=[], verification_segment_rows=[],
    )
    ledger = one["source_visit_case_review_ledger"]
    assert ledger["record_count"] == 2
    assert ledger["expected_segment_count"] == 3
    assert ledger["records"][0]["legacy_inspection_id"] == 800
    assert [x["ordinal"] for x in ledger["records"][0]["source_visits"]] == [1, 2]
    assert ledger["records"][0]["source_visits"][0]["started_on"] == "2015-09-03"
    assert ledger["records"][0]["source_visits"][1]["started_on"] == "2013-12-13"
    assert all(item["historical_write_authorized"] is False for item in ledger["records"])
    assert ledger["historical_writes_authorized"] == 0
    assert ledger["canonical_digest_sha256"] == two[
        "source_visit_case_review_ledger"]["canonical_digest_sha256"]
    assert ledger["canonical_digest_sha256"] == sha256(json.dumps(
        ledger["records"], ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False
    ).encode("utf-8")).hexdigest()
    assert one["source_visit_restore_preview"]["writes_authorized"] == 0
