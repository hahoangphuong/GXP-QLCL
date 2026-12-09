"""V116 no-secrets, no-write privilege classification regression."""
from __future__ import annotations

from copy import deepcopy

import pytest

from tools.audit_legacy_reconciliation_privileges_v116_readonly import (
    LEDGER_TABLES, DML_PRIVILEGES, ROLE_FLAGS,
    SCHEMA, classify_inventory,
)
from tools.audit_legacy_case_parity_readonly import REQUIRED_REVISION


def _fixture(installed: bool = False):
    return {
        "database_is_rehearsal": True,
        "revision": REQUIRED_REVISION,
        "transaction_read_only": True,
        "role_flags": dict.fromkeys(ROLE_FLAGS, False),
        "public_schema_create": False,
        "tables": {
            **{
                name: ({"present": True, "owner": False, "read": True,
                        "permissions": dict.fromkeys(DML_PRIVILEGES, False)}
                       if installed else {"present": False})
                for name in LEDGER_TABLES
            },
            "storage_binding": {
                "present": True, "owner": False, "read": True,
                "permissions": dict.fromkeys(DML_PRIVILEGES, False),
            },
        },
    }


def test_v116_missing_ledger_not_falsely_qualified():
    r = classify_inventory(_fixture())
    assert r["schema"] == SCHEMA
    assert r["ledger_status"] == "NOT_INSTALLED_DRAFT_ONLY"
    assert r["ledger_table_count_present"] == 0
    assert r["ledger_owner_or_mutation_privilege_risk"] is False
    assert r["runtime_role_privileged"] is False
    assert r["storage_binding_runtime_write_permission_count"] == 0
    assert r["migration_applied"] is False
    assert r["database_writes"] == 0
    assert r["permission_changes"] == 0
    assert r["operator_identity_exported"] is False
    assert r["table_paths_or_names_exported"] is False
    assert "gxp_app" not in str(r)
    assert "password" not in str(r).lower()


def test_v116_installed_readonly_ledger_needs_separate_approval():
    r = classify_inventory(_fixture(installed=True))
    assert r["ledger_status"] == "LEDGER_INSTALLED_REQUIRES_SEPARATE_AUTHORIZATION_REVIEW"
    assert r["ledger_table_count_present"] == 3
    assert r["ledger_owner_or_mutation_privilege_risk"] is False


@pytest.mark.parametrize("flag", ROLE_FLAGS)
def test_v116_elevated_role_flags_detected(flag):
    x = _fixture()
    x["role_flags"][flag] = True
    r = classify_inventory(x)
    assert r["runtime_role_privileged"] is True
    assert r["runtime_role_elevated_flags_count"] == 1


def test_v116_schema_create_detected_as_risk():
    x = _fixture()
    x["public_schema_create"] = True
    r = classify_inventory(x)
    assert r["runtime_role_privileged"] is True
    assert r["runtime_role_has_schema_create"] is True


@pytest.mark.parametrize("table", LEDGER_TABLES)
@pytest.mark.parametrize("privilege", DML_PRIVILEGES)
def test_v116_ledger_mutation_permission_marks_risk(table, privilege):
    x = _fixture(installed=True)
    x["tables"][table]["permissions"][privilege] = True
    assert classify_inventory(x)["ledger_owner_or_mutation_privilege_risk"] is True


@pytest.mark.parametrize("table", LEDGER_TABLES)
def test_v116_ledger_owner_marks_risk(table):
    x = _fixture(installed=True)
    x["tables"][table]["owner"] = True
    assert classify_inventory(x)["ledger_owner_or_mutation_privilege_risk"] is True


def test_v116_partial_ledger_cannot_be_misreported_absent():
    x = _fixture()
    x["tables"][LEDGER_TABLES[0]] = {
        "present": True, "owner": False, "read": True,
        "permissions": dict.fromkeys(DML_PRIVILEGES, False),
    }
    r = classify_inventory(x)
    assert r["ledger_table_count_present"] == 1
    assert r["ledger_status"] == "PARTIAL_LEDGER_SCHEMA_REVIEW_REQUIRED"


@pytest.mark.parametrize("bad_change", [
    ("database_is_rehearsal", False),
    ("revision", "20261209_0035"),
    ("transaction_read_only", False),
    ("public_schema_create", "false"),
    ("role_flags", {}),
    ("tables", {}),
])
def test_v116_fail_closed_on_missing_fence(bad_change):
    key, val = bad_change
    x = _fixture()
    x[key] = val
    with pytest.raises(ValueError, match="BLOCKED=V116_"):
        classify_inventory(x)


def test_v116_does_not_accept_phantom_grants_for_missing_table():
    x = _fixture()
    x["tables"][LEDGER_TABLES[0]]["owner"] = False
    with pytest.raises(ValueError, match="BLOCKED=V116_PHANTOM_PRIVILEGES"):
        classify_inventory(x)


def test_v116_rejects_non_boolean_grant():
    x = _fixture(installed=True)
    x["tables"][LEDGER_TABLES[0]]["permissions"]["TRIGGER"] = "false"
    with pytest.raises(ValueError, match="BLOCKED=V116_DML_SHAPE"):
        classify_inventory(x)


def test_v116_existing_storage_binding_permissions_not_authorization():
    x = _fixture()
    x["tables"]["storage_binding"]["permissions"]["INSERT"] = True
    r = classify_inventory(x)
    assert r["storage_binding_runtime_write_permission_count"] == 1
    assert r["migration_applied"] is False
    assert r["permission_changes"] == 0
    assert r["database_writes"] == 0
