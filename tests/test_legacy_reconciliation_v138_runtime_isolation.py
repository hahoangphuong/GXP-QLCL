"""V138 source and migration-owner boundary regression; no live database."""
from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
REVISION = ROOT / "migrations/versions/20261209_0035_legacy_reconciliation_review_ledger.py"
OWNERS = {
    "legacy_reconciliation_review_auth_v121_readonly",
    "legacy_reconciliation_review_lock_v122_offline",
    "legacy_reconciliation_v131_four_actor_db_probe",
    "legacy_reconciliation_v132_memory_alias_audit",
}
OWNER_IMPORTS = {
    "legacy_reconciliation_review_auth_v121_readonly": {
        "legacy_reconciliation_intake_v118_offline",
    },
    "legacy_reconciliation_review_lock_v122_offline": {
        "legacy_reconciliation_intake_v118_offline",
    },
    "legacy_reconciliation_v131_four_actor_db_probe": {
        "legacy_reconciliation_v129_untrusted_separation",
    },
    "legacy_reconciliation_v132_memory_alias_audit": {
        "legacy_reconciliation_v131_four_actor_db_probe",
        "legacy_reconciliation_v129_untrusted_separation",
    },
}


def forbidden_modules(source, owner=""):
    """Detect direct imports, from-imports and literal dynamic module names."""
    tree = ast.parse(source)
    found = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + [
                (node.module or "") + "." + alias.name for alias in node.names
            ]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # A bare SQL table name is not a module dependency. Match only
            # dotted module literals (including relative module names).
            if "." in node.value:
                names = [node.value]
        for name in names:
            for part in name.split("."):
                if re.fullmatch(r"legacy_reconciliation_(?:[a-z0-9_]+_)?v[0-9]+_[a-z0-9_]+", part):
                    if part not in OWNER_IMPORTS.get(owner, set()):
                        found.add(part)
    return found


def revision():
    spec = importlib.util.spec_from_file_location("v138_migration", REVISION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NoDdlConnection:
    def __init__(self, database, actor, dialect="postgresql"):
        self.dialect = SimpleNamespace(name=dialect)
        self.identity = (database, actor)
        self.calls = []

    def exec_driver_sql(self, sql):
        self.calls.append(sql)
        assert sql == "SELECT current_database(), current_user"
        return self

    def one(self):
        return self.identity


@pytest.mark.parametrize("direction", ["upgrade", "downgrade"])
@pytest.mark.parametrize("database", [
    "gxp_legacy_rehearsal", "gxp_qlcl", "postgres", "template1",
    "gxp_qlcl_test_copy", "GXP_QLCL_TEST", "", "gxp_other_test",
])
@pytest.mark.parametrize("actor", ["postgres", "migration_owner", "gxp_app"])
def test_non_disposable_postgres_never_reaches_ddl(monkeypatch, direction, database, actor):
    mod = revision()
    conn = NoDdlConnection(database, actor)
    monkeypatch.setattr(mod, "op", SimpleNamespace(get_bind=lambda: conn))
    with pytest.raises(RuntimeError, match="V117_|V138_"):
        getattr(mod, direction)()
    assert conn.calls == ["SELECT current_database(), current_user"]


@pytest.mark.parametrize("direction", ["upgrade", "downgrade"])
@pytest.mark.parametrize("dialect", ["mysql", "oracle", "mssql", "unknown"])
def test_unsupported_dialect_never_reaches_ddl(monkeypatch, direction, dialect):
    mod = revision()
    conn = NoDdlConnection("gxp_qlcl_test", "postgres", dialect)
    monkeypatch.setattr(mod, "op", SimpleNamespace(get_bind=lambda: conn))
    with pytest.raises(RuntimeError, match="V138_UNSUPPORTED_MIGRATION_DIALECT"):
        getattr(mod, direction)()
    assert conn.calls == []


@pytest.mark.parametrize("direction", ["upgrade", "downgrade"])
def test_runtime_actor_blocked_even_in_disposable_database(monkeypatch, direction):
    mod = revision()
    conn = NoDdlConnection("gxp_qlcl_test", "gxp_app")
    monkeypatch.setattr(mod, "op", SimpleNamespace(get_bind=lambda: conn))
    with pytest.raises(RuntimeError, match="V117_RUNTIME_ROLE_CANNOT_OWN_LEDGER"):
        getattr(mod, direction)()


def test_disposable_postgres_guard_positive():
    conn = NoDdlConnection("gxp_qlcl_test", "postgres")
    revision().require_separate_migration_actor(conn)
    assert len(conn.calls) == 1


def test_sqlite_compatibility_guard_positive():
    conn = NoDdlConnection("memory", "test", "sqlite")
    revision().require_separate_migration_actor(conn)
    assert conn.calls == []


@pytest.mark.parametrize("statement", [
    "import tools.legacy_reconciliation_v137_trust_boundary",
    "import tools.legacy_reconciliation_v136_synthetic_key_lifecycle as fixture",
    "from tools import legacy_reconciliation_v135_synthetic_ed25519_fixture",
    "from backend.app.services import legacy_reconciliation_review_auth_v121_readonly",
    "from backend.app.services.legacy_reconciliation_review_lock_v122_offline import inspect_locked_review_candidate",
    "importlib.import_module('tools.legacy_reconciliation_v137_trust_boundary')",
    "__import__('backend.app.services.legacy_reconciliation_v131_four_actor_db_probe')",
    "from . import legacy_reconciliation_v132_memory_alias_audit",
])
def test_architecture_detector_rejects_experimental_imports(statement):
    assert forbidden_modules(statement)


def test_architecture_detector_allows_only_specific_owner_dependency():
    source = "from tools.legacy_reconciliation_v129_untrusted_separation import ROLES"
    assert not forbidden_modules(source, "legacy_reconciliation_v131_four_actor_db_probe")
    assert forbidden_modules(source, "legacy_reconciliation_review_auth_v121_readonly")
    assert not forbidden_modules('table = "legacy_reconciliation_review"')
    assert not forbidden_modules('table = "legacy_reconciliation_evidence"')
    assert not forbidden_modules('ForeignKey("legacy_reconciliation_review.id")')
    assert not forbidden_modules('ForeignKey("legacy_reconciliation_review_event.id")')
    assert not forbidden_modules('ForeignKey("legacy_reconciliation_evidence.id")')
    assert forbidden_modules('from tools import legacy_reconciliation_intake_v118_offline')
    assert forbidden_modules('importlib.import_module("backend.app.services.legacy_reconciliation_review_auth_v121_readonly")')


def test_backend_runtime_has_no_experimental_identity_import_edges():
    files = sorted((ROOT / "backend/app").rglob("*.py"))
    assert len(files) >= 184
    violations = {}
    for path in files:
        owner = path.stem if path.parent == ROOT / "backend/app/services" and path.stem in OWNERS else ""
        hits = forbidden_modules(path.read_text(encoding="utf-8"), owner)
        if hits:
            violations[str(path.relative_to(ROOT))] = sorted(hits)
    assert not violations, violations
