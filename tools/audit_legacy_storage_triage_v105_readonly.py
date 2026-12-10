"""V105 bounded historical KT-token ownership review, no extra SQL or SMB.

Considers only 4 V104 site-only entries from preapproved cached source-year
listings. Existing 1496-row read-only SQL projection supplies code ownership.
All observations are aggregate-only; never assign a document or storage root.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import re

from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_triage_v104_readonly import (
    CachedEvidenceProbe, OTHER_KT_TOKEN,
)

SCHEMA = "gxp-legacy-v105-legacy-kt-owner-crosscheck/v1"


def classify_site_only_owner(tokens: set[str], site: int,
                             by_code: dict[str, set[tuple[int, int]]]) -> str:
    """Classification is a review hint, not proof of folder ownership."""
    if not tokens:
        return "NO_KT_STYLE_TOKEN_REVIEW"
    if len(tokens) != 1:
        return "MULTIPLE_DIFFERENT_KT_TOKENS_REVIEW"
    owners = by_code.get(next(iter(tokens)), set())
    if len(owners) == 0:
        return "KT_TOKEN_NOT_IN_REHEARSAL_CASES_REVIEW"
    if len(owners) > 1:
        return "KT_TOKEN_MULTIPLE_CASE_OWNERS_REVIEW"
    if next(iter(owners))[1] == site:
        return "KT_TOKEN_OTHER_CASE_SAME_SITE_REVIEW"
    return "KT_TOKEN_OTHER_SITE_REVIEW"


class OwnerEvidenceProbe(CachedEvidenceProbe):
    def set_readonly_owners(self, owners: list[dict]) -> None:
        v102.require(len(owners) == 1496, "V105_OWNER_COUNT")
        seen_ids = set()
        by_code = defaultdict(set)
        for owner in owners:
            ident = owner.get("legacy_id")
            v102.require(type(ident) is int and ident not in seen_ids,
                         "V105_OWNER_IDENTITY")
            seen_ids.add(ident)
            site = owner.get("site_legacy_id")
            code = owner.get("legacy_inspection_code")
            if type(site) is int and site > 0 and isinstance(code, str):
                code = code.strip()
                if v102.CODE.fullmatch(code):
                    by_code[code.casefold()].add((ident, site))
        self._v105_by_code = dict(by_code)

    def probe(self, selected: list[dict]) -> dict:
        v102.require(hasattr(self, "_v105_by_code"), "V105_OWNER_INDEX_MISSING")
        base = super().probe(selected)
        v102.require(base["schema"] ==
                     "gxp-legacy-v104-cached-folder-token-triage/v1",
                     "V105_V104_SCHEMA")
        v102.require(base["site_only_code_shape_disjoint"] ==
                     {"NO_KT_STYLE_OR_EXPECTED_CODE_TEXT": 1,
                      "OTHER_KT_STYLE_TOKEN_IN_SITE_FOLDER": 3},
                     "V105_SITE_ONLY_V104_BASELINE")
        v102.require(base["site_only_folder_count_disjoint"] ==
                     {"ONE_SITE_TOKEN_FOLDER": 4},
                     "V105_SITE_FOLDER_BASELINE")

        counts = Counter()
        site_only_total = 0
        seen_folders = 0
        for item in selected:
            years = item["years"]
            site_token = f"(ID-{item['site']})".casefold()
            expected_token = f"({item['code']})".casefold()
            if not years or any(self.cache.get(y) is None for y in years):
                continue

            exact = []
            site_only = []
            for year in years:
                v102.require(year in self.cache, "V105_CACHE_MISSING")
                for name, is_dir in self.cache[year]:
                    if not is_dir:
                        continue
                    lowered = name.casefold()
                    if site_token in lowered and expected_token in lowered:
                        exact.append((year, name))
                    elif site_token in lowered:
                        site_only.append(name)
            if exact or not site_only:
                continue
            site_only_total += 1
            # V104 already classified one folder for each of these cases.
            v102.require(len(site_only) == 1, "V105_SITE_FOLDER_COUNT")
            seen_folders += 1
            tokens = {
                match.group(0)[1:-1].casefold()
                for match in OTHER_KT_TOKEN.finditer(site_only[0])
            }
            # The expected code is not in exact token format by definition.
            v102.require(item["code"].casefold() not in tokens,
                         "V105_EXPECTED_TOKEN_NOT_SITE_ONLY")
            counts[classify_site_only_owner(
                tokens, item["site"], self._v105_by_code
            )] += 1

        v102.require(site_only_total == seen_folders == 4,
                     "V105_SITE_ONLY_PARTITION")
        v102.require(sum(counts.values()) == 4, "V105_OWNER_PARTITION")
        v102.require(sum(v for k, v in counts.items()
                         if k != "NO_KT_STYLE_TOKEN_REVIEW") == 3,
                     "V105_KT_TOKEN_POPULATION")
        return {
            **base,
            "schema": SCHEMA,
            "site_only_kt_owner_review_disjoint": dict(sorted(counts.items())),
            "read_only_owner_rows_indexed": 1496,
            "additional_sql_queries_after_v102": 0,
            "additional_smb_calls_after_v104": 0,
            "site_only_folder_reassigned": False,
            "different_kt_proves_same_case": False,
            "historical_dates_modified": False,
        }


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=OwnerEvidenceProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V105_READONLY_OWNER_CROSSCHECK_FAILED")
        raise SystemExit(2)
