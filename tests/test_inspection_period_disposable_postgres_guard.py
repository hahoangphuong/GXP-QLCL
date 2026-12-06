"""Offline safety gates for optional disposable PostgreSQL transaction tests."""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "_gxp_disposable_pg_guarded_test",
    Path(__file__).with_name("test_inspection_period_disposable_postgres.py"),
)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
_require_disposable_local_url = _module._require_disposable_local_url


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://user:pass@127.0.0.1:5432/gxp_legacy_rehearsal",
    "postgresql+psycopg://user:pass@127.0.0.1:5432/gxp_qlcl",
    "postgresql+psycopg://user:pass@remote.example:5432/gxp_qlcl_test",
    "sqlite:////tmp/gxp_qlcl_test",
])
def test_disposable_pg_rejects_nonlocal_or_nontest_db(monkeypatch, url):
    monkeypatch.setenv("GXP_QA_DISPOSABLE_POSTGRES", "YES_DISPOSABLE_ONLY")
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(pytest.fail.Exception, match="BLOCKED=NOT_LOCAL_DISPOSABLE_POSTGRES"):
        _require_disposable_local_url()


def test_disposable_pg_requires_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("GXP_QA_DISPOSABLE_POSTGRES", raising=False)
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://user:pass@127.0.0.1:5432/gxp_qlcl_test")
    with pytest.raises(pytest.skip.Exception, match="explicit opt-in"):
        _require_disposable_local_url()


def test_disposable_pg_accepts_only_exact_local_test_url(monkeypatch):
    monkeypatch.setenv("GXP_QA_DISPOSABLE_POSTGRES", "YES_DISPOSABLE_ONLY")
    url = "postgresql+psycopg://user:pass@localhost:5432/gxp_qlcl_test"
    monkeypatch.setenv("DATABASE_URL", url)
    assert _require_disposable_local_url() == url
