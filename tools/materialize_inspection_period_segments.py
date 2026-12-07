"""Guarded source-bound inspection period materialization.

This module exposes an owner-layer transaction function for a *future approved*
rehearsal migration. No CLI, no implicit commit, no GET invocation or cron path.
It MUST NOT run against rehearsal before the source audit is reviewed.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.enums import LegacyEntityType
from backend.app.db.models.phase1 import (
    Case, LegacyIdMap, InspectionOutcome, InspectionPeriodSegment,
)
from tools.backfill_inspection_outcome_periods import _locked_case_projection
from tools.plan_inspection_period_segment_reconciliation import plan_segments


class PeriodMaterializationConflict(RuntimeError):
    """The source, identity or persisted owner changed before admission."""


_CANDIDATES = frozenset({
    "CANDIDATE_SINGLE_SOURCE_VERIFIED",
    "CANDIDATE_MULTI_SOURCE_VERIFIED",
})


def _source_map(legacy_rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    from backend.app.domain.phase2_import import normalize_row, parse_int

    result: dict[int, dict[str, Any]] = {}
    for raw in legacy_rows:
        source = raw.get("__source_ktra", raw)
        if not isinstance(source, dict):
            raise PeriodMaterializationConflict("invalid source record")
        legacy_id = parse_int(normalize_row(source).get("ID"))
        if legacy_id is None or legacy_id in result:
            raise PeriodMaterializationConflict("invalid or duplicate source ID")
        result[legacy_id] = raw
    return result


def materialize_approved_periods(
    session: Session,
    *,
    audited_legacy_rows: list[dict[str, Any]],
    approved_legacy_ids: set[int],
    expected_plan: dict[str, Any],
) -> dict[str, int]:
    """Stage inserts under Case/Outcome locks, leaving commit to the caller.

    A fully audited source snapshot and immutable reviewed plan MUST be supplied
    by the future runner. A mismatched candidate, row identity or period blocks
    the *whole* outer transaction; caller MUST roll back on any exception.
    """
    if not approved_legacy_ids or any(type(x) is not int or x <= 0 for x in approved_legacy_ids):
        raise PeriodMaterializationConflict("explicit positive legacy ID cohort required")
    if expected_plan.get("schema_version") != "inspection-period-segment-source-plan/v1":
        raise PeriodMaterializationConflict("unrecognized approved plan")
    if expected_plan.get("database_mutated") is not False:
        raise PeriodMaterializationConflict("approved plan must be read-only")
    sources = _source_map(audited_legacy_rows)
    planned = expected_plan.get("records")
    if not isinstance(planned, list):
        raise PeriodMaterializationConflict("approved plan records missing")
    by_id: dict[int, dict[str, Any]] = {}
    for item in planned:
        if not isinstance(item, dict) or type(item.get("legacy_inspection_id")) is not int:
            raise PeriodMaterializationConflict("malformed approved record")
        legacy_id = item["legacy_inspection_id"]
        if legacy_id in by_id:
            raise PeriodMaterializationConflict("duplicate approved identity")
        by_id[legacy_id] = item
    if set(sources) != set(by_id) or not approved_legacy_ids <= set(sources):
        raise PeriodMaterializationConflict("source and plan populations differ")
    for legacy_id in approved_legacy_ids:
        if by_id[legacy_id].get("status") not in _CANDIDATES:
            raise PeriodMaterializationConflict("approved cohort contains unqualified source")

    completed = {"visits_inserted": 0, "outcomes_updated": 0, "already_materialized": 0}
    # Prevent unrelated dirty state from leaking through an autoflush while
    # performing a historical migration. No outer transaction ownership.
    with session.no_autoflush:
        for legacy_id in sorted(approved_legacy_ids):
            previous = by_id[legacy_id]
            current = plan_segments([sources[legacy_id]], _locked_case_projection(session, legacy_id))["records"][0]
            # Stable owner identity, source-ordered visits and source-bounded
            # scalar candidate are rechecked *under lock*, not trusted from preview.
            same_source = (
                current["case_id"] == previous["case_id"]
                and current["outcome_id"] == previous["outcome_id"]
                and current["source_visits"] == previous["source_visits"]
            )
            if not same_source:
                raise PeriodMaterializationConflict("source/owner changed since approved plan")
            if current["status"] not in _CANDIDATES | {"ALREADY_MATCHES"}:
                raise PeriodMaterializationConflict("candidate changed since approved plan")
            evidence_fields = (
                "observed_scalar_start", "observed_scalar_end",
                "observed_period_state",
            )
            if any(field not in previous for field in evidence_fields):
                raise PeriodMaterializationConflict("approved scalar evidence missing")
            # Refresh the locked ORM owners before trusting persisted values:
            # a Session identity map may contain data loaded before this call.
            case = session.scalar(
                select(Case).where(Case.id == current["case_id"]).with_for_update()
                .execution_options(populate_existing=True)
            )
            if case is None or case.legacy_inspection_id not in (None, legacy_id):
                raise PeriodMaterializationConflict("Case identity changed during lock")
            # Historical Cases may be owned exclusively by LegacyIdMap rather
            # than by the direct nullable legacy_inspection_id column.
            if case.legacy_inspection_id is None:
                mapping = session.scalar(
                    select(LegacyIdMap).where(
                        LegacyIdMap.entity_type == LegacyEntityType.CASE,
                        LegacyIdMap.legacy_id == str(legacy_id),
                        LegacyIdMap.target_table == "case",
                        LegacyIdMap.target_entity_id == case.id,
                    ).with_for_update().execution_options(populate_existing=True)
                )
                if mapping is None:
                    raise PeriodMaterializationConflict("Case lineage changed during lock")
            outcome = session.scalar(
                select(InspectionOutcome).where(
                    InspectionOutcome.id == current["outcome_id"],
                    InspectionOutcome.case_id == case.id,
                ).with_for_update().execution_options(populate_existing=True)
            )
            if outcome is None:
                raise PeriodMaterializationConflict("Outcome owner changed during lock")
            # Compare the actual refreshed columns under FOR UPDATE, not just
            # the earlier planner projection (which may have been cached).
            actual_start = (
                outcome.inspected_on.isoformat()
                if isinstance(outcome.inspected_on, date) else None
            )
            actual_end = (
                outcome.inspected_to_on.isoformat()
                if isinstance(outcome.inspected_to_on, date) else None
            )
            actual_state = outcome.inspection_period_state
            existing = list(session.scalars(select(InspectionPeriodSegment).where(
                InspectionPeriodSegment.inspection_outcome_id == outcome.id
            ).order_by(InspectionPeriodSegment.ordinal)
             .with_for_update().execution_options(populate_existing=True)))
            source_visits = current["source_visits"]
            if current["status"] == "ALREADY_MATCHES":
                persisted_visits = [{
                    "ordinal": part.ordinal,
                    "started_on": part.started_on.isoformat(),
                    "ended_on": part.ended_on.isoformat(),
                } for part in existing]
                expected_start = (source_visits[0]["started_on"]
                                  if len(source_visits) == 1 else None)
                expected_end = (source_visits[0]["ended_on"]
                                if len(source_visits) == 1 else None)
                if (persisted_visits != source_visits or actual_state != "KNOWN"
                        or actual_start != expected_start
                        or actual_end != expected_end):
                    raise PeriodMaterializationConflict("already materialized state drifted")
                completed["already_materialized"] += 1
                continue
            if current["status"] != previous["status"] or current["status"] not in _CANDIDATES:
                raise PeriodMaterializationConflict("candidate changed since approved plan")
            if (
                actual_start != previous["observed_scalar_start"]
                or actual_end != previous["observed_scalar_end"]
                or actual_state != previous["observed_period_state"]
            ):
                raise PeriodMaterializationConflict("approved scalar evidence drifted")
            if existing:
                raise PeriodMaterializationConflict("period rows appeared during admission")
            new_segments = []
            for visit in source_visits:
                segment = InspectionPeriodSegment(
                    inspection_outcome_id=outcome.id,
                    ordinal=visit["ordinal"],
                    started_on=date.fromisoformat(visit["started_on"]),
                    ended_on=date.fromisoformat(visit["ended_on"]),
                )
                session.add(segment)
                new_segments.append(segment)
            # Only one visit admits compatibility scalar projection.
            if len(source_visits) == 1:
                outcome.inspected_on = date.fromisoformat(source_visits[0]["started_on"])
                outcome.inspected_to_on = date.fromisoformat(source_visits[0]["ended_on"])
            outcome.inspection_period_state = "KNOWN"
            # Explicitly scope the flush: the caller may hold unrelated dirty
            # objects, and this helper does not own their transaction.
            session.flush([outcome, *new_segments])
            completed["outcomes_updated"] += 1
            completed["visits_inserted"] += len(source_visits)
    return completed
