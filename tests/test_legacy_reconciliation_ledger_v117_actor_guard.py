"""V117 pure migration actor policy; no database connections or DDL."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

SOURCE = (
    Path(__file__).parents[1] / "migrations" / "versions" /
    "20261209_0035_legacy_reconciliation_review_ledger.py"
)


def revision():
    spec = importlib.util.spec_from_file_location("legacy_v117_guard", SOURCE)
    obj = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(obj)
    return obj


class ConnectionDouble:
    def __init__(self, database, role, dialect="postgresql"):
        self.dialect = SimpleNamespace(name=dialect)
        self.data = (database, role)
        self.statements = []

    def exec_driver_sql(self, statement):
        self.statements.append(statement)
        return self

    def one(self):
        return self.data


@pytest.mark.parametrize("database,actor,reason", [
    ("gxp_legacy_rehearsal", "gxp_app",
     "V117_REHEARSAL_MIGRATION_PROHIBITED"),
    ("gxp_legacy_rehearsal", "postgres",
     "V117_REHEARSAL_MIGRATION_PROHIBITED"),
    ("gxp_qlcl_test", "gxp_app",
     "V117_RUNTIME_ROLE_CANNOT_OWN_LEDGER"),
    ("gxp_qlcl", "gxp_app",
     "V117_RUNTIME_ROLE_CANNOT_OWN_LEDGER"),
])
def test_v117_draft_migration_blocks_wrong_database_or_app_role(database, actor, reason):
    conn = ConnectionDouble(database, actor)
    with pytest.raises(RuntimeError, match=reason):
        revision().require_separate_migration_actor(conn)
    assert conn.statements == ["SELECT current_database(), current_user"]


def test_v117_only_explicitly_separate_migration_role_can_proceed_to_schema():
    conn = ConnectionDouble("gxp_qlcl_test", "postgres")
    revision().require_separate_migration_actor(conn)
    assert conn.statements == ["SELECT current_database(), current_user"]


def test_v117_disposable_sqlite_schema_test_still_allowed_without_pg_query():
    conn = ConnectionDouble("memory", "test", dialect="sqlite")
    revision().require_separate_migration_actor(conn)
    assert conn.statements == []
