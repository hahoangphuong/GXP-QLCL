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
    from tools.env_utils import parse_env_file

    if path != "/etc/gxp/runtime.env":
        raise ValueError("BLOCKED=RUNTIME_ENV_PATH_NOT_APPROVED")
    source = parse_env_file(Path(path))
    raw = str(source.get("DATABASE_URL") or "").strip()
    if raw:
        # A configured full URL is the explicit operator contract; never
        # silently override its target with DB_* values.
        url = make_url(raw)
    else:
        required = ("DB_NAME", "DB_USER", "DB_PASSWORD")
        if any(not source.get(key) for key in required):
            raise ValueError("BLOCKED=DATABASE_SETTINGS_MISSING")
        port = str(source.get("DB_PORT") or "5432")
        if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise ValueError("BLOCKED=DATABASE_PORT_INVALID")
        # SQLAlchemy URL.create preserves password characters as literal
        # credentials. urllib.parse.quote_plus is form encoding: its '+' is
        # not decoded as a space by SQLAlchemy URL passwords.
        url = URL.create(
            str(source.get("DB_DRIVER") or "postgresql+psycopg"),
            username=str(source["DB_USER"]),
            password=str(source["DB_PASSWORD"]),
            host=str(source.get("DB_HOST") or "127.0.0.1"),
            port=int(port),
            database=str(source["DB_NAME"]),
        )
    validate_database_url(url)
    if url.username != "gxp_app" or url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("BLOCKED=NOT_LOCAL_REHEARSAL_DATABASE")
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
                       ip.id AS inspection_plan_id,
                       ip.updated_at AS inspection_plan_updated_at,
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



def classify_source_target(
    expected: Any, actual: Any, *, parse_supported: bool = True,
    source_raw: Any = None,
) -> str:
    """Keep explicit legacy placeholders distinct from absent source data.

    A literal '-' in the V1 workbook is a source placeholder, not a value
    eligible for overwrite. The persisted literal '-' and canonical NULL
    both represent absence for auditing, but preserve their representation.
    """
    if not parse_supported:
        return "UNSUPPORTED_SHAPE"
    raw = str(source_raw or "").strip()
    if raw == "-" and expected is None and actual in (None, "-"):
        return "SOURCE_PLACEHOLDER_TARGET_LITERAL" if actual == "-" else "SOURCE_PLACEHOLDER_TARGET_NULL"
    if expected is None and actual is None:
        return "SOURCE_MISSING_TARGET_MISSING"
    if expected is None:
        return "SOURCE_MISSING_TARGET_PRESENT"
    if actual is None:
        return "SOURCE_PRESENT_TARGET_MISSING"
    return "MATCH" if expected == actual else "SOURCE_PRESENT_TARGET_WRONG"



def reconciliation_preflight_guard(
    proposal: dict[str, Any], current: dict[str, Any],
) -> str:
    """Pure stale-data guard; NEVER writes or grants permission to apply.

    This is an admission simulation only. A production implementation would
    need a separately authorized transaction with row locks, approval audit
    and verified rollback. It must not assume this check authorizes a write.
    """
    if not proposal.get("case_id") or not proposal.get("owner_id"):
        return "BLOCKED_OWNER_ID_MISSING"
    if proposal.get("owner") not in {"case_assessment", "inspection_outcome", "inspection_plan"}:
        return "BLOCKED_OWNER_UNKNOWN"
    if proposal.get("owner_updated_at") is None:
        return "BLOCKED_OWNER_VERSION_MISSING"
    for field in ("case_id", "owner_id", "legacy_inspection_id", "site_legacy_id", "owner_updated_at"):
        if current.get(field) != proposal.get(field):
            return "BLOCKED_STALE_IDENTITY_OR_VERSION"
    before, after = proposal.get("before"), proposal.get("after")
    if not isinstance(before, dict) or not isinstance(after, dict) or not before:
        return "BLOCKED_INVALID_FIELD_SET"
    allowed = {
        "case_assessment": {"assessment_result"},
        "inspection_outcome": {"outcome_result", "inspected_on", "inspected_to_on"},
        "inspection_plan": {"decision_reference", "decision_date"},
    }[proposal["owner"]]
    if set(before) != set(after) or not set(before) <= allowed:
        return "BLOCKED_CROSS_OWNER_FIELD_SET"
    if proposal["owner"] == "inspection_outcome" and (
        ("inspected_on" in before) != ("inspected_to_on" in before)
    ):
        return "BLOCKED_PARTIAL_PERIOD_PAIR"
    for field, old in before.items():
        if current.get(field) != old:
            return "BLOCKED_BEFORE_VALUE_CHANGED"
    if before == after:
        return "BLOCKED_NO_DIFFERENCE"
    return "PREFLIGHT_CONSISTENT_NOT_AUTHORIZED"



def summarize_owner_bundle_conflicts(
    proposals: list[dict[str, Any]],
) -> dict[str, Any]:
    """Read-only grouping of candidate transitions targeting one DB child row.

    Never turn compatible proposals into SQL. Fail closed on conflicting
    before/after values, identity/version disagreement and missing owners.
    """
    from collections import Counter, defaultdict
    from hashlib import sha256

    bundles: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for proposal in proposals:
        key = (proposal["legacy_inspection_id"], proposal["owner"])
        bundles[key].append(proposal)

    status_counts: Counter[str] = Counter()
    field_counts: Counter[str] = Counter()
    guarded: list[dict[str, Any]] = []
    bounded_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (legacy_id, owner), members in sorted(bundles.items()):
        fields_before: dict[str, Any] = {}
        fields_after: dict[str, Any] = {}
        identity = (
            "case_id", "site_legacy_id", "owner_id", "owner_updated_at"
        )
        baseline = {key: members[0].get(key) for key in identity}
        reasons: set[str] = set()
        if not baseline["owner_id"]:
            reasons.add("BLOCKED_MISSING_CHILD")
        if baseline["owner_updated_at"] is None:
            reasons.add("BLOCKED_MISSING_VERSION")
        for member in members:
            if any(member.get(k) != baseline[k] for k in identity):
                reasons.add("BLOCKED_OWNER_IDENTITY_CONFLICT")
            for field, before in member["before"].items():
                after = member["after"][field]
                if field in fields_before and (
                    fields_before[field] != before or fields_after[field] != after
                ):
                    reasons.add("BLOCKED_OVERLAPPING_FIELD_CONFLICT")
                else:
                    fields_before[field] = before
                    fields_after[field] = after
        if not reasons:
            status = "BUNDLE_CONSISTENT_NOT_AUTHORIZED"
        else:
            status = "+".join(sorted(reasons))
        status_counts[status] += 1
        for field in fields_before:
            field_counts[field] += 1
        bundle = {
            "legacy_inspection_id": legacy_id,
            "owner": owner,
            "owner_id": baseline["owner_id"],
            "owner_updated_at": baseline["owner_updated_at"],
            "member_groups": sorted(member["group"] for member in members),
            "before": fields_before,
            "after": fields_after,
            "status": status,
        }
        guarded.append(bundle)
        if len(bounded_examples[status]) < 3:
            bounded_examples[status].append({
                "legacy_inspection_id": legacy_id, "owner": owner,
                "member_groups": bundle["member_groups"],
                "fields": sorted(fields_before),
            })
    digest = json.dumps(
        guarded, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    )
    return {
        "owner_bundle_count": len(guarded),
        "bundle_sha256": sha256(digest.encode("utf-8")).hexdigest(),
        "bundle_status_counts": dict(sorted(status_counts.items())),
        "unique_field_counts": dict(sorted(field_counts.items())),
        "bounded_examples": dict(sorted(bounded_examples.items())),
        "owner_bundle_writes_authorized": 0,
    }


def summarize_reconciliation_preflight(
    proposals: list[dict[str, Any]],
    verification_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Hash all proposed field transitions without emitting mass personal data."""
    from collections import Counter, defaultdict
    from hashlib import sha256

    groups: dict[str, Counter[str]] = defaultdict(Counter)
    witnesses: dict[str, list[dict[str, Any]]] = defaultdict(list)
    owner_gate: dict[tuple[int, str], set[str]] = defaultdict(set)
    seen: set[tuple[str, int]] = set()
    canonical = sorted(proposals, key=lambda item: (item["group"], item["legacy_inspection_id"]))
    independent: dict[int, dict[str, Any]] = {}
    duplicated: set[int] = set()
    if verification_rows is not None:
        for item in verification_rows:
            identity = item["legacy_inspection_id"]
            if identity in independent:
                duplicated.add(identity)
            independent[identity] = item
    for proposal in canonical:
        identity = (proposal["group"], proposal["legacy_inspection_id"])
        if identity in seen:
            raise ValueError("BLOCKED_DUPLICATE_PREFLIGHT_PROPOSAL")
        seen.add(identity)
        if verification_rows is None:
            # Unit-only self-consistency: do not call it a DB stale-data gate.
            current = {
                field: proposal.get(field)
                for field in ("case_id", "owner_id", "legacy_inspection_id",
                              "site_legacy_id", "owner_updated_at")
            }
            current.update(proposal["before"])
            classification = reconciliation_preflight_guard(proposal, current)
            if classification == "PREFLIGHT_CONSISTENT_NOT_AUTHORIZED":
                classification = "SELF_CONSISTENT_NOT_INDEPENDENT"
        elif proposal["legacy_inspection_id"] in duplicated:
            classification = "BLOCKED_INDEPENDENT_TARGET_AMBIGUOUS"
        elif proposal["legacy_inspection_id"] not in independent:
            classification = "BLOCKED_INDEPENDENT_TARGET_DISAPPEARED"
        else:
            fresh = independent[proposal["legacy_inspection_id"]]
            owner_prefix = {
                "case_assessment": "assessment",
                "inspection_outcome": "outcome",
                "inspection_plan": "inspection_plan",
            }[proposal["owner"]]
            current = {
                "case_id": str(fresh["case_id"]) if fresh.get("case_id") else None,
                "owner_id": str(fresh[f"{owner_prefix}_id"]) if fresh.get(f"{owner_prefix}_id") else None,
                "owner_updated_at": fresh.get(f"{owner_prefix}_updated_at"),
                "legacy_inspection_id": fresh["legacy_inspection_id"],
                "site_legacy_id": fresh["legacy_site_id"],
            }
            current.update({
                field: (fresh.get(field)[:10] if field in {
                    "inspected_on", "inspected_to_on", "decision_date"
                } and fresh.get(field) is not None else fresh.get(field))
                for field in proposal["before"]
            })
            classification = reconciliation_preflight_guard(proposal, current)
        groups[proposal["group"]][classification] += 1
        owner_gate[(proposal["legacy_inspection_id"], proposal["owner"])].add(classification)
        if len(witnesses[proposal["group"]]) < 3:
            witnesses[proposal["group"]].append({
                "legacy_inspection_id": proposal["legacy_inspection_id"],
                "owner_id_present": bool(proposal["owner_id"]),
                "guard": classification,
                "before": proposal["before"], "after": proposal["after"],
            })
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    owner_gate_counts: Counter[str] = Counter()
    owner_gate_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (legacy_id, owner), states in sorted(owner_gate.items()):
        if states == {"PREFLIGHT_CONSISTENT_NOT_AUTHORIZED"}:
            state = "OWNER_ALL_FIELDS_INDEPENDENTLY_CONSISTENT_NOT_AUTHORIZED"
        elif states == {"SELF_CONSISTENT_NOT_INDEPENDENT"}:
            state = "OWNER_SELF_CHECK_ONLY_NOT_AUTHORIZED"
        else:
            state = "OWNER_BLOCKED_OR_UNVERIFIED"
        owner_gate_counts[state] += 1
        if len(owner_gate_examples[state]) < 5:
            owner_gate_examples[state].append({
                "legacy_inspection_id": legacy_id,
                "owner": owner,
                "field_guard_results": sorted(states),
            })
    return {
        "owner_bundle_independent_guard": {
            "counts": dict(sorted(owner_gate_counts.items())),
            "bounded_examples": dict(sorted(owner_gate_examples.items())),
            "write_authorized": False,
        },
        "owner_bundle_integrity": summarize_owner_bundle_conflicts(canonical),
        "proposal_count": len(canonical),
        "proposal_sha256": sha256(encoded.encode("utf-8")).hexdigest(),
        "by_group": {name: dict(sorted(count.items())) for name, count in sorted(groups.items())},
        "bounded_witnesses": dict(sorted(witnesses.items())),
        "verification_mode": (
            "SECOND_INDEPENDENT_DB_SELECT" if verification_rows is not None
            else "UNIT_SELF_CONSISTENCY_ONLY"
        ),
        "source_approval": "NOT_APPROVED_FROZEN_V1",
        "transactional_writer_implemented": False,
        "rollback_writer_implemented": False,
        "historical_writes_authorized": 0,
    }


def preview_source_visit_admission(
    *,
    legacy_id: int,
    source_site_id: int,
    observed: dict[str, Any],
    independently_observed: dict[str, Any] | None,
    source_segments: list[tuple[int, str, str]],
    stored_segments: list[tuple[int, str, str]],
    independently_stored_segments: list[tuple[int, str, str]] | None,
) -> str:
    """Proof-only admission label for a future separately authorized migration.

    Never writes, creates UUIDs, or authorizes a historical source. The
    independent observation must refer to the *same* site, Case and owner,
    including freshness and period-state fields.
    """
    if independently_observed is None or independently_stored_segments is None:
        return "BLOCKED_NO_INDEPENDENT_SNAPSHOT"
    if not observed.get("case_id") or not observed.get("outcome_id"):
        return "BLOCKED_MISSING_CASE_OR_OUTCOME_OWNER"
    if observed.get("outcome_updated_at") is None:
        return "BLOCKED_MISSING_OUTCOME_VERSION"
    if source_site_id != observed.get("legacy_site_id"):
        return "BLOCKED_SOURCE_SITE_CHANGED"
    stable_fields = (
        "legacy_inspection_id", "legacy_site_id", "case_id", "outcome_id",
        "outcome_updated_at", "inspected_on", "inspected_to_on",
        "inspection_period_state",
    )
    if any(observed.get(key) != independently_observed.get(key)
           for key in stable_fields):
        return "BLOCKED_OWNER_OR_PROJECTION_STALE"
    if independently_observed.get("legacy_inspection_id") != legacy_id:
        return "BLOCKED_LEGACY_ID_STALE"
    if stored_segments != independently_stored_segments:
        return "BLOCKED_SEGMENTS_CHANGED_BETWEEN_READS"
    if stored_segments:
        return "BLOCKED_PERSISTED_VISITS_EXIST"
    if not source_segments or [
        ordinal for ordinal, _start, _end in source_segments
    ] != list(range(1, len(source_segments) + 1)):
        return "BLOCKED_SOURCE_VISIT_SEQUENCE_INVALID"
    if any(start > end for _ordinal, start, end in source_segments):
        return "BLOCKED_SOURCE_VISIT_DATE_ORDER"
    return "SOURCE_VISITS_STABLE_MISSING_NOT_AUTHORIZED"


def classify_unexplained_period_mismatch(
    source_start: str, source_end: str,
    actual_start: str | None, actual_end: str | None,
) -> str:
    """Review taxonomy only. No category here is a repair instruction."""
    if actual_start is None:
        return "TARGET_END_WITHOUT_START" if actual_end else "TARGET_EMPTY_UNEXPECTED"
    if actual_end and actual_end < actual_start:
        return "TARGET_REVERSED_RANGE"
    if actual_end is None:
        if actual_start < source_start:
            return "START_ONLY_EARLIER_THAN_SOURCE"
        if actual_start > source_end:
            return "START_ONLY_LATER_THAN_SOURCE"
        return "START_ONLY_WITHIN_SOURCE_RANGE"
    if actual_start == actual_end:
        if actual_start < source_start:
            return "SINGLE_DAY_BEFORE_SOURCE"
        if actual_start > source_end:
            return "SINGLE_DAY_AFTER_SOURCE"
        return "SINGLE_DAY_WITHIN_SOURCE_RANGE"
    if actual_end < source_start:
        return "RANGE_ENTIRELY_BEFORE_SOURCE"
    if actual_start > source_end:
        return "RANGE_ENTIRELY_AFTER_SOURCE"
    if actual_start <= source_start and actual_end >= source_end:
        return "TARGET_RANGE_CONTAINS_SOURCE"
    if actual_start >= source_start and actual_end <= source_end:
        return "TARGET_RANGE_WITHIN_SOURCE"
    return "PARTIALLY_OVERLAPPING_RANGE"


def classify_unexplained_date_lineage(
    *, actual_start: str | None, source_start: str, source_end: str,
    candidate_dates: dict[str, Any],
) -> dict[str, Any]:
    """Conservative comparisons to other named DB dates; never infer cause."""
    from datetime import date

    if actual_start is None:
        return {
            "exact_other_owner_matches": [],
            "gap_from_source_end_days": None,
            "same_month_day_as_source_start": False,
            "same_month_day_as_source_end": False,
            "review_required": True,
        }
    date_pairs = []
    for field, raw in sorted(candidate_dates.items()):
        if raw is None:
            continue
        token = str(raw)[:10]
        try:
            date.fromisoformat(token)
        except ValueError:
            continue
        if token == actual_start:
            date_pairs.append(field)
    delta = (date.fromisoformat(actual_start) - date.fromisoformat(source_end)).days
    return {
        "exact_other_owner_matches": date_pairs,
        "gap_from_source_end_days": delta,
        "same_month_day_as_source_start": actual_start[5:] == source_start[5:],
        "same_month_day_as_source_end": actual_start[5:] == source_end[5:],
        "review_required": True,
    }



def classify_minutes_chronology(
    expected_visit_segments: list[tuple[int, str, str]],
    minutes_recorded_on: Any,
) -> tuple[str, int | None]:
    """Compare independent minutes date to final source visit, never derive one from the other."""
    from datetime import date

    if not expected_visit_segments:
        return "SOURCE_VISITS_UNRESOLVED", None
    if minutes_recorded_on is None or not str(minutes_recorded_on).strip():
        return "MINUTES_DATE_NOT_RECORDED", None
    final_visit_day = max(item[2] for item in expected_visit_segments)
    try:
        minutes_day = date.fromisoformat(str(minutes_recorded_on)[:10])
        lag = (minutes_day - date.fromisoformat(final_visit_day)).days
    except (TypeError, ValueError):
        return "MINUTES_DATE_UNPARSEABLE_REVIEW", None
    if lag < 0:
        return "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW", lag
    if lag == 0:
        return "MINUTES_ON_LAST_SOURCE_VISIT", lag
    return "MINUTES_AFTER_LAST_SOURCE_VISIT", lag


def classify_source_minutes_vs_visits(
    source_segments: list[tuple[int, str, str]],
    source_minutes_day: str | None,
) -> str:
    """V27: partition source minutes relative to source visits, not target projections.

    This is independent *chronology evidence*, never importer attribution or
    historical repair authorization. Disconnected visits retain their order.
    """
    from datetime import date

    if not source_segments or source_minutes_day is None:
        return "NOT_APPLICABLE"
    minutes = date.fromisoformat(source_minutes_day)
    starts = [date.fromisoformat(item[1]) for item in source_segments]
    ends = [date.fromisoformat(item[2]) for item in source_segments]
    if minutes < min(starts):
        return "SOURCE_MINUTES_BEFORE_ALL_VISITS_REVIEW"
    if minutes > max(ends):
        return "SOURCE_MINUTES_AFTER_LAST_VISIT"
    if minutes == max(ends):
        return "SOURCE_MINUTES_ON_LAST_VISIT_END"
    # Ordinals preserve workbook order, which need not be chronological.
    # Prefer membership in a visit ending on the latest calendar date.
    if any(start <= minutes <= end and end == max(ends)
           for start, end in zip(starts, ends)):
        return "SOURCE_MINUTES_DURING_LAST_VISIT_REVIEW"
    if any(start <= minutes <= end for start, end in zip(starts, ends)):
        return "SOURCE_MINUTES_WITHIN_PRIOR_VISIT_REVIEW"
    return "SOURCE_MINUTES_BETWEEN_VISITS_REVIEW"


def classify_early_minutes_evidence(
    source_segments: list[tuple[int, str, str]], minutes_raw: Any,
) -> str:
    """Narrow chronology review; earlier minutes are not proof of wrong data."""
    from datetime import date

    if not source_segments or minutes_raw is None:
        return "NOT_APPLICABLE"
    try:
        minutes = date.fromisoformat(str(minutes_raw)[:10])
        starts = [date.fromisoformat(segment[1]) for segment in source_segments]
        ends = [date.fromisoformat(segment[2]) for segment in source_segments]
    except (ValueError, TypeError):
        return "NOT_APPLICABLE"
    if minutes >= max(ends):
        return "NOT_EARLIER_THAN_LAST_VISIT"
    if minutes < min(starts):
        return "MINUTES_BEFORE_ALL_VISITS_REVIEW"
    relation = classify_source_minutes_vs_visits(source_segments, minutes.isoformat())
    return {
        "SOURCE_MINUTES_WITHIN_PRIOR_VISIT_REVIEW": "MINUTES_WITHIN_PRIOR_VISIT_REVIEW",
        "SOURCE_MINUTES_DURING_LAST_VISIT_REVIEW": "MINUTES_DURING_SOURCE_VISIT_BEFORE_FINAL_DAY_REVIEW",
        "SOURCE_MINUTES_BETWEEN_VISITS_REVIEW": "MINUTES_BETWEEN_SOURCE_VISITS_REVIEW",
    }[relation]


def compare_legacy_source_rows(
    source_rows: list[dict[str, Any]], target_rows: list[dict[str, Any]],
    *, verification_rows: list[dict[str, Any]] | None = None,
    segment_rows: list[dict[str, Any]] | None = None,
    verification_segment_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pure, deterministic cohort comparison of persisted canonical owners.

    V1 legacy snapshot is a frozen historical source, not necessarily the
    current workbook. This is read-only mismatch *discovery*, not an apply plan.
    """
    from collections import Counter, defaultdict
    from hashlib import sha256
    from backend.app.domain.phase2_import import parse_dt, parse_int
    from backend.app.domain.legacy_db_ktra_reconciliation import parse_legacy_inspection_decision
    from backend.app.domain.inspection_periods import (
        InspectionPeriodSourceState, parse_legacy_inspection_periods,
    )

    segments_by_owner: dict[str, list[dict[str, Any]]] = {}
    verified_segments_by_owner: dict[str, list[dict[str, Any]]] = {}
    if verification_segment_rows is not None:
        for segment in verification_segment_rows:
            verified_segments_by_owner.setdefault(
                str(segment["inspection_outcome_id"]), []
            ).append(segment)
    if segment_rows is not None:
        for segment in segment_rows:
            owner_id = str(segment["inspection_outcome_id"])
            segments_by_owner.setdefault(owner_id, []).append(segment)
    segment_state_counts: Counter[str] = Counter()
    segment_state_examples: dict[str, list[int]] = defaultdict(list)
    # Exact source visit inventory, even for disconnected multi-visit rows.
    segment_inventory_counts: Counter[str] = Counter()
    segment_inventory_samples: dict[str, list[int]] = defaultdict(list)
    segment_source_witnesses: list[dict[str, Any]] = []
    source_visit_case_review_ledger: list[dict[str, Any]] = []
    visit_admission_counts: Counter[str] = Counter()
    visit_admission_case_samples: dict[str, list[int]] = defaultdict(list)
    visit_admission_expected_segment_counts: Counter[str] = Counter()
    fresh_by_id: dict[int, dict[str, Any]] = {}
    duplicate_fresh: set[int] = set()
    if verification_rows is not None:
        for row in verification_rows:
            key = row["legacy_inspection_id"]
            if key in fresh_by_id:
                duplicate_fresh.add(key)
            fresh_by_id[key] = row
    lifecycle_guard_counts: Counter[str] = Counter()
    lifecycle_guard_examples: dict[str, list[int]] = defaultdict(list)
    lifecycle_context_counts: Counter[str] = Counter()
    lifecycle_signal_patterns: Counter[str] = Counter()
    lifecycle_pattern_examples: dict[str, list[int]] = defaultdict(list)
    visit_context_strata: Counter[str] = Counter()
    visit_context_samples: dict[str, list[int]] = defaultdict(list)
    visit_context_segment_counts: Counter[str] = Counter()
    scalar_shape_counts: Counter[str] = Counter()
    scalar_shape_samples: dict[str, list[int]] = defaultdict(list)
    scalar_shape_lifecycle_patterns: dict[str, Counter[str]] = defaultdict(Counter)
    scalar_shape_segment_counts: Counter[str] = Counter()
    unexplained_categories: Counter[str] = Counter()
    unexplained_category_ids: dict[str, list[int]] = defaultdict(list)
    unexplained_review_witnesses: list[dict[str, Any]] = []
    unexplained_lineage_match_counts: Counter[str] = Counter()
    unexplained_lineage_pattern_counts: Counter[str] = Counter()
    unexplained_gap_bands: Counter[str] = Counter()
    unexplained_lineage_sample_ids: dict[str, list[int]] = defaultdict(list)
    minute_alias_by_scalar_subtype: dict[str, Counter[str]] = defaultdict(Counter)
    minute_alias_subtype_examples: dict[str, list[int]] = defaultdict(list)
    minutes_chronology_counts: Counter[str] = Counter()
    minutes_chronology_ids: dict[str, list[int]] = defaultdict(list)
    minutes_chronology_by_visit_count: dict[str, Counter[str]] = defaultdict(Counter)
    minutes_chronology_lag_bands: Counter[str] = Counter()
    early_minutes_subclasses: Counter[str] = Counter()
    early_minutes_subclass_ids: dict[str, list[int]] = defaultdict(list)
    early_minutes_by_visit_count: dict[str, Counter[str]] = defaultdict(Counter)
    source_minutes_comparison_counts: Counter[str] = Counter()
    source_minutes_comparison_ids: dict[str, list[int]] = defaultdict(list)
    source_minutes_to_inspected_start_counts: Counter[str] = Counter()
    source_minutes_to_inspected_start_ids: dict[str, list[int]] = defaultdict(list)
    source_minutes_triple_visit_relation: Counter[str] = Counter()
    source_minutes_triple_visit_relation_ids: dict[str, list[int]] = defaultdict(list)
    source_minutes_lineage_by_scalar_shape: dict[str, Counter[str]] = defaultdict(Counter)
    inspected_vs_source_minutes_by_shape: dict[str, Counter[str]] = defaultdict(Counter)
    minutes_chronology_by_scalar_shape: dict[str, Counter[str]] = defaultdict(Counter)
    source_minutes_alias_counts: Counter[str] = Counter()
    minutes_alias_sample_ids: dict[str, list[int]] = defaultdict(list)
    minutes_alias_earlier_later: dict[str, Counter[str]] = defaultdict(Counter)
    lifecycle_freshness_counts: Counter[str] = Counter()
    lifecycle_freshness_samples: dict[str, list[int]] = defaultdict(list)
    source_by_id: dict[int, dict[str, Any]] = {}
    blocked_source: list[dict[str, Any]] = []
    # This audit is executed from a pinned PR file against a deployed main
    # checkout. Never load the in-flight importer's FIELD_ALIASES at runtime:
    # it can be older than the candidate and silently classify EVERY Đ. giá
    # as source missing. Resolve exact V1 legacy headers here instead.
    source_fields = {
        "site_legacy_id_ref": "ID CƠ SỞ",
        "submitted_at": "Ngày nộp",
        "dossier_code": "Mã hồ sơ",
        "assessed_at": "Ngày thẩm định",
        "assessor_name": "Người thẩm định",
        "assessment_result": "Kết quả",
        "outcome_result": "Đ. giá",
        "inspected_at": "Ngày K.tra",
        "minutes_recorded_raw": "B. bản",
        "decision_reference": "Q. định",
    }
    for raw in source_rows:
        row = {"ID": raw.get("ID")}
        for target, header in source_fields.items():
            row[target] = raw.get(header)
        identity = parse_int(row.get("ID"))
        if identity is None:
            blocked_source.append({"reason": "SOURCE_ID_MISSING"})
            continue
        if identity in source_by_id:
            raise ValueError("BLOCKED=DUPLICATE_LEGACY_SOURCE_ID")
        source_by_id[identity] = row

    target_by_id: dict[int, dict[str, Any]] = {}
    ambiguous_target: set[int] = set()
    for row in target_rows:
        identity = row["legacy_inspection_id"]
        if identity in target_by_id:
            ambiguous_target.add(identity)
        else:
            target_by_id[identity] = row

    field_counts: dict[str, Counter[str]] = defaultdict(Counter)
    all_counts: Counter[str] = Counter()
    period_shape_counts: Counter[str] = Counter()
    period_correction_shapes: Counter[str] = Counter()
    period_correction_sample_ids: dict[str, list[int]] = defaultdict(list)
    # Reconciliation candidates are read-only evidence groups, not instructions
    # to mutate any source or target row. Gate every group on exact source owner.
    review_groups: dict[str, set[int]] = defaultdict(set)
    review_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    group_owner_status: dict[str, Counter[str]] = defaultdict(Counter)
    preflight_proposals: list[dict[str, Any]] = []
    owner_verification_counts: dict[str, Counter[str]] = defaultdict(Counter)
    source_field_presence: dict[str, Counter[str]] = defaultdict(Counter)
    field_impact_ids: dict[str, set[int]] = defaultdict(set)
    mismatch_class_ids: dict[str, set[int]] = defaultdict(set)
    affected: set[int] = set()
    samples: list[dict[str, Any]] = []
    eligible_rows = 0
    for identity, source in sorted(source_by_id.items()):
        actual = target_by_id.get(identity)
        if identity in ambiguous_target:
            all_counts["AMBIGUOUS_IDENTITY"] += 1
            mismatch_class_ids["AMBIGUOUS_IDENTITY"].add(identity)
            affected.add(identity)
            continue
        if actual is None:
            all_counts["SOURCE_WITHOUT_TARGET_CASE"] += 1
            mismatch_class_ids["SOURCE_WITHOUT_TARGET_CASE"].add(identity)
            continue
        source_site_id = parse_int(source.get("site_legacy_id_ref"))
        if source_site_id is None:
            all_counts["SOURCE_SITE_ID_UNRESOLVED"] += 1
            mismatch_class_ids["SOURCE_SITE_ID_UNRESOLVED"].add(identity)
            affected.add(identity)
            continue
        if source_site_id != actual.get("legacy_site_id"):
            all_counts["OWNER_MISMATCH"] += 1
            mismatch_class_ids["OWNER_MISMATCH"].add(identity)
            affected.add(identity)
            if len(samples) < 12 or identity == 1455:
                samples.append({
                    "legacy_inspection_id": identity,
                    "source_site_legacy_id": source_site_id,
                    "target_site_legacy_id": actual.get("legacy_site_id"),
                    "mismatches": [{"classification": "OWNER_MISMATCH", "field": "site_id"}],
                })
            continue
        eligible_rows += 1
        def owner_evidence(owner: str) -> dict[str, Any]:
            # A source Case match is insufficient by itself. Require exact
            # persisted child identity to plan any future guarded repair.
            owner_id_key = {
                "case_assessment": "assessment_id",
                "inspection_outcome": "outcome_id",
                "inspection_plan": "inspection_plan_id",
            }[owner]
            updated_key = {
                "case_assessment": "assessment_updated_at",
                "inspection_outcome": "outcome_updated_at",
                "inspection_plan": "inspection_plan_updated_at",
            }[owner]
            verified = actual.get("case_id") is not None and actual.get(owner_id_key) is not None
            owner_verification_counts[owner]["OWNER_VERIFIED" if verified else "OWNER_UNVERIFIED"] += 1
            return {
                "case_id": str(actual["case_id"]) if actual.get("case_id") is not None else None,
                "owner_id": str(actual[owner_id_key]) if actual.get(owner_id_key) is not None else None,
                "owner_updated_at": _json_safe(actual.get(updated_key)),
                "owner_identity_verified": verified,
                "write_authorized": False,
            }

        def add_guarded_proposal(
            group: str, owner: str, before: dict[str, Any], after: dict[str, Any],
        ) -> None:
            owner_id_key = {
                "case_assessment": "assessment_id",
                "inspection_outcome": "outcome_id",
                "inspection_plan": "inspection_plan_id",
            }[owner]
            updated_key = {
                "case_assessment": "assessment_updated_at",
                "inspection_outcome": "outcome_updated_at",
                "inspection_plan": "inspection_plan_updated_at",
            }[owner]
            preflight_proposals.append({
                "group": group,
                "legacy_inspection_id": identity,
                "site_legacy_id": source_site_id,
                "owner": owner,
                "case_id": str(actual["case_id"]) if actual.get("case_id") else None,
                "owner_id": str(actual[owner_id_key]) if actual.get(owner_id_key) else None,
                "owner_updated_at": _json_safe(actual.get(updated_key)),
                "before": before,
                "after": after,
            })

        def count_group_owner(group: str, owner: str) -> None:
            owner_id_key = {
                "case_assessment": "assessment_id",
                "inspection_outcome": "outcome_id",
                "inspection_plan": "inspection_plan_id",
            }[owner]
            proven = actual.get("case_id") is not None and actual.get(owner_id_key) is not None
            group_owner_status[group][
                "CASE_AND_CHILD_ID_PRESENT" if proven else "CASE_OR_CHILD_ID_MISSING"
            ] += 1

        source_period = parse_legacy_inspection_periods(source.get("inspected_at"))
        period_shape_counts[f"{source_period.state.value}:{len(source_period.segments)}_SEGMENTS"] += 1
        if source_period.state == InspectionPeriodSourceState.KNOWN:
            source_segments = source_period.segments
            target_owner_id = actual.get("outcome_id")
            persisted = segments_by_owner.get(str(target_owner_id), [])
            expected_segments = [
                (segment.ordinal, segment.started_on.isoformat(), segment.ended_on.isoformat())
                for segment in source_segments
            ]
            observed_segments = [
                (int(item["ordinal"]), str(item["started_on"])[:10], str(item["ended_on"])[:10])
                for item in persisted
            ]
            # Frozen V1 B. bản is a separate source column. Never
            # interpret a multi-date expression or text as a single minutes
            # date, and never derive it from Ngày K.tra.
            raw_source_minutes = str(source.get("minutes_recorded_raw") or "").strip()
            parsed_source_minutes = parse_dt(raw_source_minutes)
            source_minutes_date = (
                parsed_source_minutes.date().isoformat()
                if parsed_source_minutes is not None else None
            )
            persisted_minutes_raw = actual.get("outcome_minutes_recorded_on")
            persisted_minutes_date = (
                str(persisted_minutes_raw)[:10]
                if persisted_minutes_raw is not None else None
            )
            if source_minutes_date is not None:
                if persisted_minutes_date == source_minutes_date:
                    source_minutes_comparison = "EXACT_SOURCE_MINUTES_MATCH"
                elif persisted_minutes_date is None:
                    source_minutes_comparison = "SOURCE_MINUTES_KNOWN_TARGET_MISSING"
                else:
                    source_minutes_comparison = "SOURCE_MINUTES_DIFFER_TARGET_REVIEW"
            elif raw_source_minutes in ("", "-", "\\"):
                source_minutes_comparison = (
                    "SOURCE_MINUTES_EMPTY_TARGET_EMPTY"
                    if persisted_minutes_date is None
                    else "SOURCE_MINUTES_EMPTY_TARGET_PRESENT_REVIEW"
                )
            else:
                source_minutes_comparison = "SOURCE_MINUTES_COMPLEX_OR_UNPARSEABLE_REVIEW"
            source_minutes_comparison_counts[source_minutes_comparison] += 1
            if len(source_minutes_comparison_ids[source_minutes_comparison]) < 50:
                source_minutes_comparison_ids[source_minutes_comparison].append(identity)

            triple = "SOURCE_MINUTES_NOT_SINGLE_DATE"
            if source_minutes_date is not None:
                persisted_inspected_raw = actual.get("inspected_on")
                persisted_inspected = (
                    str(persisted_inspected_raw)[:10]
                    if persisted_inspected_raw is not None else None
                )
                if persisted_inspected == source_minutes_date:
                    if source_minutes_date == persisted_minutes_date:
                        triple = "TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES"
                    else:
                        triple = "TARGET_INSPECTED_EQUALS_SOURCE_MINUTES_ONLY"
                else:
                    triple = "TARGET_INSPECTED_DIFFERS_FROM_SOURCE_MINUTES"
                if triple == "TARGET_INSPECTED_EQUALS_BOTH_SOURCE_AND_TARGET_MINUTES":
                    visit_relation = classify_source_minutes_vs_visits(
                        expected_segments, source_minutes_date,
                    )
                    source_minutes_triple_visit_relation[visit_relation] += 1
                    if len(source_minutes_triple_visit_relation_ids[visit_relation]) < 50:
                        source_minutes_triple_visit_relation_ids[visit_relation].append(identity)
                source_minutes_to_inspected_start_counts[triple] += 1
                if len(source_minutes_to_inspected_start_ids[triple]) < 50:
                    source_minutes_to_inspected_start_ids[triple].append(identity)

            minutes_status, minutes_lag = classify_minutes_chronology(
                expected_segments, actual.get("outcome_minutes_recorded_on"),
            )
            minutes_chronology_counts[minutes_status] += 1
            if minutes_status == "MINUTES_BEFORE_LAST_SOURCE_VISIT_REVIEW":
                early_class = classify_early_minutes_evidence(
                    expected_segments, actual.get("outcome_minutes_recorded_on"),
                )
                early_minutes_subclasses[early_class] += 1
                early_minutes_by_visit_count[str(len(expected_segments))][early_class] += 1
                if len(early_minutes_subclass_ids[early_class]) < 30:
                    early_minutes_subclass_ids[early_class].append(identity)
            minutes_chronology_by_visit_count[str(len(expected_segments))][minutes_status] += 1
            if len(minutes_chronology_ids[minutes_status]) < 50:
                minutes_chronology_ids[minutes_status].append(identity)
            if minutes_lag is not None:
                lag_band = (
                    "EARLIER_THAN_SOURCE_LAST_VISIT" if minutes_lag < 0
                    else "SAME_DAY" if minutes_lag == 0
                    else "1_7_DAYS_AFTER" if minutes_lag <= 7
                    else "8_30_DAYS_AFTER" if minutes_lag <= 30
                    else "31_90_DAYS_AFTER" if minutes_lag <= 90
                    else "91_365_DAYS_AFTER" if minutes_lag <= 365
                    else "OVER_365_DAYS_AFTER"
                )
                minutes_chronology_lag_bands[lag_band] += 1
            if segment_rows is None:
                source_status = "NOT_QUERIED"
            elif not target_owner_id:
                source_status = "OUTCOME_CHILD_MISSING"
            elif not observed_segments:
                source_status = "MISSING_ALL_SOURCE_VISITS"
            elif observed_segments == expected_segments:
                source_status = "EXACT_SOURCE_VISIT_SEQUENCE"
            else:
                source_status = "VISIT_SEQUENCE_CONFLICT"
            if identity in duplicate_fresh:
                admission = "BLOCKED_AMBIGUOUS_INDEPENDENT_CASE"
            else:
                independent = fresh_by_id.get(identity)
                verified_segment_list = verified_segments_by_owner.get(
                    str(target_owner_id), []
                )
                verified_tuples = [
                    (int(item["ordinal"]), str(item["started_on"])[:10],
                     str(item["ended_on"])[:10])
                    for item in verified_segment_list
                ]
                admission = preview_source_visit_admission(
                    legacy_id=identity, source_site_id=source_site_id,
                    observed=actual, independently_observed=independent,
                    source_segments=expected_segments,
                    stored_segments=observed_segments,
                    independently_stored_segments=(
                        verified_tuples if verification_segment_rows is not None
                        else None
                    ),
                )
            # Independent source parity is not evidence that regulatory
            # lifecycle has remained untouched since initial import.
            # Count each risk across the entire known-visit cohort.
            lifecycle_signals = []
            if actual.get("case_state") not in (None, "APPLICATION_RECEIVED"):
                lifecycle_signals.append("NONINITIAL_CASE_STATE")
            if int(actual.get("inspection_event_count") or 0) > 0:
                lifecycle_signals.append("INSPECTION_EVENTS_PRESENT")
            if int(actual.get("site_certificate_context_count") or 0) > 0:
                lifecycle_signals.append("SITE_CERTIFICATE_CONTEXT_NOT_CASE_LINK")
            if int(actual.get("inspection_decision_count") or 0) > 0:
                lifecycle_signals.append("INSPECTION_DECISIONS_PRESENT")
            if actual.get("outcome_final_evaluation") is not None:
                lifecycle_signals.append("FINAL_EVALUATION_PRESENT")
            if actual.get("outcome_minutes_recorded_on") is not None:
                lifecycle_signals.append("MINUTES_RECORDED")
            # Case lifecycle and related owner evidence must be stable across
            # both independent database reads before trusting even the *triage*
            # category. This does not prove later business correctness.
            if verification_rows is None:
                freshness = "LIFECYCLE_SECOND_READ_MISSING"
            elif identity in duplicate_fresh:
                freshness = "LIFECYCLE_SECOND_READ_AMBIGUOUS"
            elif identity not in fresh_by_id:
                freshness = "LIFECYCLE_SECOND_READ_CASE_DISAPPEARED"
            else:
                latest = fresh_by_id[identity]
                keys = (
                    "legacy_inspection_id", "legacy_site_id", "case_id",
                    "case_updated_at", "case_state", "outcome_id",
                    "outcome_updated_at", "inspection_event_count",
                    "inspection_decision_count", "site_certificate_context_count",
                    "outcome_final_evaluation", "outcome_minutes_recorded_on",
                )
                freshness = (
                    "LIFECYCLE_CONTEXT_STABLE_NOT_AUTHORIZED"
                    if all(actual.get(key) == latest.get(key) for key in keys)
                    else "LIFECYCLE_CONTEXT_CHANGED_REQUIRES_NEW_AUDIT"
                )
            lifecycle_freshness_counts[freshness] += 1
            if len(lifecycle_freshness_samples[freshness]) < 25:
                lifecycle_freshness_samples[freshness].append(identity)
            if not lifecycle_signals:
                lifecycle_signals.append("NO_CHECKED_LIFECYCLE_SIGNAL")
            for signal in lifecycle_signals:
                lifecycle_context_counts[signal] += 1
            # Exact mutually exclusive signal combinations permit real triage;
            # aggregate presence flags alone classify virtually every Case.
            signal_pattern = "|".join(sorted(lifecycle_signals))
            lifecycle_signal_patterns[signal_pattern] += 1
            if len(lifecycle_pattern_examples[signal_pattern]) < 10:
                lifecycle_pattern_examples[signal_pattern].append(identity)
            # All strata continue to require external source authorization.
            # A scalar match is still checked independently of missing
            # normalized source visits, including period state.
            if len(expected_segments) > 1:
                stratum = "MULTIVISIT_REQUIRES_SEQUENCE_REVIEW"
            elif observed_segments:
                stratum = "PERSISTED_SEGMENT_PRESENT_REQUIRES_REVIEW"
            elif actual.get("inspection_period_state") not in (None, "KNOWN"):
                stratum = "PERIOD_STATE_NOT_KNOWN_REQUIRES_REVIEW"
            else:
                scalar_start = actual.get("inspected_on")
                scalar_end = actual.get("inspected_to_on")
                scalar_start = str(scalar_start)[:10] if scalar_start is not None else None
                scalar_end = str(scalar_end)[:10] if scalar_end is not None else None
                expected_start = expected_segments[0][1]
                expected_end = expected_segments[0][2]
                if (scalar_start, scalar_end) == (expected_start, expected_end):
                    stratum = "SCALAR_PERIOD_EXACT_SEGMENT_MISSING"
                elif actual.get("inspection_period_state") == "KNOWN":
                    stratum = "STATE_KNOWN_SCALAR_DIFF_SEGMENT_MISSING"
                else:
                    stratum = "STATE_NULL_SCALAR_DIFF_SEGMENT_MISSING"
            # Subdivide *every* single-visit scalar projection, including
            # the 120 unexplained mismatches. This is diagnostic-only:
            # a coherent scalar state does not authorize a V1 restore.
            if len(expected_segments) == 1:
                start = actual.get("inspected_on")
                end = actual.get("inspected_to_on")
                start = str(start)[:10] if start is not None else None
                end = str(end)[:10] if end is not None else None
                expected_start, expected_end = expected_segments[0][1:]
                if (start, end) == (expected_start, expected_end):
                    shape = "FULL_PERIOD_MATCH"
                elif start == expected_end and end is None and expected_start != expected_end:
                    shape = "END_ONLY_LEGACY_PROJECTION"
                elif start == expected_start and end is None and expected_start == expected_end:
                    shape = "SINGLE_DAY_END_MISSING"
                elif start == expected_start and end is None:
                    shape = "MULTIDAY_END_MISSING"
                elif start is None and end is None:
                    shape = "BOTH_DATES_MISSING"
                else:
                    shape = "OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW"
                if shape == "OTHER_PERIOD_MISMATCH_REQUIRES_SOURCE_REVIEW":
                    category = classify_unexplained_period_mismatch(
                        expected_start, expected_end, start, end,
                    )
                    unexplained_categories[category] += 1
                    lineage = classify_unexplained_date_lineage(
                        actual_start=start, source_start=expected_start,
                        source_end=expected_end, candidate_dates={
                            "minutes_recorded_on": actual.get("outcome_minutes_recorded_on"),
                            "inspection_decision_date": actual.get("decision_date"),
                            "assessment_date": actual.get("assessed_on"),
                            "application_submitted_on": actual.get("submitted_on"),
                        },
                    )
                    if lineage["exact_other_owner_matches"]:
                        pattern = "+".join(lineage["exact_other_owner_matches"])
                        unexplained_lineage_match_counts[pattern] += 1
                    else:
                        pattern = "NO_EXACT_OTHER_FIELD_DATE_MATCH"
                        unexplained_lineage_match_counts[pattern] += 1
                    if "minutes_recorded_on" in lineage["exact_other_owner_matches"]:
                        alias = "TARGET_START_EQUALS_MINUTES_RECORDED"
                    else:
                        alias = "TARGET_START_NOT_MINUTES_RECORDED"
                    source_minutes_alias_counts[alias] += 1
                    minutes_alias_earlier_later[alias][category] += 1
                    if len(minutes_alias_sample_ids[alias]) < 120:
                        minutes_alias_sample_ids[alias].append(identity)
                    delta = lineage["gap_from_source_end_days"]
                    band = (
                        "NEGATIVE" if delta is not None and delta < 0
                        else "0_7_DAYS" if delta is not None and delta <= 7
                        else "8_30_DAYS" if delta is not None and delta <= 30
                        else "31_90_DAYS" if delta is not None and delta <= 90
                        else "91_365_DAYS" if delta is not None and delta <= 365
                        else "OVER_365_DAYS" if delta is not None else "UNKNOWN"
                    )
                    unexplained_gap_bands[band] += 1
                    if lineage["same_month_day_as_source_start"]:
                        unexplained_lineage_pattern_counts["SAME_MONTH_DAY_AS_SOURCE_START"] += 1
                    if lineage["same_month_day_as_source_end"]:
                        unexplained_lineage_pattern_counts["SAME_MONTH_DAY_AS_SOURCE_END"] += 1
                    if len(unexplained_lineage_sample_ids[pattern]) < 120:
                        unexplained_lineage_sample_ids[pattern].append(identity)
                    if len(unexplained_category_ids[category]) < 120:
                        unexplained_category_ids[category].append(identity)
                    if len(unexplained_review_witnesses) < 30:
                        unexplained_review_witnesses.append({
                            "legacy_inspection_id": identity,
                            "source_dates": [expected_start, expected_end],
                            "persisted_dates": [start, end],
                            "review_reason": category,
                            "other_field_date_matches": lineage["exact_other_owner_matches"],
                            "gap_from_source_end_days": lineage["gap_from_source_end_days"],
                            "write_authorized": False,
                        })
                shape = stratum + ":" + shape
                minutes_date = actual.get("outcome_minutes_recorded_on")
                minutes_date = str(minutes_date)[:10] if minutes_date is not None else None
                alias_state = (
                    "START_EQUALS_MINUTES"
                    if start is not None and minutes_date is not None and start == minutes_date
                    else "MINUTES_DATE_ABSENT"
                    if minutes_date is None
                    else "START_DIFFERS_FROM_MINUTES"
                )
                minute_alias_by_scalar_subtype[shape][alias_state] += 1
                source_minutes_lineage_by_scalar_shape[shape][source_minutes_comparison] += 1
                inspected_vs_source_minutes_by_shape[shape][triple] += 1
                minutes_chronology_by_scalar_shape[shape][minutes_status] += 1
                if len(minute_alias_subtype_examples[shape + ":" + alias_state]) < 15:
                    minute_alias_subtype_examples[shape + ":" + alias_state].append(identity)
                scalar_shape_counts[shape] += 1
                scalar_shape_segment_counts[shape] += 1
                scalar_shape_lifecycle_patterns[shape][signal_pattern] += 1
                if len(scalar_shape_samples[shape]) < 30:
                    scalar_shape_samples[shape].append(identity)
            visit_context_strata[stratum] += 1
            visit_context_segment_counts[stratum] += len(expected_segments)
            if len(visit_context_samples[stratum]) < 20:
                visit_context_samples[stratum].append(identity)
            # A negative signal count cannot establish absence of operator
            # edits in other owners; source approval is still mandatory.
            lifecycle_guard = (
                "REQUIRES_INDEPENDENT_LIFECYCLE_REVIEW"
                if lifecycle_signals != ["NO_CHECKED_LIFECYCLE_SIGNAL"]
                else "NO_FLAGGED_SIGNALS_STILL_NOT_AUTHORIZED"
            )
            lifecycle_guard_counts[lifecycle_guard] += 1
            if len(lifecycle_guard_examples[lifecycle_guard]) < 25:
                lifecycle_guard_examples[lifecycle_guard].append(identity)
            # Private, complete Case-level witness. No classification below is
            # approval, and no canonical row is modified. Keep source ordinal
            # and calendar chronology independent.
            source_visit_case_review_ledger.append({
                "legacy_inspection_id": identity,
                "legacy_site_id": source_site_id,
                "case_id": _json_safe(actual.get("case_id")),
                "case_updated_at": _json_safe(actual.get("case_updated_at")),
                "outcome_id": _json_safe(actual.get("outcome_id")),
                "outcome_updated_at": _json_safe(actual.get("outcome_updated_at")),
                "source_visits": [
                    {"ordinal": ordinal, "started_on": start, "ended_on": end}
                    for ordinal, start, end in expected_segments
                ],
                "persisted_visits": [
                    {"ordinal": ordinal, "started_on": start, "ended_on": end}
                    for ordinal, start, end in observed_segments
                ],
                "scalar_before": {
                    "inspected_on": _json_safe(actual.get("inspected_on")),
                    "inspected_to_on": _json_safe(actual.get("inspected_to_on")),
                    "inspection_period_state": actual.get("inspection_period_state"),
                },
                "source_minutes_before": _json_safe(actual.get("outcome_minutes_recorded_on")),
                "source_minutes_target_relation": source_minutes_comparison,
                "source_minutes_inspected_alias": triple,
                "minutes_chronology_review": minutes_status,
                "admission_review_status": admission,
                "source_status": source_status,
                "lifecycle_freshness": freshness,
                "lifecycle_signals": sorted(lifecycle_signals),
                "source_visit_stratum": stratum,
                "historical_write_authorized": False,
            })
            visit_admission_counts[admission] += 1
            visit_admission_expected_segment_counts[admission] += len(expected_segments)
            if len(visit_admission_case_samples[admission]) < 30:
                visit_admission_case_samples[admission].append(identity)
            label = f"{len(expected_segments)}_VISITS:{source_status}"
            segment_inventory_counts[label] += 1
            if len(segment_inventory_samples[label]) < 30:
                segment_inventory_samples[label].append(identity)
            if len(segment_source_witnesses) < 20:
                segment_source_witnesses.append({
                    "legacy_inspection_id": identity,
                    "source_site_legacy_id": source_site_id,
                    "outcome_id_present": bool(target_owner_id),
                    "expected_visits": expected_segments,
                    "persisted_visits": observed_segments,
                    "status": source_status,
                    "write_authorized": False,
                })
        period_supported = source_period.state in {
            InspectionPeriodSourceState.KNOWN,
            InspectionPeriodSourceState.MISSING,
            InspectionPeriodSourceState.NOT_APPLICABLE,
        }
        period_start = source_period.segments[0].started_on.isoformat() if period_supported and len(source_period.segments) == 1 else None
        period_end = source_period.segments[0].ended_on.isoformat() if period_supported and len(source_period.segments) == 1 else None
        period_supported = period_supported and len(source_period.segments) <= 1
        if period_supported and source_period.segments:
            owner_id = actual.get("outcome_id")
            segment_list = segments_by_owner.get(str(owner_id), [])
            if segment_rows is None:
                seg_status = "SEGMENTS_NOT_QUERIED"
            elif owner_id is None:
                seg_status = "NO_INSPECTION_OUTCOME_OWNER"
            elif not segment_list:
                seg_status = "NO_PERSISTED_SEGMENTS"
            elif len(segment_list) != 1:
                seg_status = "MULTIPLE_PERSISTED_SEGMENTS"
            elif (
                segment_list[0]["ordinal"] == 1
                and str(segment_list[0]["started_on"])[:10] == period_start
                and str(segment_list[0]["ended_on"])[:10] == period_end
            ):
                seg_status = "EXACT_SINGLE_SEGMENT_MATCH"
            else:
                seg_status = "SINGLE_SEGMENT_CONFLICT"
            segment_state_counts[seg_status] += 1
            if len(segment_state_examples[seg_status]) < 30:
                segment_state_examples[seg_status].append(identity)
            raw_start = actual.get("inspected_on")
            raw_end = actual.get("inspected_to_on")
            persisted_start = raw_start[:10] if raw_start is not None else None
            persisted_end = raw_end[:10] if raw_end is not None else None
            if persisted_start == period_start and persisted_end == period_end:
                period_category = "FULL_PERIOD_MATCH"
            elif persisted_start == period_end and persisted_end is None and period_start != period_end:
                period_category = "END_ONLY_LEGACY_PROJECTION"
            elif persisted_start == period_start and persisted_end is None and period_start == period_end:
                period_category = "SINGLE_DAY_END_MISSING"
            elif persisted_start == period_start and persisted_end is None:
                period_category = "MULTIDAY_END_MISSING"
            elif persisted_start is None and persisted_end is None:
                period_category = "BOTH_DATES_MISSING"
            else:
                period_category = "OTHER_PERIOD_MISMATCH"
            period_correction_shapes[period_category] += 1
            if period_category in {
                "END_ONLY_LEGACY_PROJECTION", "SINGLE_DAY_END_MISSING",
                "MULTIDAY_END_MISSING", "BOTH_DATES_MISSING",
            }:
                # Require one provable source visit; no cross-owner merge.
                group = "PERIOD_" + period_category
                review_groups[group].add(identity)
                add_guarded_proposal(
                    group, "inspection_outcome",
                    {"inspected_on": persisted_start, "inspected_to_on": persisted_end},
                    {"inspected_on": period_start, "inspected_to_on": period_end},
                )
                count_group_owner(group, "inspection_outcome")
                if len(review_examples[group]) < 12:
                    review_examples[group].append({
                        "legacy_inspection_id": identity,
                        "source_start": period_start, "source_end": period_end,
                        "target_start": persisted_start, "target_end": persisted_end,
                        "proposed_owner": "inspection_outcome",
                        "owner_snapshot": owner_evidence("inspection_outcome"),
                        "write_authorized": False,
                    })
            if len(period_correction_sample_ids[period_category]) < 30:
                period_correction_sample_ids[period_category].append(identity)
        def calendar(field: str) -> str | None:
            value = parse_dt(source.get(field, ""))
            return None if value is None else value.date().isoformat()

        decision = parse_legacy_inspection_decision(source.get("decision_reference"))
        decision_supported = decision["state"] in {"KNOWN", "MISSING"}
        def value_or_none(value: Any) -> Any:
            return None if value is None or str(value).strip() in {"", "-"} else value

        expected = {
            "submitted_on": calendar("submitted_at"),
            "dossier_code": value_or_none(source.get("dossier_code")),
            "assessed_on": calendar("assessed_at"),
            "assessor_name": value_or_none(source.get("assessor_name")),
            "assessment_result": value_or_none(source.get("assessment_result")),
            "outcome_result": value_or_none(source.get("outcome_result")),
            "inspected_on": period_start,
            "inspected_to_on": period_end,
            "decision_reference": decision.get("decision_reference") if decision_supported else None,
            "decision_date": decision["decision_date"].isoformat()
                             if decision_supported and decision.get("decision_date") else None,
        }
        observed = {
            key: (value[:10] if key in {"submitted_on","assessed_on","inspected_on","inspected_to_on","decision_date"} and value is not None else value)
            for key, value in actual.items() if key in expected
        }
        if (
            decision_supported
            and expected["decision_reference"] is not None
            and expected["decision_date"] is not None
            and observed.get("decision_reference") is None
            and observed.get("decision_date") is None
        ):
            group = "DECISION_REFERENCE_AND_DATE_BOTH_MISSING"
            review_groups[group].add(identity)
            add_guarded_proposal(
                group, "inspection_plan",
                {"decision_reference": None, "decision_date": None},
                {"decision_reference": expected["decision_reference"],
                 "decision_date": expected["decision_date"]},
            )
            count_group_owner(group, "inspection_plan")
            if len(review_examples[group]) < 12:
                review_examples[group].append({
                    "legacy_inspection_id": identity,
                    "source_reference": expected["decision_reference"],
                    "source_date": expected["decision_date"],
                    "target_reference": None,
                    "target_date": None,
                    "proposed_owner": "inspection_plan",
                    "owner_snapshot": owner_evidence("inspection_plan"),
                    "write_authorized": False,
                })
        if expected["assessment_result"] is not None and observed.get("assessment_result") is None:
            group = "ASSESSMENT_MISSING_SOURCE_PRESENT"
            review_groups[group].add(identity)
            add_guarded_proposal(
                group, "case_assessment",
                {"assessment_result": None},
                {"assessment_result": expected["assessment_result"]},
            )
            count_group_owner(group, "case_assessment")
            if len(review_examples[group]) < 12:
                review_examples[group].append({
                    "legacy_inspection_id": identity,
                    "source_value": expected["assessment_result"],
                    "target_value": None,
                    "proposed_owner": "case_assessment",
                    "owner_snapshot": owner_evidence("case_assessment"),
                    "write_authorized": False,
                })
        if expected["outcome_result"] is not None:
            observed_outcome = observed.get("outcome_result")
            if observed_outcome != expected["outcome_result"]:
                group = ("OUTCOME_MISSING" if observed_outcome is None
                         else "OUTCOME_VALUE_DIFFERENT")
                review_groups[group].add(identity)
                add_guarded_proposal(
                    group, "inspection_outcome",
                    {"outcome_result": observed_outcome},
                    {"outcome_result": expected["outcome_result"]},
                )
                count_group_owner(group, "inspection_outcome")
                if len(review_examples[group]) < 12:
                    review_examples[group].append({
                        "legacy_inspection_id": identity,
                        "source_value": expected["outcome_result"],
                        "target_value": observed_outcome,
                        "proposed_owner": "inspection_outcome",
                        "owner_snapshot": owner_evidence("inspection_outcome"),
                        "write_authorized": False,
                    })
        problems = []
        for field, wanted in expected.items():
            got = observed.get(field)
            supported = (field not in {"inspected_on","inspected_to_on"} or period_supported)
            if field in {"decision_reference", "decision_date"}:
                supported = decision_supported
            if field in {"submitted_on", "assessed_on"}:
                raw_date = source.get("submitted_at" if field == "submitted_on" else "assessed_at")
                supported = str(raw_date or "").strip() in ("", "-") or wanted is not None
            raw_key = {
                "submitted_on": "submitted_at",
                "dossier_code": "dossier_code",
                "assessed_on": "assessed_at",
                "assessor_name": "assessor_name",
                "assessment_result": "assessment_result",
                "outcome_result": "outcome_result",
                "inspected_on": "inspected_at",
                "inspected_to_on": "inspected_at",
                "decision_reference": "decision_reference",
                "decision_date": "decision_reference",
            }[field]
            category = classify_source_target(
                wanted, got, parse_supported=supported,
                source_raw=source.get(raw_key),
            )
            field_counts[field][category] += 1
            if wanted is not None:
                source_field_presence[field]["SOURCE_HAS_VALUE"] += 1
            elif source.get(raw_key) is not None and str(source.get(raw_key)).strip() == "-":
                source_field_presence[field]["SOURCE_PLACEHOLDER_DASH"] += 1
            else:
                source_field_presence[field]["SOURCE_BLANK_OR_ABSENT"] += 1
            if category not in {
                "MATCH", "SOURCE_MISSING_TARGET_MISSING",
                "SOURCE_PLACEHOLDER_TARGET_LITERAL", "SOURCE_PLACEHOLDER_TARGET_NULL",
            }:
                problems.append({
                    "field": field,
                    "classification": category,
                    "source_raw": source.get(raw_key),
                    "source_normalized": wanted,
                    "target_value": got,
                })
                all_counts[category] += 1
                field_impact_ids[field].add(identity)
                mismatch_class_ids[category].add(identity)
        if problems:
            affected.add(identity)
            if len(samples) < 12 or identity == 1455:
                samples.append({
                    "legacy_inspection_id": identity,
                    "source_site_legacy_id": source.get("site_legacy_id_ref"),
                    "target_site_legacy_id": actual.get("legacy_site_id"),
                    "mismatches": problems,
                })
    return {
        "source_rows": len(source_rows),
        "source_unique_ids": len(source_by_id),
        "target_rows": len(target_rows),
        "target_unique_ids": len(target_by_id),
        "eligible_matched_cases": eligible_rows,
        "unmatched_source_cases": all_counts["SOURCE_WITHOUT_TARGET_CASE"],
        "duplicate_target_ids": len(ambiguous_target),
        "source_id_missing": len(blocked_source),
        "affected_case_count": len(affected),
        "read_only_preflight": summarize_reconciliation_preflight(
            preflight_proposals, verification_rows=verification_rows,
        ),
        "reconciliation_readonly_groups": {
            key: {"candidate_cases": len(value), "sample_legacy_ids": sorted(value)[:30],
                  "owner_identity_evidence_counts": dict(sorted(group_owner_status[key].items())),
                  "samples": review_examples[key]}
            for key, value in sorted(review_groups.items())
        },
        "sampled_owner_evidence_presence": {
            key: dict(sorted(value.items()))
            for key, value in sorted(owner_verification_counts.items())
        },
        "reconciliation_policy": {
            "source": "FROZEN_V1_NOT_CURRENT_WORKBOOK",
            "requires_current_workbook_or_explicit_historical_authorization": True,
            "requires_exact_case_site_and_child_owner": True,
            "requires_independent_before_after_and_rollback": True,
            "any_update_authorized": False,
        },
        "field_counts": {key: dict(sorted(value.items())) for key, value in sorted(field_counts.items())},
        "field_impact_case_counts": {
            key: len(value) for key, value in sorted(field_impact_ids.items())
        },
        "field_impact_sample_legacy_ids": {
            key: sorted(value)[:30] for key, value in sorted(field_impact_ids.items())
        },
        "mismatch_class_distinct_case_counts": {
            key: len(value) for key, value in sorted(mismatch_class_ids.items())
        },
        "missing_target_legacy_ids": sorted(mismatch_class_ids["SOURCE_WITHOUT_TARGET_CASE"])[:100],
        "source_field_presence": {
            key: dict(sorted(value.items())) for key, value in sorted(source_field_presence.items())
        },
        "independent_source_minutes_lineage": {
            "source_column": "db.ktra.B. bản",
            "source_inspection_column": "db.ktra.Ngày K.tra",
            "minutes_source_target_by_scalar_subtype": {
                key: dict(sorted(counter.items()))
                for key, counter in sorted(source_minutes_lineage_by_scalar_shape.items())
            },
            "inspected_alias_to_source_minutes_by_scalar_subtype": {
                key: dict(sorted(counter.items()))
                for key, counter in sorted(inspected_vs_source_minutes_by_shape.items())
            },
            "minutes_source_target_counts": dict(sorted(source_minutes_comparison_counts.items())),
            "minutes_source_target_ids": dict(sorted(source_minutes_comparison_ids.items())),
            "target_inspected_vs_source_minutes": dict(sorted(
                source_minutes_to_inspected_start_counts.items()
            )),
            "target_inspected_vs_source_minutes_ids": dict(sorted(
                source_minutes_to_inspected_start_ids.items()
            )),
            "triple_equal_source_minutes_vs_source_visits": dict(sorted(
                source_minutes_triple_visit_relation.items()
            )),
            "triple_equal_source_minutes_vs_source_visits_ids": dict(sorted(
                source_minutes_triple_visit_relation_ids.items()
            )),
            "triple_equal_visit_relation_is_review_only": True,
            "complex_minutes_are_not_coerced_to_scalar": True,
            "identical_dates_do_not_prove_historical_writer": True,
            "historical_writes_authorized": 0,
        },
        "independent_minutes_chronology": {
            "status_counts": dict(sorted(minutes_chronology_counts.items())),
            "by_source_visit_count": {
                k: dict(sorted(v.items()))
                for k, v in sorted(minutes_chronology_by_visit_count.items())
            },
            "early_minutes_evidence_review": {
                "counts": dict(sorted(early_minutes_subclasses.items())),
                "by_visit_count": {
                    k: dict(sorted(v.items()))
                    for k, v in sorted(early_minutes_by_visit_count.items())
                },
                "legacy_ids": dict(sorted(early_minutes_subclass_ids.items())),
                "earlier_is_review_not_invalid": True,
                "historical_writes_authorized": 0,
            },
            "lag_bands": dict(sorted(minutes_chronology_lag_bands.items())),
            "by_single_visit_scalar_subtype": {
                k: dict(sorted(v.items()))
                for k, v in sorted(minutes_chronology_by_scalar_shape.items())
            },
            "sample_legacy_ids": dict(sorted(minutes_chronology_ids.items())),
            "reference_date": "LAST_SOURCE_VISIT_END_NOT_SCALAR_INSPECTED_ON",
            "minutes_and_inspection_are_independent": True,
            "earlier_minutes_is_review_not_auto_correction": True,
            "writes_authorized": 0,
        },
        "lifecycle_provenance_risk": {
            "independent_context_freshness": {
                "counts": dict(sorted(lifecycle_freshness_counts.items())),
                "sample_legacy_ids": dict(sorted(lifecycle_freshness_samples.items())),
                "source_approval": "NOT_APPROVED_FROZEN_V1",
                "writes_authorized": 0,
            },
            "signal_pattern_counts": dict(sorted(lifecycle_signal_patterns.items())),
            "signal_pattern_samples": dict(sorted(lifecycle_pattern_examples.items())),
            "unexplained_scalar_period_review": {
                "minutes_date_alias_evidence": {
                    "counts": dict(sorted(source_minutes_alias_counts.items())),
                    "chronology_by_alias": {
                        key: dict(sorted(value.items()))
                        for key, value in sorted(minutes_alias_earlier_later.items())
                    },
                    "legacy_ids": dict(sorted(minutes_alias_sample_ids.items())),
                    "source_field_mapping_proven": False,
                    "same_day_does_not_prove_assignment": True,
                    "historical_writes_authorized": 0,
                },
                "other_owner_date_match_counts": dict(sorted(unexplained_lineage_match_counts.items())),
                "gap_from_source_end_bands": dict(sorted(unexplained_gap_bands.items())),
                "calendar_pattern_counts": dict(sorted(unexplained_lineage_pattern_counts.items())),
                "other_owner_match_sample_ids": dict(sorted(unexplained_lineage_sample_ids.items())),
                "date_matches_do_not_prove_causation": True,
                "category_counts": dict(sorted(unexplained_categories.items())),
                "category_legacy_ids": dict(sorted(unexplained_category_ids.items())),
                "bounded_witnesses": unexplained_review_witnesses,
                "category_is_auto_repair": False,
                "historical_writes_authorized": 0,
            },
            "single_visit_scalar_subtypes": {
                "minutes_date_negative_control": {
                    "by_subtype": {
                        key: dict(sorted(value.items()))
                        for key, value in sorted(minute_alias_by_scalar_subtype.items())
                    },
                    "sample_legacy_ids": dict(sorted(minute_alias_subtype_examples.items())),
                    "control_cohort_is_all_single_visit_cases": True,
                    "historical_writes_authorized": 0,
                },
                "counts": dict(sorted(scalar_shape_counts.items())),
                "segments_by_subtype": dict(sorted(scalar_shape_segment_counts.items())),
                "sample_legacy_ids": dict(sorted(scalar_shape_samples.items())),
                "lifecycle_pattern_counts": {
                    key: dict(sorted(counts.items()))
                    for key, counts in sorted(scalar_shape_lifecycle_patterns.items())
                },
                "other_mismatch_requires_individual_review": True,
                "writes_authorized": 0,
            },
            "visit_context_strata": dict(sorted(visit_context_strata.items())),
            "visit_context_segments": dict(sorted(visit_context_segment_counts.items())),
            "visit_context_samples": dict(sorted(visit_context_samples.items())),
            "strata_are_approval": False,
            "guard_counts": dict(sorted(lifecycle_guard_counts.items())),
            "signal_counts": dict(sorted(lifecycle_context_counts.items())),
            "bounded_legacy_ids": dict(sorted(lifecycle_guard_examples.items())),
            "scanned_signals_only": True,
            "absence_of_signals_proves_unchanged": False,
            "historical_writes_authorized": 0,
        },
        "source_visit_restore_preview": {
            "status_counts": dict(sorted(visit_admission_counts.items())),
            "expected_segment_counts_by_status": dict(sorted(
                visit_admission_expected_segment_counts.items()
            )),
            "sample_legacy_ids": dict(sorted(visit_admission_case_samples.items())),
            "source_approval": "NOT_APPROVED_FROZEN_V1",
            "transactional_writer_implemented": False,
            "rollback_writer_implemented": False,
            "writes_authorized": 0,
        },
        "source_visit_case_review_ledger": {
            "source": "FROZEN_V1_NOT_CURRENT_WORKBOOK",
            "records": source_visit_case_review_ledger,
            "record_count": len(source_visit_case_review_ledger),
            "expected_segment_count": sum(
                len(row["source_visits"]) for row in source_visit_case_review_ledger
            ),
            "canonical_digest_sha256": sha256(
                json.dumps(source_visit_case_review_ledger, ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"), allow_nan=False)
                .encode("utf-8")
            ).hexdigest(),
            "requires_current_source_or_specific_historical_authorization": True,
            "case_level_review_only": True,
            "historical_writes_authorized": 0,
        },
        "source_visit_sequence_inventory": {
            "status_counts": dict(sorted(segment_inventory_counts.items())),
            "bounded_legacy_ids": dict(sorted(segment_inventory_samples.items())),
            "bounded_source_witnesses": segment_source_witnesses,
            "historical_writes_authorized": 0,
        },
        "persisted_period_segment_evidence": {
            "verification_mode": ("READ_ONLY_PERSISTED_SEGMENT_QUERY" if segment_rows is not None
                                  else "SEGMENTS_NOT_QUERIED"),
            "counts": dict(sorted(segment_state_counts.items())),
            "sample_legacy_ids": dict(sorted(segment_state_examples.items())),
            "historical_writes_authorized": 0,
        },
        "inspection_period_source_shapes": dict(sorted(period_shape_counts.items())),
        "inspection_period_projection_shapes": dict(sorted(period_correction_shapes.items())),
        "inspection_period_projection_sample_legacy_ids": {
            key: value for key, value in sorted(period_correction_sample_ids.items())
        },
        "mismatch_counts": dict(sorted(all_counts.items())),
        "samples": samples,
        "historical_corrections_authorized": 0,
    }


def inspect_cohort(*, runtime_env_path: str, source_path: str) -> dict[str, Any]:
    """One read-only SQL snapshot against the committed V1 source population."""
    from hashlib import sha256
    from pathlib import Path

    global AUDIT_STAGE
    AUDIT_STAGE = "SOURCE_FILE"
    # Accept only the project's historically committed V1 source path.
    expected = Path("artifacts/phase3c/legacy_snapshot.json").resolve()
    source_file = Path(source_path).resolve()
    if source_file != expected or not source_file.is_file():
        raise ValueError("BLOCKED=SOURCE_FILE_NOT_APPROVED")
    data = source_file.read_bytes()
    snapshot = json.loads(data)
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("db.ktra"), list):
        raise ValueError("BLOCKED=SOURCE_SNAPSHOT_INVALID")
    AUDIT_STAGE = "ENVIRONMENT"
    url = database_url_from_runtime_file(runtime_env_path)
    AUDIT_STAGE = "DATABASE_CONNECT"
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
            AUDIT_STAGE = "COHORT_QUERY"
            cohort_query = """
                SELECT c.legacy_inspection_id, s.legacy_site_id,
                       c.id AS case_id, c.updated_at AS case_updated_at,
                       aa.id AS assessment_id, aa.updated_at AS assessment_updated_at,
                       o.id AS outcome_id, o.updated_at AS outcome_updated_at,
                       a.submitted_on, a.dossier_code, aa.assessed_on,
                       aa.assessor_name, aa.assessment_result,
                       o.outcome_result, o.inspected_on, o.inspected_to_on,
                       o.inspection_period_state,
                       CAST(c.state AS text) AS case_state,
                       o.final_evaluation AS outcome_final_evaluation,
                       o.minutes_recorded_on AS outcome_minutes_recorded_on,
                       (SELECT count(*) FROM inspection_event AS ev
                        WHERE ev.case_id = c.id) AS inspection_event_count,
                       (SELECT count(*) FROM inspection_decision AS dec
                        JOIN inspection_plan AS plan ON plan.id = dec.inspection_plan_id
                        WHERE plan.case_id = c.id) AS inspection_decision_count,
                       (SELECT count(*) FROM certificate AS cert
                        WHERE cert.site_id = c.site_id) AS site_certificate_context_count,
                       ip.id AS inspection_plan_id,
                       ip.updated_at AS inspection_plan_updated_at,
                       ip.decision_reference, ip.decision_date
                FROM "case" AS c
                JOIN site AS s ON s.id = c.site_id
                LEFT JOIN case_application AS a ON a.case_id = c.id
                LEFT JOIN case_assessment AS aa ON aa.case_id = c.id
                LEFT JOIN inspection_outcome AS o ON o.case_id = c.id
                LEFT JOIN inspection_plan AS ip ON ip.case_id = c.id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY c.legacy_inspection_id, ip.id
                LIMIT 20001
            """
            rows = _rows(connection, cohort_query, {})
            if len(rows) >= 20001:
                raise ValueError("BLOCKED=COHORT_ROW_LIMIT")
            AUDIT_STAGE = "FACILITY_WIDE_CANDIDATES_QUERY"
            facility_wide_candidates = _rows(connection, """
                SELECT s.legacy_site_id, s.legacy_gmp_site_code,
                       c.id AS certificate_id, c.legacy_certificate_id,
                       c.issuance_basis, c.certificate_type, c.line_code,
                       c.production_line_id, cv.certificate_number
                FROM certificate AS c
                JOIN site AS s ON s.id = c.site_id
                JOIN certificate_version AS cv ON cv.certificate_id = c.id
                    AND cv.is_latest_version = true
                WHERE c.latest_flag = true
                    AND c.production_line_id IS NULL
                    AND c.line_code IS NULL
                    AND EXISTS (
                        SELECT 1 FROM production_line AS p
                        WHERE p.site_id = c.site_id
                    )
                ORDER BY s.legacy_site_id, c.legacy_certificate_id, c.id
                LIMIT 20001
            """, {})
            if len(facility_wide_candidates) >= 20001:
                raise ValueError("BLOCKED=FACILITY_WIDE_CANDIDATE_LIMIT")
            # A second DB SELECT is required: never compare proposed
            # before-values against the same proposal we just constructed.
            # READ COMMITTED remains READ ONLY; this catches changes between
            # observations but is not a transactional future-write guarantee.
            AUDIT_STAGE = "COHORT_RECHECK"
            fresh_rows = _rows(connection, cohort_query, {})
            if len(fresh_rows) >= 20001:
                raise ValueError("BLOCKED=COHORT_RECHECK_ROW_LIMIT")
            AUDIT_STAGE = "PERIOD_SEGMENT_QUERY"
            persisted_segments = _rows(connection, """
                SELECT seg.inspection_outcome_id, seg.ordinal,
                       seg.started_on, seg.ended_on
                FROM inspection_period_segment AS seg
                JOIN inspection_outcome AS o ON o.id = seg.inspection_outcome_id
                JOIN "case" AS c ON c.id = o.case_id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY seg.inspection_outcome_id, seg.ordinal
                LIMIT 20001
            """, {})
            if len(persisted_segments) >= 20001:
                raise ValueError("BLOCKED=SEGMENT_QUERY_ROW_LIMIT")
            AUDIT_STAGE = "SEGMENT_SECOND_READ"
            fresh_segments = _rows(connection, """
                SELECT seg.inspection_outcome_id, seg.ordinal,
                       seg.started_on, seg.ended_on
                FROM inspection_period_segment AS seg
                JOIN inspection_outcome AS o ON o.id = seg.inspection_outcome_id
                JOIN "case" AS c ON c.id = o.case_id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY seg.inspection_outcome_id, seg.ordinal
                LIMIT 20001
            """, {})
            if len(fresh_segments) >= 20001:
                raise ValueError("BLOCKED=SECOND_SEGMENT_QUERY_ROW_LIMIT")
            AUDIT_STAGE = "GLOBAL_SEGMENT_COUNT"
            global_segment_count = connection.exec_driver_sql(
                "SELECT count(*) FROM inspection_period_segment"
            ).scalar_one()
            AUDIT_STAGE = "COHORT_COMPARE"
            result = compare_legacy_source_rows(
                snapshot["db.ktra"], rows, verification_rows=fresh_rows,
                segment_rows=persisted_segments,
                verification_segment_rows=fresh_segments,
            )
            spotlight = [
                row for row in facility_wide_candidates
                if row.get("legacy_gmp_site_code") in {"1.2", "1.3"}
            ]
            connection.rollback()
            return {
                "schema": "GXP_LEGACY_V1_COHORT_DB_ONLY_AUDIT_V28",
                "database": REHEARSAL_DB,
                "revision": revision,
                "source_sha256": sha256(data).hexdigest(),
                "source_column_contract": "FROZEN_V1_EXACT_DB_KTRA_HEADERS",
                "status": "READ_ONLY_V1_SNAPSHOT_NOT_CURRENT_WORKBOOK",
                "comparison": result,
                "global_persisted_period_segment_count": global_segment_count,
                "legacy_case_segment_rows_read": len(persisted_segments),
                "facility_wide_with_physical_line_candidates": {
                    "certificate_rows": len(facility_wide_candidates),
                    "distinct_site_count": len({row["legacy_site_id"] for row in facility_wide_candidates}),
                    "spotlight_legacy_site_codes": spotlight,
                    "classification": "DIAGNOSTIC_ONLY_NOT_PROVEN_DUPLICATE",
                },
                "database_writes": 0,
                "source_workbook_compared": False,
            }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect persisted legacy dossier without DB writes")
    parser.add_argument("--dossier-code")
    parser.add_argument("--cohort", action="store_true")
    parser.add_argument("--source-file", default="artifacts/phase3c/legacy_snapshot.json")
    parser.add_argument("--legacy-inspection-id", type=int)
    parser.add_argument("--runtime-env", choices=["/etc/gxp/runtime.env"])
    args = parser.parse_args()
    if not args.cohort and (not args.dossier_code or not args.dossier_code.strip() or len(args.dossier_code) > 128):
        raise SystemExit("BLOCKED=INVALID_DOSSIER_CODE")
    try:
        if args.cohort:
            if args.dossier_code or args.legacy_inspection_id is not None or not args.runtime_env:
                raise ValueError("BLOCKED=COHORT_ARGUMENT_CONFLICT")
            result = inspect_cohort(runtime_env_path=args.runtime_env, source_path=args.source_file)
        else:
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
