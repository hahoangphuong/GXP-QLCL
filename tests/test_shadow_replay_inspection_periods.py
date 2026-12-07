"""Offline fail-closed contracts for full-candidate shadow replay on disposable PG."""
from datetime import date
from types import SimpleNamespace

import pytest

from tools import shadow_replay_inspection_periods as shadow


@pytest.mark.parametrize("address", [
    "10.0.0.1", "127.0.0.2", "8.8.8.8", "::ffff:127.0.0.1",
    "127.0.0.1/32", None, "INVALID",
])
def test_shadow_rejects_non_exact_loopback(address):
    with pytest.raises(RuntimeError, match="POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE"):
        shadow._require_actual_loopback_server("gxp_qlcl_test", address)


@pytest.mark.parametrize("name", ["gxp_qlcl", "gxp_legacy_rehearsal"])
def test_shadow_rejects_real_database_names(name):
    with pytest.raises(RuntimeError, match="POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE"):
        shadow._require_actual_loopback_server(name, "127.0.0.1")


def test_shadow_accepts_only_exact_backend_loopback():
    for address in ("127.0.0.1", "::1"):
        assert shadow._require_actual_loopback_server("gxp_qlcl_test", address) is None


def test_shadow_requires_two_explicit_opt_ins(monkeypatch):
    monkeypatch.delenv("GXP_QA_DISPOSABLE_POSTGRES", raising=False)
    monkeypatch.delenv("GXP_QA_SHADOW_REPLAY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://qa@localhost/gxp_qlcl_test")
    with pytest.raises(RuntimeError, match="DISPOSABLE_POSTGRES_REQUIRED"):
        shadow._require_disposable_local_url()
    monkeypatch.setenv("GXP_QA_DISPOSABLE_POSTGRES", "YES_DISPOSABLE_ONLY")
    assert shadow._require_disposable_local_url()
    with pytest.raises(RuntimeError, match="SHADOW_EXPLICIT_OPT_IN_REQUIRED"):
        shadow.shadow_replay(None, None)


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://qa@localhost/gxp_qlcl",
    "postgresql+psycopg://qa@localhost/gxp_legacy_rehearsal",
    "postgresql+psycopg://qa@cloud.example/gxp_qlcl_test",
    "sqlite:////tmp/gxp_qlcl_test",
])
def test_shadow_refuses_database_reuse(monkeypatch, url):
    monkeypatch.setenv("GXP_QA_DISPOSABLE_POSTGRES", "YES_DISPOSABLE_ONLY")
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(RuntimeError, match="NOT_LOCAL_DISPOSABLE_POSTGRES"):
        shadow._require_disposable_local_url()


def test_eligible_records_excludes_blocked_owners():
    plan = {"records": [
        {"legacy_inspection_id": 1, "status": "CONFLICT_SCALAR_DATE"},
        {"legacy_inspection_id": 2,
         "status": "CANDIDATE_SINGLE_SOURCE_VERIFIED",
         "source_visits": [{"ordinal": 1}]},
        {"legacy_inspection_id": 3, "status": "BLOCKED_SOURCE_UNRESOLVED"},
    ]}
    assert [row["legacy_inspection_id"] for row in shadow._eligible_records(plan)] == [2]


def test_qualified_candidate_with_no_source_visits_is_rejected():
    with pytest.raises(RuntimeError, match="EMPTY_QUALIFIED_VISITS"):
        shadow._eligible_records({"records": [{
            "legacy_inspection_id": 2,
            "status": "CANDIDATE_MULTI_SOURCE_VERIFIED",
            "source_visits": [],
        }]})


def test_shadow_postwrite_checks_dates_and_state_and_segment_order():
    record = {
        "case_id": "case-1",
        "source_visits": [
            {"ordinal": 1, "started_on": "2011-10-20", "ended_on": "2011-10-20"},
            {"ordinal": 2, "started_on": "2011-10-23", "ended_on": "2011-10-24"},
        ],
        "observed_scalar_start": None,
        "observed_scalar_end": None,
    }
    rows = [
        ("case-1", None, None, "KNOWN", 1, date(2011, 10, 20), date(2011, 10, 20)),
        ("case-1", None, None, "KNOWN", 2, date(2011, 10, 23), date(2011, 10, 24)),
    ]
    class Conn:
        def __init__(self, results):
            self.results = results
        def execute(self, stmt):
            return self.results
    assert shadow._assert_shadow_rows(Conn(rows), [record]) == 2
    for altered in (
        rows[:1],
        [rows[0], rows[1][:3] + ("PENDING_INPUT",) + rows[1][4:]],
        [rows[0], rows[1][:4] + (1,) + rows[1][5:]],
    ):
        with pytest.raises(RuntimeError, match="SHADOW_SEGMENT_OR_SCALAR_MISMATCH"):
            shadow._assert_shadow_rows(Conn(altered), [record])


@pytest.mark.parametrize("original_start, original_end", [
    (None, None),
    ("2011-10-20", None),
    ("2011-10-20", "2011-10-21"),
])
def test_shadow_single_visit_mirrors_exact_source_regardless_of_prior_scalar(
        original_start, original_end):
    record = {
        "case_id": "case-1",
        "source_visits": [{
            "ordinal": 1, "started_on": "2011-10-20",
            "ended_on": "2011-10-21",
        }],
        "observed_scalar_start": original_start,
        "observed_scalar_end": original_end,
    }
    ok = [("case-1", date(2011, 10, 20), date(2011, 10, 21),
           "KNOWN", 1, date(2011, 10, 20), date(2011, 10, 21))]
    class Conn:
        def __init__(self, rows):
            self.rows = rows
        def execute(self, query):
            return self.rows
    assert shadow._assert_shadow_rows(Conn(ok), [record]) == 1
    with pytest.raises(RuntimeError, match="SHADOW_SEGMENT_OR_SCALAR_MISMATCH"):
        shadow._assert_shadow_rows(Conn([
            ("case-1", date(2011, 10, 20), None,
             "KNOWN", 1, date(2011, 10, 20), date(2011, 10, 21))
        ]), [record])


def test_shadow_cli_does_not_log_source_owner_uuid_or_sql_parameters(monkeypatch, capsys):
    from sqlalchemy.exc import SQLAlchemyError
    import sys

    private_text = "PRIVATE_SOURCE_ID_12345"
    def fails(*args, **kwargs):
        raise SQLAlchemyError("params=" + private_text)
    monkeypatch.setattr(shadow, "shadow_replay", fails)
    monkeypatch.setattr(sys, "argv", [
        "shadow", "--snapshot", "/tmp/unread-snapshot",
        "--baseline", "/tmp/unread-baseline",
    ])
    with pytest.raises(SystemExit) as stopped:
        shadow.main()
    assert stopped.value.code == 2
    output = capsys.readouterr()
    assert private_text not in output.out + output.err
    assert "BLOCKED=SHADOW_REPLAY_FAILED:SQLAlchemyError" in output.err


def test_full_shadow_requires_double_pass_and_midway_rollback():
    from pathlib import Path
    source = Path(shadow.__file__).read_text(encoding="utf-8")
    assert '"already_materialized": len(candidates)' in source
    assert '"visits_inserted": 0' in source
    assert '"outcomes_updated": 0' in source
    assert 'SHADOW_IDEMPOTENCY_TALLY_DRIFT' in source
    assert 'SHADOW_MIDWAY_FAILURE_ROLLBACK_DRIFT' in source
    assert 'failure_txn.rollback()' in source
    assert 'txn.rollback()' in source
    assert '"midway_failure_rollback": "VERIFIED"' in source
