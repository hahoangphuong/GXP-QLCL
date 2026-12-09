"""V116 current rehearsal DB role/ledger privilege inventory, strictly read-only.

This audit does NOT deploy the draft V111 migration. It must not report missing
ledger tables as secure; "NOT_INSTALLED" is an explicit pending condition.
Only aggregate booleans and controlled enum statuses leave this process.
"""
from __future__ import annotations

import argparse
import json
import re

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tools.audit_legacy_case_parity_readonly import (
    REHEARSAL_DB, REQUIRED_REVISION, database_url_from_runtime_file,
    safe_connect_failure,
)

SCHEMA = "gxp-legacy-v116-runtime-privilege-inventory/v1"
LEDGER_TABLES = (
    "legacy_reconciliation_review",
    "legacy_reconciliation_evidence",
    "legacy_reconciliation_review_event",
)
DML_PRIVILEGES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
ROLE_FLAGS = ("rolsuper", "rolcreatedb", "rolcreaterole", "rolreplication", "rolbypassrls")


def classify_inventory(data: dict) -> dict:
    """Pure privacy-safe classification, no identifiers in returned result."""
    if not isinstance(data, dict) or data.get("database_is_rehearsal") is not True:
        raise ValueError("BLOCKED=V116_DATABASE_FENCE")
    if data.get("revision") != REQUIRED_REVISION:
        raise ValueError("BLOCKED=V116_REVISION_FENCE")
    if data.get("transaction_read_only") is not True:
        raise ValueError("BLOCKED=V116_READ_ONLY_FENCE")
    flags = data.get("role_flags")
    if not isinstance(flags, dict) or set(flags) != set(ROLE_FLAGS) or any(
        type(value) is not bool for value in flags.values()
    ):
        raise ValueError("BLOCKED=V116_ROLE_FLAGS")
    schema_create = data.get("public_schema_create")
    if type(schema_create) is not bool:
        raise ValueError("BLOCKED=V116_SCHEMA_PRIVILEGE")
    entries = data.get("tables")
    if not isinstance(entries, dict) or set(entries) != (
        set(LEDGER_TABLES) | {"storage_binding"}
    ):
        raise ValueError("BLOCKED=V116_TABLE_SET")
    for item in entries.values():
        if not isinstance(item, dict) or type(item.get("present")) is not bool:
            raise ValueError("BLOCKED=V116_TABLE_SHAPE")
        if item["present"]:
            if type(item.get("owner")) is not bool or type(item.get("read")) is not bool:
                raise ValueError("BLOCKED=V116_TABLE_PRIVILEGE")
            permissions = item.get("permissions")
            if not isinstance(permissions, dict) or set(permissions) != set(DML_PRIVILEGES):
                raise ValueError("BLOCKED=V116_DML_SET")
            if any(type(value) is not bool for value in permissions.values()):
                raise ValueError("BLOCKED=V116_DML_SHAPE")
        elif any(key in item for key in ("owner", "read", "permissions")):
            raise ValueError("BLOCKED=V116_PHANTOM_PRIVILEGES")

    ledger_count = sum(int(entries[t]["present"]) for t in LEDGER_TABLES)
    if ledger_count not in (0, 3):
        status = "PARTIAL_LEDGER_SCHEMA_REVIEW_REQUIRED"
    elif ledger_count == 0:
        status = "NOT_INSTALLED_DRAFT_ONLY"
    else:
        status = "LEDGER_INSTALLED_REQUIRES_SEPARATE_AUTHORIZATION_REVIEW"
    privileged_role = any(flags.values()) or schema_create
    ledger_risk = any(
        entries[t].get("owner", False) or
        any(entries[t].get("permissions", {}).values())
        for t in LEDGER_TABLES
        if entries[t]["present"]
    )
    storage = entries["storage_binding"]
    return {
        "schema": SCHEMA,
        "source_database": "rehearsal_only",
        "expected_revision": REQUIRED_REVISION,
        "transaction_read_only": True,
        "runtime_role_privileged": privileged_role,
        "runtime_role_has_schema_create": schema_create,
        "runtime_role_elevated_flags_count": sum(flags.values()),
        "ledger_table_count_present": ledger_count,
        "ledger_status": status,
        "ledger_owner_or_mutation_privilege_risk": ledger_risk,
        "storage_binding_table_present": storage["present"],
        "storage_binding_runtime_owner": storage.get("owner") if storage["present"] else None,
        "storage_binding_runtime_write_permission_count": (
            sum(storage["permissions"].values()) if storage["present"] else None
        ),
        "permission_changes": 0,
        "tables_modified": 0,
        "database_writes": 0,
        "migration_applied": False,
        "documents_read": 0,
        "smb_calls": 0,
        "operator_identity_exported": False,
        "table_paths_or_names_exported": False,
    }


def inventory_runtime(*, runtime_env_path: str) -> dict:
    url = database_url_from_runtime_file(runtime_env_path)
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            read_only = conn.exec_driver_sql("SHOW transaction_read_only").scalar_one()
            name = conn.execute(text("SELECT current_database()")).scalar_one()
            if read_only != "on" or name != REHEARSAL_DB:
                raise ValueError("BLOCKED=V116_DB_FENCE")
            revision = conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            if revision != REQUIRED_REVISION:
                raise ValueError("BLOCKED=V116_REVISION_FENCE")
            role_row = conn.execute(text(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, "
                "rolreplication, rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )).mappings().one()
            public_create = conn.execute(text(
                "SELECT has_schema_privilege(current_user, 'public', 'CREATE')"
            )).scalar_one()
            tables = {}
            for table in (*LEDGER_TABLES, "storage_binding"):
                catalog = conn.execute(text("""
                    SELECT c.oid, c.relowner = (
                        SELECT r.oid FROM pg_roles r WHERE r.rolname = current_user
                    ) AS owner
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='public' AND c.relname=:table
                      AND c.relkind IN ('r','p')
                """), {"table": table}).mappings().one_or_none()
                if catalog is None:
                    tables[table] = {"present": False}
                    continue
                grants = conn.execute(text("""
                    SELECT has_table_privilege(current_user, CAST(:oid AS oid), 'SELECT') AS read,
                           has_table_privilege(current_user, CAST(:oid AS oid), 'INSERT') AS ins,
                           has_table_privilege(current_user, CAST(:oid AS oid), 'UPDATE') AS upd,
                           has_table_privilege(current_user, CAST(:oid AS oid), 'DELETE') AS del,
                           has_table_privilege(current_user, CAST(:oid AS oid), 'TRUNCATE') AS trunc,
                           has_table_privilege(current_user, CAST(:oid AS oid), 'REFERENCES') AS ref,
                           has_table_privilege(current_user, CAST(:oid AS oid), 'TRIGGER') AS trigger
                """), {"oid": catalog["oid"]}).mappings().one()
                tables[table] = {
                    "present": True,
                    "owner": bool(catalog["owner"]),
                    "read": bool(grants["read"]),
                    "permissions": dict(zip(DML_PRIVILEGES, [
                        bool(grants["ins"]), bool(grants["upd"]),
                        bool(grants["del"]), bool(grants["trunc"]),
                        bool(grants["ref"]), bool(grants["trigger"]),
                    ])),
                }
            return classify_inventory({
                "database_is_rehearsal": True,
                "revision": revision,
                "transaction_read_only": True,
                "role_flags": dict(role_row),
                "public_schema_create": bool(public_create),
                "tables": tables,
            })
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-env", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(inventory_runtime(runtime_env_path=args.runtime_env),
                         sort_keys=True))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V116_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        elif type(exc).__name__ in ("OperationalError", "InterfaceError"):
            print("BLOCKED=V116_DATABASE_CONNECTION_" + safe_connect_failure(exc))
        else:
            print("BLOCKED=V116_PRIVILEGE_AUDIT_FAILED")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
