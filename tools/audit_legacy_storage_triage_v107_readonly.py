"""V107 strictly read-only QDKT decision-relation evidence for two sibling-site pairs.

One bounded read-only decision metadata query inside V102's existing verified
rehearsal transaction; zero extra SMB calls; no content or storage writes.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import re

from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_triage_v104_readonly import OTHER_KT_TOKEN
from tools.audit_legacy_storage_triage_v106_readonly import SiblingSourceEvidenceProbe

SCHEMA = "gxp-legacy-v107-cross-case-decision-evidence/v1"
KNOWN_RELATIONS = {"REPLACES", "AMENDS"}


def classify_decision_pair(
    left: list[dict], right: list[dict],
) -> str:
    """Describe recorded decision metadata only, never approve Case lineage."""
    if not left and not right:
        return "NEITHER_CASE_HAS_RECORDED_DECISIONS"
    if not left or not right:
        return "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS"

    left_ids = {row["decision_id"] for row in left}
    right_ids = {row["decision_id"] for row in right}
    cross = [
        row["relation_type"]
        for row in left if row["related_decision_id"] in right_ids
    ] + [
        row["relation_type"]
        for row in right if row["related_decision_id"] in left_ids
    ]
    if cross:
        if any(rel not in KNOWN_RELATIONS for rel in cross):
            return "CROSS_CASE_DECISION_LINK_UNRECOGNIZED_RELATION_REVIEW"
        return "CROSS_CASE_DECISION_LINK_RECORDED_REVIEW"

    left_refs = {row["reference"].strip().casefold()
                 for row in left if isinstance(row["reference"], str)
                 and row["reference"].strip()}
    right_refs = {row["reference"].strip().casefold()
                  for row in right if isinstance(row["reference"], str)
                  and row["reference"].strip()}
    if left_refs & right_refs:
        return "SHARED_DECISION_REFERENCE_NO_CROSS_CASE_LINK_REVIEW"
    return "BOTH_CASES_DECISIONS_NO_CROSS_CASE_LINK_REVIEW"


class DecisionEvidenceProbe(SiblingSourceEvidenceProbe):
    def set_readonly_decisions(self, rows: list[dict]) -> None:
        v102.require(hasattr(self, "_v106_owners"), "V107_OWNER_HOOK_REQUIRED")
        v102.require(isinstance(rows, list) and len(rows) < 20001,
                     "V107_DECISION_ROW_BUDGET")
        decision_ids = set()
        grouped = defaultdict(list)
        for row in rows:
            v102.require(isinstance(row, dict), "V107_DECISION_SHAPE")
            ident = row.get("legacy_id")
            did = row.get("decision_id")
            related = row.get("related_decision_id")
            rel_type = row.get("relation_type")
            reference = row.get("reference")
            v102.require(type(ident) is int and ident in self._v106_owners,
                         "V107_DECISION_OWNER")
            v102.require(isinstance(did, str) and bool(did) and did not in decision_ids,
                         "V107_DECISION_ID")
            v102.require(related is None or isinstance(related, str),
                         "V107_RELATED_DECISION_SHAPE")
            v102.require(rel_type is None or rel_type in KNOWN_RELATIONS,
                         "V107_RELATION_SHAPE")
            v102.require((related is None) == (rel_type is None),
                         "V107_RELATION_PAIR")
            v102.require(isinstance(reference, str) and bool(reference.strip()),
                         "V107_REFERENCE_SHAPE")
            decision_ids.add(did)
            grouped[ident].append({
                "decision_id": did,
                "related_decision_id": related,
                "relation_type": rel_type,
                "reference": reference,
            })

        # Check exact one-query projection against independently read per-Case
        # decision counts. Not all relations must point within legacy cohort.
        v102.require(all(
            len(grouped.get(ident, ())) == owner["decisions"]
            for ident, owner in self._v106_owners.items()
        ), "V107_DECISION_COUNT_PARITY")
        self._v107_decisions = dict(grouped)

    def probe(self, selected: list[dict]) -> dict:
        v102.require(hasattr(self, "_v107_decisions"), "V107_DECISIONS_MISSING")
        base = super().probe(selected)
        v102.require(base["schema"] == "gxp-legacy-v106-sibling-case-source-evidence/v1",
                     "V107_V106_SCHEMA")
        v102.require(base["same_site_other_case_pairs_reviewed"] == 2,
                     "V107_PAIR_BASELINE")
        categories = Counter()
        decisions_found = 0

        for item in selected:
            years = item["years"]
            if not years or any(self.cache.get(y) is None for y in years):
                continue
            site_token = f"(ID-{item['site']})".casefold()
            exact_token = f"({item['code']})".casefold()
            exact = False
            site_only = []
            for year in years:
                v102.require(year in self.cache, "V107_CACHE_MISSING")
                for name, is_dir in self.cache[year]:
                    if not is_dir or site_token not in name.casefold():
                        continue
                    if exact_token in name.casefold():
                        exact = True
                    else:
                        site_only.append(name)
            if exact or not site_only:
                continue
            v102.require(len(site_only) == 1, "V107_SITE_FOLDER_COUNT")
            tokens = {m.group(0)[1:-1].casefold()
                      for m in OTHER_KT_TOKEN.finditer(site_only[0])}
            if len(tokens) != 1:
                continue
            other = self._v105_by_code.get(next(iter(tokens)), set())
            if len(other) != 1:
                continue
            other_id, other_site = next(iter(other))
            if other_site != item["site"]:
                continue
            target = self._v105_by_code.get(item["code"].casefold(), set())
            v102.require(len(target) == 1, "V107_TARGET_OWNER")
            target_id, target_site = next(iter(target))
            v102.require(target_site == other_site and target_id != other_id,
                         "V107_DIFFERENT_CASE_SAME_SITE")
            categories[classify_decision_pair(
                self._v107_decisions.get(target_id, []),
                self._v107_decisions.get(other_id, []),
            )] += 1
            decisions_found += 1

        v102.require(decisions_found == sum(categories.values()) == 2,
                     "V107_TWO_PAIR_PARTITION")
        v102.require(sum(v for key, v in categories.items()
                         if key == "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS") == 1,
                     "V107_V106_ONE_DECISION_PAIR_BASELINE")
        v102.require(sum(v for key, v in categories.items()
                         if key not in {
                             "ONLY_ONE_CASE_HAS_RECORDED_DECISIONS",
                             "NEITHER_CASE_HAS_RECORDED_DECISIONS",
                         }) == 1, "V107_V106_BOTH_DECISION_PAIR_BASELINE")

        return {
            **base,
            "schema": SCHEMA,
            "same_site_pair_decision_relation_review_disjoint":
                dict(sorted(categories.items())),
            "decision_metadata_rows_scanned": sum(
                len(x) for x in self._v107_decisions.values()
            ),
            "decision_metadata_query_readonly": True,
            "additional_readonly_decision_queries": 1,
            "additional_smb_calls_after_v106": 0,
            "external_kt_provenance_verified": False,
            "case_parent_child_lineage_proven": False,
            "folder_identity_automatically_reconciled": False,
            "document_content_read": False,
            "database_writes": 0,
        }


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=DecisionEvidenceProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V107_READONLY_DECISION_EVIDENCE_FAILED")
        raise SystemExit(2)
