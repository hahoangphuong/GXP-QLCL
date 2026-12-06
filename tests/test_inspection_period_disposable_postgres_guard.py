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


def test_sqlalchemy_external_connection_seed_commit_before_session_close():
    # Offline SQLite only verifies SQLAlchemy transaction ownership, not
    # PostgreSQL integration. The database test remains separately opt-in.
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE disposable_seed (value INTEGER)"))
            conn.commit()
            with Session(bind=conn) as session:
                session.execute(text(
                    "INSERT INTO disposable_seed (value) VALUES (41)"
                ))
                session.flush()
                conn.commit()
            assert conn.execute(text(
                "SELECT value FROM disposable_seed"
            )).scalar_one() == 41
            conn.rollback()
    finally:
        engine.dispose()


def test_session_close_without_external_commit_does_not_attest_seed():
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE disposable_seed (value INTEGER)"))
            conn.commit()
            with Session(bind=conn) as session:
                session.execute(text(
                    "INSERT INTO disposable_seed (value) VALUES (42)"
                ))
                session.flush()
            assert conn.execute(text(
                "SELECT count(*) FROM disposable_seed"
            )).scalar_one() == 0
            conn.rollback()
    finally:
        engine.dispose()
