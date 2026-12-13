"""V104 privacy-preserving, zero-additional-IO triage of V103 cached SMB metadata.

Runs V103 first, then classifies only its already-enumerated source-year entries.
No expanded years, path searches, new SMB calls, document opens or DB writes.
"""
from __future__ import annotations

from collections import Counter
import json
import re

from tools.audit_legacy_storage_candidates_v102_readonly import require
from tools.audit_legacy_storage_triage_v103_readonly import DiagnosticProbe as V103Probe
from tools import audit_legacy_storage_candidates_v102_readonly as v102

SCHEMA = "gxp-legacy-v104-cached-folder-token-triage/v1"
OTHER_KT_TOKEN = re.compile(r"\(KT-[A-Za-z0-9_.-]{1,64}\)", re.IGNORECASE | re.ASCII)


class CachedEvidenceProbe(V103Probe):
    """V104 never issues another SMB call after V103's bounded listings."""

    def probe(self, selected: list[dict]) -> dict:
        base = super().probe(selected)
        require(base["schema"] == "gxp-legacy-v103-bounded-metadata-triage/v1",
                "V104_SOURCE_SCHEMA")
        source_statuses = base["status_disjoint"]
        require(source_statuses == {
            "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
            "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
            "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
        }, "V104_BASELINE")

        site_only_shapes = Counter()
        site_only_folders = Counter()
        neither_shapes = Counter()
        unavailable_shapes = Counter()
        source_year_references = Counter()

        for item in selected:
            years = item["years"]
            if not years:
                # V103 baseline has no insufficient source identities.
                require(False, "V104_SOURCE_IDENTITY")
            site_token = f"(ID-{item['site']})".lower()
            code_token = f"({item['code']})".lower()
            exact = []
            site_only = []
            available_years = 0
            unavailable_years = 0
            nonempty_years = 0

            for year in years:
                # V103 filled the cache; no call to self._year/list_year here.
                require(year in self.cache, "V104_CACHE_MISSING")
                entries = self.cache[year]
                if entries is None:
                    unavailable_years += 1
                    continue
                available_years += 1
                if entries:
                    nonempty_years += 1
                for name, is_dir in entries:
                    if not is_dir:
                        continue
                    lower = name.lower()
                    if site_token in lower and code_token in lower:
                        exact.append((year, name))
                    elif site_token in lower:
                        site_only.append(name)

            if unavailable_years:
                # V103 prioritizes uncertainty even if an exact match was seen.
                if available_years:
                    unavailable_shapes["SOME_SOURCE_YEARS_AVAILABLE"] += 1
                else:
                    unavailable_shapes["ALL_SOURCE_YEARS_UNAVAILABLE"] += 1
                source_year_references["UNAVAILABLE_YEAR_REFERENCES"] += unavailable_years
                continue

            if exact:
                # V103 has already classified exact matches and read children.
                continue

            if site_only:
                site_only_folders[
                    "ONE_SITE_TOKEN_FOLDER" if len(site_only) == 1
                    else "MULTIPLE_SITE_TOKEN_FOLDERS"
                ] += 1
                if any(OTHER_KT_TOKEN.search(name) for name in site_only):
                    site_only_shapes["OTHER_KT_STYLE_TOKEN_IN_SITE_FOLDER"] += 1
                elif any(item["code"].lower() in name.lower()
                         for name in site_only):
                    site_only_shapes["EXPECTED_CODE_TEXT_WITHOUT_EXACT_TOKEN"] += 1
                else:
                    site_only_shapes["NO_KT_STYLE_OR_EXPECTED_CODE_TEXT"] += 1
            else:
                if not nonempty_years:
                    neither_shapes["CHECKED_YEARS_EMPTY"] += 1
                else:
                    neither_shapes["CHECKED_YEARS_NONEMPTY_NO_SITE_TOKEN"] += 1

        require(sum(site_only_shapes.values()) == 4, "V104_SITE_ONLY_PARTITION")
        require(sum(site_only_folders.values()) == 4, "V104_SITE_FOLDER_PARTITION")
        require(sum(neither_shapes.values()) == 25, "V104_NEITHER_PARTITION")
        require(sum(unavailable_shapes.values()) == 3, "V104_UNAVAILABLE_PARTITION")
        require(source_year_references["UNAVAILABLE_YEAR_REFERENCES"]
                == base["unavailable_year_evidence"]["UNAVAILABLE_YEAR_REFERENCES"],
                "V104_UNAVAILABLE_REFERENCES")
        # Keep V103 observed child/year totals, and verify the same 144 records.
        require(sum(source_statuses.values()) == len(selected) == 144,
                "V104_COHORT")
        return {
            **base,
            "schema": SCHEMA,
            "site_only_folder_count_disjoint": dict(sorted(site_only_folders.items())),
            "site_only_code_shape_disjoint": dict(sorted(site_only_shapes.items())),
            "neither_token_year_population_disjoint": dict(sorted(neither_shapes.items())),
            "unavailable_year_coverage_disjoint": dict(sorted(unavailable_shapes.items())),
            "additional_smb_calls_after_v103": 0,
            "additional_year_roots": 0,
            "additional_document_reads": 0,
            "exact_folder_reassignment": False,
            "site_only_is_identity_proof": False,
        }


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=CachedEvidenceProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(r"BLOCKED=V102_[A-Z0-9_]+", str(exc)):
            print(str(exc))
        else:
            print("BLOCKED=V104_METADATA_TRIAGE_FAILED")
        raise SystemExit(2)
