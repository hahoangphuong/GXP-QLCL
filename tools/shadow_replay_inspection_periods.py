"""Owner-bound full-candidate shadow rehearsal on a disposable local PostgreSQL DB.

Reads the audited snapshot and rehearsal owners using the existing READ ONLY IAP
query, pins ALL three baseline fingerprints, and replays eligible source visits
only on a locally isolated PostgreSQL test schema. Outer transaction ROLLBACK
is mandatory. Never an approval to write rehearsal or production.
"""
from __future__ import annotations

import argparse
from datetime import date
from ipaddress import ip_address
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.enums import CaseState, LegacyEntityType
from backend.app.db.models.phase1 import (
    Case, Company, InspectionOutcome, InspectionPeriodSegment, LegacyIdMap,
    ProductionLine, Site,
)
from tools.audit_inspection_period_owner_bound_iap import (
    candidate_summary, fetch_owner_tables_via_iap, owner_projection,
    verify_rehearsal_baseline,
)
from tools.backfill_inspection_outcome_periods import (
    CANONICAL_SNAPSHOT_SHA256, CANONICAL_WORKBOOK_SHA256,
    load_audited_snapshot_json,
)
from tools.materialize_inspection_period_segments import materialize_approved_periods
from tools.plan_inspection_period_segment_reconciliation import plan_segments


def _require_disposable_local_url():
    if os.getenv("GXP_QA_DISPOSABLE_POSTGRES") != "YES_DISPOSABLE_ONLY":
        raise RuntimeError("BLOCKED=DISPOSABLE_POSTGRES_REQUIRED")
    raw = os.getenv("DATABASE_URL", "")
    if not raw:
        raise RuntimeError("BLOCKED=DISPOSABLE_DATABASE_URL_MISSING")
    parsed = make_url(raw)
    if (not parsed.drivername.startswith("postgresql")
            or parsed.database != "gxp_qlcl_test"
            or parsed.host not in {"127.0.0.1", "localhost"}):
        raise RuntimeError("BLOCKED=NOT_LOCAL_DISPOSABLE_POSTGRES")
    return raw


def _require_actual_loopback_server(db_name, address):
    if db_name != "gxp_qlcl_test" or address is None:
        raise RuntimeError("BLOCKED=POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE")
    try:
        parsed = ip_address(address)
    except ValueError as exc:
        raise RuntimeError("BLOCKED=POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE") from exc
    if parsed not in {ip_address("127.0.0.1"), ip_address("::1")}:
        raise RuntimeError("BLOCKED=POSTGRES_SERVER_NOT_LOCAL_DISPOSABLE")


_ELIGIBLE = {
    "CANDIDATE_SINGLE_SOURCE_VERIFIED", "CANDIDATE_MULTI_SOURCE_VERIFIED",
}
_SHADOW_TABLES = [
    Company.__table__, Site.__table__, ProductionLine.__table__, Case.__table__,
    LegacyIdMap.__table__, InspectionOutcome.__table__,
    InspectionPeriodSegment.__table__,
]


def _date(value):
    return None if value is None else date.fromisoformat(value)


def _eligible_records(plan):
    records = [row for row in plan["records"] if row["status"] in _ELIGIBLE]
    if any(not row["source_visits"] for row in records):
        raise RuntimeError("BLOCKED=EMPTY_QUALIFIED_VISITS")
    return records


def _seed_shadow(conn, payload, plan):
    """Copy only qualified owner identities/scalars; never copy unrelated data."""
    by_id = {str(row["id"]): row for row in payload["cases"]}
    by_outcome = {str(row["id"]): row for row in payload["outcomes"]}
    approved = _eligible_records(plan)
    # A single disposable Site/Company is sufficient for foreign keys; it
    # cannot encode real-world site identity or be mistaken for a live clone.
    with Session(bind=conn, autoflush=False) as session:
        company = Company(legal_name="GXP DISPOSABLE SHADOW QA")
        session.add(company)
        session.flush()
        site = Site(company_id=company.id, site_name="GXP DISPOSABLE SHADOW QA")
        session.add(site)
        session.flush()
        for record in approved:
            case_data = by_id.get(str(record["case_id"]))
            outcome_data = by_outcome.get(str(record["outcome_id"]))
            if case_data is None or outcome_data is None:
                raise RuntimeError("BLOCKED=OWNER_NOT_IN_READONLY_PAYLOAD")
            if str(outcome_data["case_id"]) != str(record["case_id"]):
                raise RuntimeError("BLOCKED=OUTCOME_OWNER_DRIFT")
            session.add(Case(
                id=str(record["case_id"]),
                legacy_inspection_id=case_data["legacy_inspection_id"],
                site_id=site.id, gxp_type="GMP",
                state=CaseState.APPLICATION_RECEIVED,
            ))
            session.add(InspectionOutcome(
                id=str(record["outcome_id"]),
                case_id=str(record["case_id"]),
                inspected_on=_date(outcome_data["inspected_on"]),
                inspected_to_on=_date(outcome_data["inspected_to_on"]),
                inspection_period_state=outcome_data["inspection_period_state"],
            ))
        session.flush()
        accepted_case_ids = {str(rec["case_id"]) for rec in approved}
        # Recreate all CASE mappings for approved Cases with their exact
        # entity/legacy/target identity, using only fresh disposable row UUIDs.
        for mapping in payload["mappings"]:
            if str(mapping["target_entity_id"]) not in accepted_case_ids:
                continue
            if mapping["entity_type"] != "CASE" or mapping["target_table"] != "case":
                raise RuntimeError("BLOCKED=UNEXPECTED_OWNER_MAPPING")
            session.add(LegacyIdMap(
                entity_type=LegacyEntityType.CASE,
                legacy_id=mapping["legacy_id"],
                target_table="case",
                target_entity_id=str(mapping["target_entity_id"]),
            ))
        session.flush()
        # The synthetic clone baseline is allowed to commit ONCE locally.
        conn.commit()


def _assert_shadow_rows(conn, records):
    actual = list(conn.execute(
        select(
            InspectionOutcome.case_id,
            InspectionOutcome.inspected_on,
            InspectionOutcome.inspected_to_on,
            InspectionOutcome.inspection_period_state,
            InspectionPeriodSegment.ordinal,
            InspectionPeriodSegment.started_on,
            InspectionPeriodSegment.ended_on,
        ).join(
            InspectionPeriodSegment,
            InspectionPeriodSegment.inspection_outcome_id == InspectionOutcome.id,
        ).order_by(InspectionOutcome.case_id, InspectionPeriodSegment.ordinal)
    ))
    expected = []
    for record in records:
        visits = record["source_visits"]
        for visit in visits:
            expected.append((
                str(record["case_id"]),
                _date(visits[0]["started_on"]) if len(visits) == 1 else _date(record["observed_scalar_start"]),
                _date(visits[0]["ended_on"]) if len(visits) == 1 else _date(record["observed_scalar_end"]),
                "KNOWN",
                visit["ordinal"], _date(visit["started_on"]), _date(visit["ended_on"]),
            ))
    if sorted(tuple(row) for row in actual) != sorted(expected):
        raise RuntimeError("BLOCKED=SHADOW_SEGMENT_OR_SCALAR_MISMATCH")
    return len(actual)


def shadow_replay(snapshot_path, baseline_path, *, payload=None):
    """Return aggregates only, never owner identities, source text, or dates."""
    if os.getenv("GXP_QA_SHADOW_REPLAY") != "YES_EXPLICIT_SHADOW_ONLY":
        raise RuntimeError("BLOCKED=SHADOW_EXPLICIT_OPT_IN_REQUIRED")
    url = _require_disposable_local_url()
    snapshot = load_audited_snapshot_json(
        snapshot_path,
        expected_workbook_sha256=CANONICAL_WORKBOOK_SHA256,
        expected_snapshot_sha256=CANONICAL_SNAPSHOT_SHA256,
    )
    owners = fetch_owner_tables_via_iap() if payload is None else payload
    summary = candidate_summary(snapshot["legacy_rows"], owners)
    summary["snapshot_sha256"] = snapshot["file_integrity_sha256"]
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    verify_rehearsal_baseline(summary, baseline)
    plan = plan_segments(snapshot["legacy_rows"], owner_projection(owners))
    candidates = _eligible_records(plan)
    ids = {row["legacy_inspection_id"] for row in candidates}
    segment_count = sum(len(row["source_visits"]) for row in candidates)
    if len(candidates) != baseline["counts"]["candidate_single_count"] + baseline["counts"]["candidate_multi_count"]:
        raise RuntimeError("BLOCKED=SHADOW_CANDIDATE_COUNT_DRIFT")
    if segment_count != baseline["counts"]["candidate_source_segment_count"]:
        raise RuntimeError("BLOCKED=SHADOW_VISIT_COUNT_DRIFT")
    if any(row["status"] in _ELIGIBLE and row["legacy_inspection_id"] not in ids
           for row in plan["records"]):
        raise RuntimeError("BLOCKED=SHADOW_COHORT_DRIFT")

    # Never open the user or Cloud database for writes. The only write target
    # must be the explicitly configured temporary LOCAL gxp_qlcl_test.
    engine = create_engine(url, pool_pre_ping=True)
    schema = "gxp_period_shadow_" + uuid4().hex[:16]
    try:
        with engine.connect() as conn:
            db_name, address = conn.execute(
                text("SELECT current_database(), host(inet_server_addr())")
            ).one()
            _require_actual_loopback_server(db_name, address)
            conn.rollback()
            created = False
            try:
                conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                conn.commit()
                created = True
                conn.exec_driver_sql(f'SET search_path TO "{schema}", public')
                conn.commit()
                Base.metadata.create_all(conn, tables=_SHADOW_TABLES, checkfirst=False)
                conn.commit()
                _seed_shadow(conn, owners, plan)
                baseline_scalar = conn.execute(
                    select(InspectionOutcome.id, InspectionOutcome.inspected_on,
                           InspectionOutcome.inspected_to_on,
                           InspectionOutcome.inspection_period_state)
                ).all()
                conn.rollback()
                if len(baseline_scalar) != len(candidates):
                    raise RuntimeError("BLOCKED=SHADOW_SEED_COUNT_DRIFT")
                txn = conn.begin()
                try:
                    with Session(bind=conn, autoflush=False) as session:
                        tally = materialize_approved_periods(
                            session, audited_legacy_rows=snapshot["legacy_rows"],
                            approved_legacy_ids=ids, expected_plan=plan,
                        )
                        if tally != {
                            "visits_inserted": segment_count,
                            "outcomes_updated": len(candidates),
                            "already_materialized": 0,
                        }:
                            raise RuntimeError("BLOCKED=SHADOW_WRITE_TALLY_DRIFT")
                        compared = _assert_shadow_rows(conn, candidates)
                        if compared != segment_count:
                            raise RuntimeError("BLOCKED=SHADOW_ROW_COUNT_DRIFT")
                        # Re-enter the real writer with the original reviewed
                        # plan, inside the SAME disposable transaction. All 526
                        # source-confirmed cases must be idempotent.
                        second = materialize_approved_periods(
                            session, audited_legacy_rows=snapshot["legacy_rows"],
                            approved_legacy_ids=ids, expected_plan=plan,
                        )
                        if second != {
                            "visits_inserted": 0,
                            "outcomes_updated": 0,
                            "already_materialized": len(candidates),
                        }:
                            raise RuntimeError("BLOCKED=SHADOW_IDEMPOTENCY_TALLY_DRIFT")
                        if _assert_shadow_rows(conn, candidates) != segment_count:
                            raise RuntimeError("BLOCKED=SHADOW_IDEMPOTENCY_ROW_DRIFT")
                finally:
                    # Even a successful double pass MUST be rolled back.
                    txn.rollback()
                left = conn.scalar(select(func.count()).select_from(InspectionPeriodSegment))
                post_scalar = conn.execute(
                    select(InspectionOutcome.id, InspectionOutcome.inspected_on,
                           InspectionOutcome.inspected_to_on,
                           InspectionOutcome.inspection_period_state)
                ).all()
                if (left != 0 or sorted(tuple(row) for row in post_scalar)
                        != sorted(tuple(row) for row in baseline_scalar)):
                    raise RuntimeError("BLOCKED=SHADOW_ROLLBACK_FAILED")
                conn.rollback()
                # Exercise atomic failure AFTER half of the real candidate
                # cohort has staged inserts, but before the final case.
                # This is a deliberately injected error on the disposable
                # schema only, using the same real source/owner records.
                from tools import materialize_inspection_period_segments as writer
                original_locked = writer._locked_case_projection
                pivot = sorted(ids)[len(ids) // 2]

                def injected_failure(session, legacy_id):
                    if legacy_id == pivot:
                        raise writer.PeriodMaterializationConflict(
                            "injected shadow midway failure"
                        )
                    return original_locked(session, legacy_id)

                failure_seen = False
                staged_before_failure = 0
                failure_txn = conn.begin()
                try:
                    writer._locked_case_projection = injected_failure
                    try:
                        with Session(bind=conn, autoflush=False) as session:
                            writer.materialize_approved_periods(
                                session,
                                audited_legacy_rows=snapshot["legacy_rows"],
                                approved_legacy_ids=ids,
                                expected_plan=plan,
                            )
                    except writer.PeriodMaterializationConflict as exc:
                        if str(exc) != "injected shadow midway failure":
                            raise
                        failure_seen = True
                        staged_before_failure = conn.scalar(
                            select(func.count()).select_from(InspectionPeriodSegment)
                        )
                    if (not failure_seen or not
                            0 < staged_before_failure < segment_count):
                        raise RuntimeError("BLOCKED=SHADOW_FAILURE_INJECTION_NOT_EXERCISED")
                finally:
                    writer._locked_case_projection = original_locked
                    failure_txn.rollback()
                restored_rows = conn.execute(
                    select(InspectionOutcome.id, InspectionOutcome.inspected_on,
                           InspectionOutcome.inspected_to_on,
                           InspectionOutcome.inspection_period_state)
                ).all()
                restored_count = conn.scalar(
                    select(func.count()).select_from(InspectionPeriodSegment)
                )
                if (restored_count != 0 or
                        sorted(tuple(row) for row in restored_rows)
                        != sorted(tuple(row) for row in baseline_scalar)):
                    raise RuntimeError("BLOCKED=SHADOW_MIDWAY_FAILURE_ROLLBACK_DRIFT")
                conn.rollback()
            finally:
                if conn.in_transaction():
                    conn.rollback()
                conn.exec_driver_sql("RESET search_path")
                conn.commit()
                if created:
                    conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
                    conn.commit()
    finally:
        engine.dispose()
    return {
        "schema_version": "gxp-period-shadow-rollback/v1",
        "baseline_check": "MATCHED",
        "source_rows": summary["source_rows"],
        "candidates_verified": len(candidates),
        "segments_verified": segment_count,
        "idempotent_candidates_verified": len(candidates),
        "midway_failure_rollback": "VERIFIED",
        "disposable_shadow_rollback": "VERIFIED",
        "real_rehearsal_database_mutated": False,
        "migration_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args()
    try:
        receipt = shadow_replay(args.snapshot, args.baseline)
    except Exception as exc:
        # SQLAlchemy errors can embed owner IDs/source dates in parameters.
        # Keep CLI diagnostics classification-only, never echo raw exceptions.
        safe = str(exc)
        if isinstance(exc, RuntimeError) and safe.startswith("BLOCKED="):
            print(safe, file=sys.stderr)
        else:
            print("BLOCKED=SHADOW_REPLAY_FAILED:" + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(receipt, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
