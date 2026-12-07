"""Bounded, strictly read-only rehearsal diagnosis for a legacy dossier.

This inspects the persisted canonical owner tables ONLY. It does not claim parity
with the original Excel/VBA source or authorize reconciliation writes.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
import os
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import SQLAlchemyError

AUDIT_STAGE = 'INITIALIZE'

REHEARSAL_DB = "gxp_legacy_rehearsal"
REQUIRED_REVISION = "20261125_0034"


def database_url_from_environment() -> URL:
    """Prefer a configured DATABASE_URL, else precisely specified DB_* settings."""
    raw = os.environ.get("DATABASE_URL", "").strip()
    if raw:
        url = make_url(raw)
    else:
        required = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME")
        missing = [key for key in required if not os.environ.get(key)]
        if missing:
            raise ValueError("BLOCKED=DATABASE_SETTINGS_MISSING")
        port = os.environ["DB_PORT"]
        if not port.isascii() or not port.isdecimal():
            raise ValueError("BLOCKED=DATABASE_PORT_INVALID")
        url = URL.create(
            "postgresql+psycopg",
            username=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            host=os.environ["DB_HOST"],
            port=int(port),
            database=os.environ["DB_NAME"],
        )
    validate_database_url(url)
    return url



def database_url_from_runtime_file(path: str) -> URL:
    """Use the canonical GXP env parser, never Bash/source or systemd tokenization.

    This file is an operator-authorized local runtime secret. The audit process
    reads it without printing the raw values. The target is still fenced below.
    """
    from pathlib import Path
    from backend.app.config import resolve_database_url
    from tools.env_utils import parse_env_file

    if path != "/etc/gxp/runtime.env":
        raise ValueError("BLOCKED=RUNTIME_ENV_PATH_NOT_APPROVED")
    source = parse_env_file(Path(path))
    required = ("DB_NAME", "DB_USER")
    if any(not source.get(k, "").strip() for k in required):
        raise ValueError("BLOCKED=DATABASE_SETTINGS_MISSING")
    raw = resolve_database_url(source)
    url = make_url(raw)
    validate_database_url(url)
    return url


def safe_connect_failure(error: SQLAlchemyError) -> str:
    """Return nonsecret diagnosis, never the DB exception text or connection URL."""
    original = getattr(error, "orig", None)
    sqlstate = getattr(original, "sqlstate", None)
    if isinstance(sqlstate, str) and len(sqlstate) == 5 and sqlstate.isalnum():
        return f"SQLSTATE_{sqlstate}"
    # A psycopg connection error has no server SQLSTATE in many cases.
    message = str(original or "").lower()
    if "password authentication failed" in message:
        return "PASSWORD_AUTH_FAILED"
    if "no pg_hba.conf entry" in message:
        return "PG_HBA_DENIED"
    if "connection refused" in message:
        return "CONNECTION_REFUSED"
    if "could not translate host name" in message or "name or service not known" in message:
        return "HOST_RESOLUTION_FAILED"
    if "timeout expired" in message or "connection timed out" in message:
        return "CONNECT_TIMEOUT"
    if "permission denied" in message:
        return "CONNECTION_PERMISSION_DENIED"
    if "role " in message and " does not exist" in message:
        return "ROLE_MISSING"
    if "database " in message and " does not exist" in message:
        return "DATABASE_MISSING"
    return "UNKNOWN"

def validate_database_url(url: URL) -> None:
    if url.drivername != "postgresql+psycopg" or url.database != REHEARSAL_DB:
        raise ValueError("BLOCKED=NOT_EXACT_REHEARSAL_DATABASE")


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


def _rows(connection, statement: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {key: _json_safe(value) for key, value in row.items()}
        for row in connection.execute(text(statement), params).mappings().all()
    ]


def inspect_dossier(*, dossier_code: str, legacy_inspection_id: int | None = None, runtime_env_path: str | None = None) -> dict[str, Any]:
    global AUDIT_STAGE
    AUDIT_STAGE = 'ENVIRONMENT'
    url = (database_url_from_runtime_file(runtime_env_path) if runtime_env_path is not None
           else database_url_from_environment())
    AUDIT_STAGE = 'DATABASE_CONNECT'
    # Creating an engine does not open a database connection. The first
    # transaction statement forces PostgreSQL READ ONLY before any SELECT.
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 8})
    try:
        with engine.connect() as connection:
            AUDIT_STAGE = "DATABASE_FENCE"
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            if connection.exec_driver_sql("SHOW transaction_read_only").scalar_one() != "on":
                raise ValueError("BLOCKED=TRANSACTION_NOT_READ_ONLY")
            if connection.exec_driver_sql("SELECT current_database()").scalar_one() != REHEARSAL_DB:
                raise ValueError("BLOCKED=RUNTIME_DATABASE_MISMATCH")
            revision = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
            if revision != REQUIRED_REVISION:
                raise ValueError("BLOCKED=ALEMBIC_REVISION_DRIFT")

            where = "a.dossier_code = :dossier_code"
            params: dict[str, Any] = {"dossier_code": dossier_code}
            if legacy_inspection_id is not None:
                where += " AND c.legacy_inspection_id = :legacy_inspection_id"
                params["legacy_inspection_id"] = legacy_inspection_id

            AUDIT_STAGE = "DOSSIER_QUERY"
            cases = _rows(connection, f"""
                SELECT c.id AS case_id, c.legacy_inspection_id, c.site_id,
                       c.scope_code, c.production_line_id, pl.code AS canonical_line_code,
                       c.inspection_type, c.state::text AS case_state,
                       s.legacy_site_id, s.legacy_gmp_site_code, s.site_name,
                       a.dossier_code, a.submitted_on, a.applicant_name,
                       aa.assessed_on, aa.assessor_name, aa.assessment_result,
                       o.id AS outcome_id, o.inspected_on, o.inspected_to_on,
                       o.inspection_period_state, o.outcome_result,
                       o.bbkt_reference, o.minutes_recorded_on,
                       ip.decision_reference, ip.decision_date,
                       t.display_text AS inspection_team_display
                FROM case_application AS a
                JOIN "case" AS c ON c.id = a.case_id
                JOIN site AS s ON s.id = c.site_id
                LEFT JOIN production_line AS pl ON pl.id = c.production_line_id
                LEFT JOIN case_assessment AS aa ON aa.case_id = c.id
                LEFT JOIN inspection_outcome AS o ON o.case_id = c.id
                LEFT JOIN inspection_plan AS ip ON ip.case_id = c.id
                LEFT JOIN inspection_team AS t ON t.case_id = c.id
                WHERE {where}
                ORDER BY c.legacy_inspection_id, c.id
                LIMIT 21
            """, params)
            if len(cases) > 20:
                raise ValueError("BLOCKED=DOSSIER_IDENTITY_AMBIGUOUS_OVER_20")
            if not cases:
                raise ValueError("BLOCKED=DOSSIER_NOT_FOUND")

            case_ids = [row["case_id"] for row in cases]
            AUDIT_STAGE = "PERIOD_QUERY"
            segments = _rows(connection, """
                SELECT c.legacy_inspection_id, p.ordinal, p.started_on, p.ended_on
                FROM inspection_period_segment AS p
                JOIN inspection_outcome AS o ON o.id = p.inspection_outcome_id
                JOIN "case" AS c ON c.id = o.case_id
                WHERE c.id = ANY(CAST(:case_ids AS uuid[]))
                ORDER BY c.legacy_inspection_id, p.ordinal
            """, {"case_ids": case_ids})
            AUDIT_STAGE = "TEAM_QUERY"
            teams = _rows(connection, """
                SELECT c.legacy_inspection_id, m.sort_order, m.role_code,
                       m.display_name, m.legacy_source_token
                FROM inspection_team_member AS m
                JOIN inspection_team AS t ON t.id = m.team_id
                JOIN "case" AS c ON c.id = t.case_id
                WHERE c.id = ANY(CAST(:case_ids AS uuid[]))
                ORDER BY c.legacy_inspection_id, m.sort_order
            """, {"case_ids": case_ids})
            site_ids = list({row["site_id"] for row in cases})
            AUDIT_STAGE = "SITE_CONTEXT_QUERY"
            nearby = _rows(connection, """
                SELECT c.legacy_inspection_id, c.site_id, c.scope_code,
                       c.production_line_id, pl.code AS canonical_line_code,
                       c.inspection_type, c.state::text AS case_state
                FROM "case" AS c
                LEFT JOIN production_line AS pl ON pl.id = c.production_line_id
                WHERE c.site_id = ANY(CAST(:site_ids AS uuid[]))
                ORDER BY c.site_id, c.legacy_inspection_id
                LIMIT 201
            """, {"site_ids": site_ids})
            if len(nearby) > 200:
                raise ValueError("BLOCKED=SITE_CONTEXT_OVER_200")
            # Search master rows may originate from certificates or site-only
            # change requests, not from the Case cohort above. Inspect each
            # independent source owner before attributing facility-wide rows.
            source_params = {"site_ids": site_ids}
            AUDIT_STAGE = "PHYSICAL_LINE_QUERY"
            physical_lines = _rows(connection, """
                SELECT p.id, p.site_id, p.code, p.effective_from, p.effective_to
                FROM production_line AS p
                WHERE p.site_id = ANY(CAST(:site_ids AS uuid[]))
                ORDER BY p.site_id, p.code, p.id
                LIMIT 201
            """, source_params)
            AUDIT_STAGE = "CERTIFICATE_QUERY"
            certificate_contexts = _rows(connection, """
                SELECT ct.id, ct.legacy_certificate_id, ct.site_id,
                       ct.case_id, linked.legacy_inspection_id AS linked_inspection_id,
                       ct.production_line_id, pl.code AS canonical_line_code,
                       ct.line_code, ct.certificate_type, ct.issuance_basis,
                       ct.latest_flag, ct.latest_legacy_certificate_id,
                       cv.id AS certificate_version_id, cv.is_latest_version,
                       cv.issue_date, cv.certificate_number, cv.lifecycle_state
                FROM certificate AS ct
                LEFT JOIN "case" AS linked ON linked.id = ct.case_id
                LEFT JOIN production_line AS pl ON pl.id = ct.production_line_id
                LEFT JOIN certificate_version AS cv ON cv.certificate_id = ct.id
                  AND cv.is_latest_version = true
                WHERE ct.site_id = ANY(CAST(:site_ids AS uuid[]))
                ORDER BY ct.site_id, ct.legacy_certificate_id, ct.id, cv.id
                LIMIT 201
            """, source_params)
            AUDIT_STAGE = "CHANGE_REQUEST_QUERY"
            changes = _rows(connection, """
                SELECT cr.id, cr.legacy_change_request_id, cr.site_id,
                       cr.scope_label, cr.state::text AS change_state,
                       cr.submitted_on, cr.description,
                       ca.id AS affected_artifact_id,
                       ca.certificate_id AS affected_certificate_id,
                       affected.line_code AS affected_line_code,
                       affected.production_line_id AS affected_production_line_id
                FROM change_request AS cr
                LEFT JOIN change_request_affected_artifact AS ca
                  ON ca.change_request_id = cr.id
                LEFT JOIN certificate AS affected ON affected.id = ca.certificate_id
                WHERE cr.site_id = ANY(CAST(:site_ids AS uuid[]))
                ORDER BY cr.site_id, cr.legacy_change_request_id, cr.id, ca.id
                LIMIT 201
            """, source_params)
            for source_name, rows in (
                ("PRODUCTION_LINES", physical_lines),
                ("CERTIFICATE_CONTEXTS", certificate_contexts),
                ("CHANGE_REQUEST_CONTEXTS", changes),
            ):
                if len(rows) > 200:
                    raise ValueError(f"BLOCKED={source_name}_OVER_200")
            connection.rollback()
            return {
                "schema": "GXP_LEGACY_CASE_DB_ONLY_AUDIT_V2",
                "status": "READ_ONLY_DB_EVIDENCE_NOT_SOURCE_PARITY",
                "database": REHEARSAL_DB,
                "revision": revision,
                "dossier": dossier_code,
                "case_count": len(cases),
                "cases": cases,
                "inspection_period_segments": segments,
                "inspection_team_members": teams,
                "same_site_case_contexts": nearby,
                "physical_production_lines": physical_lines,
                "certificate_contexts": certificate_contexts,
                "change_request_contexts": changes,
                "source_workbook_compared": False,
                "historical_write_authorized": False,
                "database_writes": 0,
            }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect persisted legacy dossier without DB writes")
    parser.add_argument("--dossier-code", required=True)
    parser.add_argument("--legacy-inspection-id", type=int)
    parser.add_argument("--runtime-env", choices=["/etc/gxp/runtime.env"])
    args = parser.parse_args()
    if not args.dossier_code.strip() or len(args.dossier_code) > 128:
        raise SystemExit("BLOCKED=INVALID_DOSSIER_CODE")
    try:
        result = inspect_dossier(
            dossier_code=args.dossier_code.strip(),
            legacy_inspection_id=args.legacy_inspection_id,
            **({'runtime_env_path': args.runtime_env} if args.runtime_env else {}),
        )
    except (ValueError, RuntimeError) as error:
        message = str(error)
        if message.startswith("BLOCKED=") and message[8:].replace("_", "").isalnum():
            print(message)
        else:
            print(f"BLOCKED=READ_ONLY_AUDIT_FAILED;STAGE={AUDIT_STAGE};TYPE={type(error).__name__}")
        return 2
    except SQLAlchemyError as error:
        original = getattr(error, "orig", None)
        sqlstate = getattr(original, "sqlstate", None)
        safe_state = sqlstate if isinstance(sqlstate, str) and len(sqlstate) == 5 and sqlstate.isalnum() else "UNKNOWN"
        print(f"BLOCKED=DATABASE_OPERATION_FAILED;STAGE={AUDIT_STAGE};SQLSTATE={safe_state};CATEGORY={safe_connect_failure(error)}")
        return 2
    except Exception as error:
        print(f"BLOCKED=READ_ONLY_AUDIT_FAILED;STAGE={AUDIT_STAGE};TYPE={type(error).__name__}")
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
