"""Validate human candidate-date review conclusions without granting approval.

No auto-population, migration permission, database connection or source edits.
New registers are immutable successor files; only operator supplied evidence
is checked for structure and compatibility with pinned source visit periods.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash, _exclusive_private_output
from tools.build_inspection_period_candidate_review import _guard, PINNED_CANDIDATES, PINNED_SEGMENTS
from tools.analyze_inspection_period_candidate_shapes import (
    PINNED_PRIVATE_REVIEW_SHA, analyze_candidate_shapes,
)
from tools.verify_inspection_period_human_adjudications import (
    _private, _iso, TYPES,
)
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError

SCHEMA = "gxp-inspection-period-private-candidate-human-reviews/v1"
SUPPORTED = "SOURCE_VISITS_SUPPORTED"
DECISIONS = frozenset({SUPPORTED, "CONTRADICTORY_EVIDENCE", "INSUFFICIENT_EVIDENCE"})
ENTRY_KEYS = frozenset({
    "legacy_inspection_id", "case_id", "outcome_id", "decision",
    "confirmed_visits", "reviewer_reference", "reviewed_on",
    "rationale", "evidence",
})
EVIDENCE_KEYS = frozenset({"type", "reference", "location", "observed_on",
                           "visit_ordinal"})
VISIT_KEYS = frozenset({"ordinal", "started_on", "ended_on"})


def empty_register(source_sha=None):
    """Resolve the pinned source at call time, not at function definition time.

    Synthetic offline fixtures substitute a pinned, independently verified
    source cohort; a stale default argument must never silently select a
    different cohort for either initialization or successor creation.
    """
    if source_sha is None:
        source_sha = PINNED_PRIVATE_REVIEW_SHA
    return {
        "schema_version": SCHEMA,
        "source_private_candidate_sha256": source_sha,
        "entries": [],
    }


def validate_candidate_reviews(packet, summary, register):
    triage = analyze_candidate_shapes(packet, summary)
    _guard(_hash(packet) == PINNED_PRIVATE_REVIEW_SHA and
           triage["candidate_count"] == PINNED_CANDIDATES and
           triage["source_segment_count"] == PINNED_SEGMENTS and
           summary.get("private_review_sha256") == PINNED_PRIVATE_REVIEW_SHA,
           "REVIEW_PINNED_SOURCE")
    _guard(type(register) is dict and
           set(register) == {"schema_version", "source_private_candidate_sha256",
                             "entries"} and
           register.get("schema_version") == SCHEMA and
           register.get("source_private_candidate_sha256") ==
           PINNED_PRIVATE_REVIEW_SHA and
           type(register.get("entries")) is list,
           "REVIEW_SCHEMA")
    by_id = {row["legacy_inspection_id"]: row for row in packet["entries"]}
    _guard(len(by_id) == PINNED_CANDIDATES, "REVIEW_IDENTITY")
    counts = Counter()
    reviewed = set()
    for entry in register["entries"]:
        _guard(type(entry) is dict and set(entry) == ENTRY_KEYS,
               "REVIEW_ENTRY_FIELDS")
        ident = entry["legacy_inspection_id"]
        _guard(type(ident) is int and ident in by_id and
               ident not in reviewed, "REVIEW_CASE")
        reviewed.add(ident)
        original = by_id[ident]
        _guard(entry["case_id"] == original["case_id"] and
               entry["outcome_id"] == original["outcome_id"],
               "REVIEW_OWNER_DRIFT")
        decision = entry["decision"]
        _guard(type(decision) is str and decision in DECISIONS,
               "REVIEW_DECISION")
        for field in ("reviewer_reference", "rationale"):
            _guard(type(entry[field]) is str and
                   5 <= len(entry[field].strip()) <= 1500,
                   "REVIEW_METADATA")
        _iso(entry["reviewed_on"])
        evidence = entry["evidence"]
        _guard(type(evidence) is list and 1 <= len(evidence) <= 20,
               "REVIEW_EVIDENCE")
        references, kinds, primary_visits = set(), set(), set()
        for item in evidence:
            _guard(type(item) is dict and set(item) == EVIDENCE_KEYS and
                   type(item["type"]) is str and item["type"] in TYPES,
                   "REVIEW_EVIDENCE_TYPE")
            for field in ("reference", "location"):
                _guard(type(item[field]) is str and
                       3 <= len(item[field].strip()) <= 500,
                       "REVIEW_EVIDENCE_REFERENCE")
            if item["observed_on"] is not None:
                _iso(item["observed_on"])
            ordinal = item["visit_ordinal"]
            _guard(ordinal is None or
                   (type(ordinal) is int and
                    1 <= ordinal <= len(original["source_visits"])),
                   "REVIEW_EVIDENCE_VISIT_ORDINAL")
            if item["type"] in {"INSPECTION_MINUTES", "VISIT_RECORD"} and ordinal is not None:
                primary_visits.add(ordinal)
            key = (item["type"], item["reference"], item["location"], ordinal)
            _guard(key not in references, "REVIEW_EVIDENCE_DUPLICATE")
            references.add(key)
            kinds.add(item["type"])
        visits = entry["confirmed_visits"]
        if decision == SUPPORTED:
            _guard(type(visits) is list and
                   len(visits) == len(original["source_visits"]),
                   "REVIEW_VISIT_COUNT")
            _guard(all(type(v) is dict and set(v) == VISIT_KEYS
                       for v in visits), "REVIEW_VISIT_FIELDS")
            checked = []
            prior_end = None
            for idx, visit in enumerate(visits, 1):
                _guard(type(visit["ordinal"]) is int and
                       visit["ordinal"] == idx, "REVIEW_VISIT_ORDINAL")
                start, end = _iso(visit["started_on"]), _iso(visit["ended_on"])
                _guard(start <= end and
                       (prior_end is None or prior_end < start),
                       "REVIEW_VISIT_INTERVAL")
                prior_end = end
                checked.append(visit)
            _guard(checked == original["source_visits"],
                   "REVIEW_SOURCE_MISMATCH")
            _guard("INSPECTION_MINUTES" in kinds or "VISIT_RECORD" in kinds,
                   "REVIEW_PRIMARY_VISIT_EVIDENCE")
            _guard(len(kinds) >= 2, "REVIEW_INDEPENDENT_EVIDENCE")
            _guard(primary_visits == set(range(1, len(visits) + 1)),
                   "REVIEW_EACH_VISIT_PRIMARY_EVIDENCE")
        else:
            _guard(visits is None, "REVIEW_UNRESOLVED_VISITS")
        counts[decision] += 1
    return {
        "schema_version": "gxp-inspection-period-candidate-human-review-audit/v1",
        "source_private_candidate_sha256": PINNED_PRIVATE_REVIEW_SHA,
        "human_register_sha256": _hash(register),
        "candidate_count": PINNED_CANDIDATES,
        "reviewed_count": len(reviewed),
        "unreviewed_count": PINNED_CANDIDATES - len(reviewed),
        "review_conclusion_counts": dict(sorted(counts.items())),
        "business_approval_verified": False,
        "owner_freshness_verified": False,
        "source_owner_requalification_required": True,
        "migration_authorized": False,
        "database_mutated": False,
    }


def run(candidate_path, summary_path, register_path, *,
        initialize=False, successor=None, additions=None):
    for path in (candidate_path, summary_path):
        _private(path)
    _guard(candidate_path.parent.resolve() == summary_path.parent.resolve(),
           "REVIEW_PRIVATE_DIR")
    packet = json.loads(candidate_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if initialize:
        _guard(register_path.parent.resolve() == candidate_path.parent.resolve() and
               not register_path.exists() and not register_path.is_symlink() and
               successor is None and additions is None,
               "REVIEW_INITIALIZE_OUTPUT")
        register = empty_register()
        result = validate_candidate_reviews(packet, summary, register)
        _exclusive_private_output(register_path, register)
        return result
    _private(register_path)
    _guard(register_path.parent.resolve() == candidate_path.parent.resolve(),
           "REVIEW_PRIVATE_DIR")
    register = json.loads(register_path.read_text(encoding="utf-8"))
    validate_candidate_reviews(packet, summary, register)
    if successor is None:
        _guard(additions is None, "REVIEW_ADDITIONS_WITHOUT_SUCCESSOR")
        return validate_candidate_reviews(packet, summary, register)
    _guard(additions is not None and
           successor.parent.resolve() == candidate_path.parent.resolve() and
           not successor.exists() and not successor.is_symlink(),
           "REVIEW_SUCCESSOR_OUTPUT")
    _private(additions)
    _guard(additions.parent.resolve() == candidate_path.parent.resolve(),
           "REVIEW_PRIVATE_DIR")
    update = json.loads(additions.read_text(encoding="utf-8"))
    _guard(type(update) is dict and
           set(update) == {"schema_version", "source_private_candidate_sha256",
                           "base_register_sha256", "entries"} and
           update.get("schema_version") ==
           "gxp-inspection-period-candidate-human-review-additions/v1" and
           update.get("source_private_candidate_sha256") ==
           PINNED_PRIVATE_REVIEW_SHA and
           update.get("base_register_sha256") == _hash(register) and
           type(update.get("entries")) is list and
           1 <= len(update["entries"]) <= 60,
           "REVIEW_STALE_OR_INVALID_ADDITIONS")
    base_ids = {x["legacy_inspection_id"] for x in register["entries"]}
    _guard(all(type(x) is dict and
               type(x.get("legacy_inspection_id")) is int and
               x["legacy_inspection_id"] not in base_ids
               for x in update["entries"]),
           "REVIEW_DUPLICATE_EXISTING")
    updated = empty_register()
    updated["entries"] = sorted(register["entries"] + update["entries"],
                                key=lambda e: e["legacy_inspection_id"])
    result = validate_candidate_reviews(packet, summary, updated)
    _exclusive_private_output(successor, updated)
    return {
        **result,
        "newly_recorded_count": len(update["entries"]),
        "previous_register_sha256": _hash(register),
        "source_register_unchanged": True,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-candidates", required=True, type=Path)
    p.add_argument("--candidate-summary", required=True, type=Path)
    p.add_argument("--human-reviews", required=True, type=Path)
    p.add_argument("--initialize-empty", action="store_true")
    p.add_argument("--review-additions", type=Path)
    p.add_argument("--next-register", type=Path)
    a = p.parse_args()
    try:
        _guard((a.review_additions is None) == (a.next_register is None),
               "REVIEW_ADDITIONS_PAIR")
        result = run(a.private_candidates, a.candidate_summary,
                     a.human_reviews, initialize=a.initialize_empty,
                     successor=a.next_register, additions=a.review_additions)
    except Exception as exc:
        if (isinstance(exc, DossierIntegrityError) and
                str(exc).startswith("BLOCKED=")):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_CANDIDATE_HUMAN_REVIEW_FAILED:" +
                  type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
