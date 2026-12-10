"""V56 de-identified, read-only diagnostic of 12 frozen multivisit Cases.

This diagnoses calendar relationships only. Frozen V1 source dates are NOT
verified against current workbook, signed inspection decisions or minutes.
No owner IDs, source document names, free text or file contents are printed.
No Case is adjudicated; never interpret these flags as source approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
import re
from pathlib import Path

from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.legacy_period_qualification_scope import qualification_scope
from tools.legacy_minutes_text_evidence import classify_minutes_text
from tools.prepare_legacy_period_pending_worklist import (
    _load, verify_pending_worklist,
)
from tools.prepare_legacy_period_evidence_intake import verify_intake
from tools.private_historical_review_files import _private_dir
from tools.publish_legacy_period_campaign_head import _load_head
from tools.qualify_legacy_period_review_ledger import _require

ISO_DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
SAFE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{2,95}$")


def _dates(value: object) -> list[str]:
    """Extract ISO calendar dates, without copying document free text."""
    seen = set()
    def visit(x, depth):
        if depth > 5:
            return
        if type(x) is str:
            for match in ISO_DATE.findall(x):
                try:
                    date.fromisoformat(match)
                    seen.add(match)
                except ValueError:
                    pass
        elif type(x) in (list, tuple):
            for item in x[:50]:
                visit(item, depth + 1)
        elif type(x) is dict:
            for key, item in list(x.items())[:50]:
                if key not in {"case_id", "outcome_id", "legacy_inspection_id",
                               "source_document_reference", "reviewer"}:
                    visit(item, depth + 1)
    visit(value, 0)
    return sorted(seen)


def _safe_code(value: object) -> str:
    return value if type(value) is str and SAFE_CODE.fullmatch(value) else "UNCLASSIFIED"


def classify_visit_calendar(visits: list[dict]) -> tuple[list[dict], list[str]]:
    """Distinguish reversed ordinal order from genuine interval overlap.

    Source ordinal is never silently reordered; date inconsistencies merely
    become human-verification flags, not corrected dates or conclusions.
    """
    _require(type(visits) is list and len(visits) >= 2,
             "V57_VISIT_SEQUENCE_INVALID")
    ranges = []
    warnings = set()
    previous_start = previous_end = None
    for j, visit in enumerate(visits, 1):
        _require(type(visit) is dict and
                 type(visit.get("ordinal")) is int and
                 visit["ordinal"] == j,
                 "V56_ORDINAL_DRIFT")
        start = date.fromisoformat(visit["started_on"])
        end = date.fromisoformat(visit["ended_on"])
        _require(start <= end, "V56_INVALID_VISIT_RANGE")
        if previous_end is not None:
            if start < previous_start:
                warnings.add("VISIT_ORDINAL_REVERSED_CHRONOLOGY")
            elif start <= previous_end:
                warnings.add("VISIT_DATE_RANGES_OVERLAP")
            elif (start - previous_end).days > 1:
                warnings.add("INTER_VISIT_GAP")
        previous_start, previous_end = start, end
        ranges.append({"ordinal": j, "start": start.isoformat(),
                       "end": end.isoformat()})
    return ranges, sorted(warnings)


def inspect_multivisit(source: dict, queue: dict, chain: dict, head: dict,
                       handoff: dict, worklist: dict, blank_intake: dict,
                       loader, raw_worklist_sha: str, *,
                       expected_cases: int = 1424,
                       expected_segments: int = 1437) -> dict:
    """Source-pinned calendar inventory, not proof of actual visit dates."""
    proof = verify_pending_worklist(
        source, queue, chain, head, handoff, worklist, loader,
        expected_cases=expected_cases, expected_segments=expected_segments)
    verify_intake(worklist, raw_worklist_sha, blank_intake)
    _require(worklist["review_group"] == "REVIEW_MULTIVISIT_SEQUENCE" and
             worklist["offset"] == 0 and
             worklist["reviewed_count"] == 0 and
             len(worklist["pending"]) == 12 and
             len(blank_intake["cases"]) == 12,
             "V56_FROZEN_MULTIVISIT_SCOPE")
    source_by_id = {r["legacy_inspection_id"]: r for r in queue["records"]}
    _require(len(source_by_id) == expected_cases, "V56_QUEUE_DUPLICATES")
    results = []
    signal_counts = Counter()
    minutes_classes = Counter()
    legacy_minutes_aliases = Counter()
    flags = Counter()
    for idx, candidate in enumerate(worklist["pending"], 1):
        ident = candidate["legacy_inspection_id"]
        _require(ident in source_by_id, "V56_QUEUE_IDENTITY")
        record = source_by_id[ident]
        _require(record["case_id"] == candidate["case_id"] and
                 record["outcome_id"] == candidate["outcome_id"],
                 "V56_QUEUE_OWNER_DRIFT")
        visits = record["source_visits"]
        _require(len(visits) == candidate["source_visits_count"] and
                 len(visits) >= 2, "V56_VISIT_SCOPE")
        ranges, warnings = classify_visit_calendar(visits)
        scalar_dates = _dates(record["observed_scalar_before"])
        minutes_dates = _dates(record["observed_minutes_before"])
        # Ledger V34's source_minutes_before is a misleading historical label:
        # it is actually the persisted InspectionOutcome.minutes_recorded_on.
        # Never treat absence of that scalar as absence of db.ktra.B. bản.
        minutes_evidence = classify_minutes_text(record["observed_minutes_before"])
        minutes_classes[minutes_evidence["parse_class"]] += 1
        chronology = _safe_code(record["minutes_chronology_review"])
        signal_counts[chronology] += 1
        if chronology == "MINUTES_DATE_NOT_RECORDED" and minutes_evidence["explicit_dates"]:
            legacy_minutes_aliases["HAS_EXPLICIT_DATES_BUT_LEGACY_ISO_LABEL"] += 1
        for warning in sorted(set(warnings)):
            flags[warning] += 1
        results.append({
            "case_index": f"MV-{idx:02d}",
            "source_visits": ranges,
            "observed_scalar_iso_dates": scalar_dates,
            "observed_minutes_iso_dates": minutes_dates,
            "minutes_observation_owner": "CANONICAL_INSPECTION_OUTCOME_MINUTES_RECORDED_ON",
            "snapshot_minutes_raw_compared": False,
            "minutes_source_value_present": minutes_evidence["source_value_present"],
            "minutes_source_parse_class": minutes_evidence["parse_class"],
            "minutes_source_explicit_dates": minutes_evidence["explicit_dates"],
            "minutes_chronology_code": chronology,
            "calendar_review_flags": sorted(set(warnings)),
            "primary_documents_verified": False,
            "human_reviewer_conclusion": None,
            "independent_source_comparison": "NOT_DONE_CURRENT_WORKBOOK_AND_PRIMARY_DOCUMENTS",
        })
    _require(sum(len(x["source_visits"]) for x in results) == 25,
             "V56_MULTIVISIT_SEGMENT_DRIFT")
    return {
        "status": "V56_FROZEN_MULTIVISIT_CALENDAR_TRIAGE_ONLY",
        "source_workbook_compared": False,
        "snapshot_minutes_raw_compared": False,
        "minutes_observation_owner": "CANONICAL_INSPECTION_OUTCOME_MINUTES_RECORDED_ON",
        "inspection_dates_human_verified": 0,
        "minutes_dates_human_verified": 0,
        "reviewed_case_count": 0,
        "case_count": len(results),
        "source_segment_count": sum(len(x["source_visits"]) for x in results),
        "minutes_chronology_counts": dict(sorted(signal_counts.items())),
        "minutes_source_parse_class_counts": dict(sorted(minutes_classes.items())),
        "legacy_minutes_iso_only_label_counts": dict(sorted(legacy_minutes_aliases.items())),
        "calendar_review_flag_counts": dict(sorted(flags.items())),
        "cases": results,
        "database_mutated": False,
        "historical_writes_authorized": 0,
        "migration_authorized": False,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-dir", type=Path, required=True)
    for name in ("source", "queue", "chain", "handoff", "worklist", "intake"):
        p.add_argument("--" + name + "-filename", required=True)
        p.add_argument("--" + name + "-file-sha256", required=True)
    p.add_argument("--expected-head-sha256", required=True)
    args = p.parse_args()
    try:
        root = args.private_dir
        fd = _private_dir(root)
        try:
            head = _load_head(fd)
        finally:
            import os
            os.close(fd)
        _require(head is not None and
                 head["campaign_file_sha256"] == args.expected_head_sha256,
                 "V56_STALE_CAMPAIGN_HEAD")
        refs = {}
        for name in ("source", "queue", "chain", "handoff", "worklist", "intake"):
            refs[name] = _load(
                root, getattr(args, name + "_filename"),
                getattr(args, name + "_file_sha256"))
        loader = lambda name, digest: _load(root, name, digest)
        with qualification_scope(refs["source"], refs["queue"]):
            result = inspect_multivisit(
                refs["source"], refs["queue"], refs["chain"], head,
                refs["handoff"], refs["worklist"], refs["intake"],
                loader, args.worklist_file_sha256)
        fd = _private_dir(root)
        try:
            _require(_load_head(fd) == head, "V56_STALE_CAMPAIGN_HEAD")
        finally:
            import os
            os.close(fd)
        print(json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        reason = str(exc)
        if (isinstance(exc, ValueError) and reason.startswith("BLOCKED=")
                and reason[8:].replace("_", "").isalnum()):
            print(reason)
        else:
            print("BLOCKED=V56_MULTIVISIT_TRIAGE_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
