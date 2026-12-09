"""V103 bounded metadata-only root-cause triage for V102's 144 P1/P2 Cases.

Reuses V102's frozen snapshot, V93/V99 historical gates, read-only SQL,
SMB config, and source-year restrictions. No content reads, new year search,
arbitrary folder traversal, file checksum, path/ID exports or writes.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re

from backend.app.storage.types import matches_inspection_identity
from tools import audit_legacy_storage_candidates_v102_readonly as v102


SCHEMA = "gxp-legacy-v103-bounded-metadata-triage/v1"
SLOT = re.compile(r"^([1-9]|10)\.", re.ASCII)
EXPECTED_V102 = {
    "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
    "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
    "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
}


class DiagnosticProbe(v102.BoundedProbe):
    """All evidence comes from the same bounded source-year scans as V102."""

    def probe(self, selected: list[dict]) -> dict:
        v102.require(len(selected) == 144, "SELECTED_COUNT")
        statuses = Counter()
        cross = Counter()
        missing = Counter()
        inaccessible = Counter()
        document_shapes = Counter()
        numeric_slot_presence = Counter()
        kinds = Counter()
        used_folders = set()
        folder_visits = 0

        for item in selected:
            priority = item["priority"]
            v102.require(priority in {
                "P1_NO_RECORDED_DECISION",
                "P2_OTHER_SCALAR_OFFSET_WITH_DECISION",
            }, "PRIORITY_INPUT")
            years = item["years"]
            if not years:
                status = "INSUFFICIENT_SOURCE_IDENTITY"
            else:
                found = set()
                unavailable_years = 0
                site_only_seen = False
                code_only_seen = False
                both_not_directory_seen = False
                for year in years:
                    entries = self._year(year)
                    if entries is None:
                        unavailable_years += 1
                        continue
                    site_token = f"(ID-{item['site']})".lower()
                    code_token = f"({item['code']})".lower()
                    for name, is_dir in entries:
                        lower = name.lower()
                        has_site = site_token in lower
                        has_code = code_token in lower
                        if is_dir:
                            if matches_inspection_identity(
                                name,
                                site_legacy_id=item["site"],
                                inspection_legacy_code=item["code"],
                            ):
                                found.add((year, name))
                            elif has_site:
                                site_only_seen = True
                            elif has_code:
                                code_only_seen = True
                        elif has_site and has_code:
                            both_not_directory_seen = True

                if unavailable_years:
                    status = "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE"
                    inaccessible["CANDIDATE_WITH_UNAVAILABLE_YEAR_ROOT"] += 1
                    inaccessible["UNAVAILABLE_YEAR_REFERENCES"] += unavailable_years
                    if found:
                        inaccessible["MATCH_OBSERVED_BUT_YEAR_INCOMPLETE"] += 1
                elif len(found) > 1:
                    status = "MULTIPLE_EXACT_IDENTITY_FOLDERS_REVIEW"
                elif not found:
                    status = "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF"
                    if site_only_seen and code_only_seen:
                        missing["TOKENS_IN_SEPARATE_FOLDERS_OR_ENTRIES"] += 1
                    elif site_only_seen:
                        missing["SITE_TOKEN_ONLY_FOLDER"] += 1
                    elif code_only_seen:
                        missing["INSPECTION_CODE_ONLY_FOLDER"] += 1
                    elif both_not_directory_seen:
                        missing["BOTH_TOKENS_IN_NON_DIRECTORY_ENTRY"] += 1
                    else:
                        missing["NEITHER_TOKEN_IN_CHECKED_YEAR_FOLDERS"] += 1
                else:
                    year, folder_name = next(iter(found))
                    key = (year, folder_name)
                    if key in used_folders:
                        status = "ONE_FOLDER_ALREADY_INSPECTED_SAME_IDENTITY"
                    else:
                        used_folders.add(key)
                        folder_visits += 1
                        child_count = 0
                        file_kinds = Counter()
                        slots = set()
                        try:
                            for name, is_dir in self.list_children(year, folder_name):
                                v102.require(child_count < self.max_direct_children,
                                             "CHILD_ENTRIES_LIMIT")
                                v102.require(isinstance(name, str) and type(is_dir) is bool,
                                             "CHILD_ENTRY_SHAPE")
                                child_count += 1
                                if is_dir:
                                    file_kinds["DIRECT_CHILD_DIR"] += 1
                                else:
                                    file_kinds[v102.EXT.get(Path(name).suffix.lower(),
                                                            "OTHER_FILE")] += 1
                                    match = SLOT.match(name)
                                    if match:
                                        slots.add(match.group(1))
                            self.child_entry_sum += child_count
                            kinds.update(file_kinds)
                            has_word = file_kinds["WORD"] > 0
                            has_pdf = file_kinds["PDF"] > 0
                            if has_word and has_pdf:
                                document_shapes["WORD_AND_PDF_DIRECT"] += 1
                            elif has_word:
                                document_shapes["WORD_ONLY_DIRECT"] += 1
                            elif has_pdf:
                                document_shapes["PDF_ONLY_DIRECT"] += 1
                            else:
                                document_shapes["NO_DIRECT_WORD_OR_PDF"] += 1
                            if file_kinds["DIRECT_CHILD_DIR"]:
                                document_shapes["HAS_NESTED_FOLDER_UNINSPECTED"] += 1
                            if not child_count:
                                document_shapes["EMPTY_DIRECT_LISTING"] += 1
                            for slot in slots:
                                numeric_slot_presence["PREFIX_" + slot] += 1
                            status = "ONE_FOLDER_DIRECT_METADATA_OBSERVED"
                        except (PermissionError, ConnectionError, TimeoutError, OSError):
                            status = "FOLDER_CHILD_METADATA_UNAVAILABLE"
            statuses[status] += 1
            cross[priority + "__" + status] += 1

        v102.require(sum(statuses.values()) == sum(cross.values()) == 144,
                     "SUMMARY_PARTITION")
        v102.require(sum(v for k, v in cross.items()
                        if k.startswith("P1_NO_RECORDED_DECISION__")) == 38,
                     "P1_MARGINAL")
        v102.require(sum(v for k, v in cross.items()
                        if k.startswith("P2_OTHER_SCALAR_OFFSET_WITH_DECISION__")) == 106,
                     "P2_MARGINAL")
        v102.require(dict(statuses) == EXPECTED_V102, "V102_REPLAY_DRIFT")
        v102.require(sum(missing.values()) == 29, "MISSING_DISJOINT")
        v102.require(sum(v for k, v in document_shapes.items()
                        if k in {"WORD_AND_PDF_DIRECT", "WORD_ONLY_DIRECT",
                                 "PDF_ONLY_DIRECT", "NO_DIRECT_WORD_OR_PDF"}) == 112,
                     "DOCUMENT_SHAPE_PARTITION")
        v102.require(folder_visits == 112, "FOLDER_VISIT_BASELINE")
        v102.require(all(0 <= v <= 112 for v in numeric_slot_presence.values()),
                     "SLOT_COUNTS")
        return {
            "schema": SCHEMA,
            "source_cases": 1496,
            "scoped_cases": 144,
            "p3_not_probed": 748,
            "status_disjoint": dict(sorted(statuses.items())),
            "priority_status_cross_disjoint": dict(sorted(cross.items())),
            "not_found_reason_disjoint": dict(sorted(missing.items())),
            "unavailable_year_evidence": dict(sorted(inaccessible.items())),
            "matched_folder_document_shapes": dict(sorted(document_shapes.items())),
            "filename_numeric_prefix_folder_presence": dict(sorted(numeric_slot_presence.items())),
            "direct_child_types_aggregate": dict(sorted(kinds.items())),
            "distinct_year_roots_attempted": len(self.cache),
            "year_entries_enumerated": self.year_entry_sum,
            "direct_child_entries_enumerated": self.child_entry_sum,
            "folder_paths_exported": 0,
            "case_ids_exported": 0,
            "file_names_exported": 0,
            "document_binaries_opened": False,
            "document_signatures_verified": False,
            "not_found_proves_absence": False,
            "storage_bindings_written": 0,
            "database_writes": 0,
            "migration_authorized": False,
            "year_search_expanded_beyond_source": False,
            "nested_directories_opened": False,
            "numeric_prefix_is_document_authentication": False,
        }


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=DiagnosticProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(r"BLOCKED=V102_[A-Z0-9_]+", str(exc)):
            print(str(exc))
        else:
            print("BLOCKED=V103_READONLY_TRIAGE_FAILED")
        raise SystemExit(2)
