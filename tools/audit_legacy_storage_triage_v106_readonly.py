"""V106 source-pinned sibling-case evidence checks for four V105 Site-only Cases.

No extra SQL, SMB or document I/O. This does NOT certify reinspection lineage
or approve moving folder links, overriding legacy dates, or migrating records.
"""
from __future__ import annotations

from collections import Counter
from datetime import date
import re

from backend.app.domain.inspection_periods import (
    InspectionPeriodSourceState, parse_legacy_inspection_periods,
)
from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_triage_v104_readonly import OTHER_KT_TOKEN
from tools.audit_legacy_storage_triage_v105_readonly import OwnerEvidenceProbe

SCHEMA = "gxp-legacy-v106-sibling-case-source-evidence/v1"
IMPORTED_KT_SHAPE = re.compile(r"kt-([1-9][0-9]{0,9})-([a-z0-9_.-]+)\Z", re.ASCII)


def decision_coverage(target: int, other: int) -> str:
    if target and other:
        return "BOTH_CASES_HAVE_RECORDED_DECISION_METADATA"
    if target or other:
        return "ONE_CASE_HAS_RECORDED_DECISION_METADATA"
    return "NEITHER_CASE_HAS_RECORDED_DECISION_METADATA"


def visit_relation(a: tuple[date, date] | None,
                   b: tuple[date, date] | None) -> str:
    if a is None or b is None:
        return "SOURCE_VISIT_INTERVAL_UNRESOLVED"
    if a[1] < b[0]:
        return "TARGET_SOURCE_VISIT_BEFORE_OTHER"
    if b[1] < a[0]:
        return "OTHER_SOURCE_VISIT_BEFORE_TARGET"
    return "SOURCE_VISIT_INTERVALS_OVERLAP"


def source_visit_interval(row: dict) -> tuple[date, date] | None:
    parsed = parse_legacy_inspection_periods(row.get("inspected_at"))
    if parsed.state != InspectionPeriodSourceState.KNOWN or len(parsed.segments) != 1:
        return None
    s = parsed.segments[0]
    return (s.started_on, s.ended_on)


def unknown_kt_source_anchor(code: str, source_ids: set[int]) -> str:
    """Pure lexical check: never treat a code fragment as folder ownership."""
    match = IMPORTED_KT_SHAPE.fullmatch(code)
    if match is None:
        return "NOT_CANONICAL_IMPORTED_KT_SYNTAX"
    number = int(match.group(1))
    return ("SYNTACTIC_LEGACY_ID_IN_FROZEN_SOURCE"
            if number in source_ids else "SYNTACTIC_LEGACY_ID_OUTSIDE_FROZEN_SOURCE")


class SiblingSourceEvidenceProbe(OwnerEvidenceProbe):
    def set_readonly_owners(self, owners: list[dict]) -> None:
        super().set_readonly_owners(owners)
        v102.require(len(owners) == 1496, "V106_OWNER_COUNT")
        self._v106_owners = {}
        for owner in owners:
            ident = owner["legacy_id"]
            count = owner.get("recorded_decision_count")
            v102.require(type(count) is int and count >= 0, "V106_DECISION_COUNT")
            self._v106_owners[ident] = {
                "site": owner.get("site_legacy_id"),
                "decisions": count,
                "code": owner.get("legacy_inspection_code"),
            }

    def set_readonly_source(self, source: dict[int, dict]) -> None:
        v102.require(len(source) == 1496, "V106_SOURCE_COUNT")
        v102.require(set(source) == set(getattr(self, "_v106_owners", {})),
                     "V106_SOURCE_OWNER_KEYS")
        self._v106_source = source

    def probe(self, selected: list[dict]) -> dict:
        v102.require(hasattr(self, "_v106_source"), "V106_FROZEN_SOURCE_MISSING")
        base = super().probe(selected)
        v102.require(base["schema"] == "gxp-legacy-v105-legacy-kt-owner-crosscheck/v1",
                     "V106_V105_SCHEMA")
        v102.require(base["site_only_kt_owner_review_disjoint"] == {
            "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW": 1,
            "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW": 2,
            "NO_KT_STYLE_TOKEN_REVIEW": 1,
        }, "V106_V105_BASELINE")

        decision_counts = Counter()
        visit_counts = Counter()
        unknown_anchor = Counter()
        no_code = 0
        verified_pairs = 0

        for item in selected:
            if not item["years"] or any(
                self.cache.get(y) is None for y in item["years"]
            ):
                continue
            site_token = f"(ID-{item['site']})".casefold()
            code_token = f"({item['code']})".casefold()
            exact = False
            candidate_folders = []
            for year in item["years"]:
                v102.require(year in self.cache, "V106_CACHE_MISSING")
                for name, is_dir in self.cache[year]:
                    if not is_dir or site_token not in name.casefold():
                        continue
                    if code_token in name.casefold():
                        exact = True
                    else:
                        candidate_folders.append(name)
            if exact or not candidate_folders:
                continue
            v102.require(len(candidate_folders) == 1, "V106_SITE_ONLY_FOLDER_COUNT")
            tokens = {
                x.group(0)[1:-1].casefold()
                for x in OTHER_KT_TOKEN.finditer(candidate_folders[0])
            }
            if not tokens:
                no_code += 1
                continue
            v102.require(len(tokens) == 1, "V106_SINGLE_OTHER_KT")
            other_code = next(iter(tokens))
            possible_other = self._v105_by_code.get(other_code, set())
            if not possible_other:
                unknown_anchor[unknown_kt_source_anchor(
                    other_code, set(self._v106_source)
                )] += 1
                continue
            v102.require(len(possible_other) == 1, "V106_AMBIGUOUS_OTHER_OWNER")
            other_id, other_site = next(iter(possible_other))
            v102.require(other_site == item["site"], "V106_OTHER_SITE_DRIFT")
            target_owners = self._v105_by_code.get(item["code"].casefold(), set())
            v102.require(len(target_owners) == 1, "V106_TARGET_OWNER_NOT_UNIQUE")
            target_id, target_site = next(iter(target_owners))
            v102.require(target_site == item["site"] and target_id != other_id,
                         "V106_TARGET_OTHER_IDENTITY")
            a = self._v106_owners[target_id]
            b = self._v106_owners[other_id]
            v102.require(a["site"] == b["site"] == item["site"],
                         "V106_SITE_FK_DRIFT")
            decision_counts[decision_coverage(a["decisions"], b["decisions"])] += 1
            visit_counts[visit_relation(
                source_visit_interval(self._v106_source[target_id]),
                source_visit_interval(self._v106_source[other_id]),
            )] += 1
            verified_pairs += 1

        v102.require(verified_pairs == 2, "V106_TWO_SAME_SITE_PAIRS")
        v102.require(sum(decision_counts.values()) == 2, "V106_DECISION_PARTITION")
        v102.require(sum(visit_counts.values()) == 2, "V106_VISIT_PARTITION")
        v102.require(sum(unknown_anchor.values()) == 1, "V106_UNKNOWN_TOKEN_PARTITION")
        v102.require(no_code == 1, "V106_NO_KT_PARTITION")
        return {
            **base,
            "schema": SCHEMA,
            "same_site_other_case_decision_coverage_disjoint":
                dict(sorted(decision_counts.items())),
            "same_site_other_case_source_visit_relation_disjoint":
                dict(sorted(visit_counts.items())),
            "unowned_kt_frozen_source_syntax_disjoint":
                dict(sorted(unknown_anchor.items())),
            "site_only_folder_without_kt": no_code,
            "same_site_other_case_pairs_reviewed": verified_pairs,
            "direct_case_lineage_evidence_observed": False,
            "decision_relationship_evidence_observed": False,
            "case_to_folder_assignment_authorized": False,
            "additional_sql_queries_after_v102": 0,
            "additional_smb_calls_after_v105": 0,
            "document_content_read": False,
        }


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=SiblingSourceEvidenceProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V106_READONLY_SOURCE_CROSSCHECK_FAILED")
        raise SystemExit(2)
