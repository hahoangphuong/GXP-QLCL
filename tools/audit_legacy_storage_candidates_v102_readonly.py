"""V102 bounded rehearsal/Synology metadata-only Case folder discovery.

Do NOT use StorageBindingLookupService: it persists storage bindings/logs.
No document opens, downloads, checksums, SQL writes or path output.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from backend.app.domain.phase2_import import parse_date
from backend.app.domain.inspection_periods import (
    InspectionPeriodSourceState, parse_legacy_inspection_periods,
)
from backend.app.storage.types import matches_inspection_identity
from tools.audit_legacy_business_facts_readonly import (
    classify_v93_scalar_mismatch, classify_v99_review_priority, source_cases,
)
from tools.audit_legacy_case_parity_readonly import (
    database_url_from_runtime_file, REHEARSAL_DB, REQUIRED_REVISION,
)

SCHEMA = "gxp-legacy-v102-bounded-storage-metadata/v1"
SNAPSHOT_SHA = "b3bde05963e4e4d14d5b244e7c62b0f810f1cbbe206750574def6a366bdf7296"
CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
EXT = {".pdf": "PDF", ".doc": "WORD", ".docx": "WORD", ".xls": "SHEET",
       ".xlsx": "SHEET", ".jpg": "IMAGE", ".jpeg": "IMAGE", ".png": "IMAGE"}


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError("BLOCKED=V102_" + reason)


def select_probe_cohort(source: dict[int, dict], owners: list[dict]) -> list[dict]:
    """Independent 1496-row read-only Case/Outcome/Decision/physical Site join."""
    require(len(source) == 1496, "SOURCE_COUNT")
    require(len(owners) == 1496, "OWNER_COUNT")
    seen = set()
    mismatch_counts = Counter()
    priorities = Counter()
    selected = []
    for owner in owners:
        ident = owner.get("legacy_id")
        require(type(ident) is int and ident in source and ident not in seen,
                "CASE_IDENTITY")
        seen.add(ident)
        n_segments = owner.get("segment_count")
        require(type(n_segments) is int and n_segments == 0, "SEGMENT_BASELINE")
        # V92 gates on the persisted inspection_outcome owner FK. Do not
        # silently classify a missing SQL projection as a real missing owner.
        require("outcome_id" in owner, "OUTCOME_PROJECTION")
        mismatch = classify_v93_scalar_mismatch(
            source[ident].get("inspected_at"), owner, []
        )
        if mismatch is None:
            continue
        mismatch_counts[mismatch] += 1
        priority = classify_v99_review_priority(mismatch, owner)
        priorities[priority] += 1
        if priority not in ("P1_NO_RECORDED_DECISION",
                            "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"):
            continue
        site = owner.get("site_legacy_id")
        code = owner.get("legacy_inspection_code")
        visit = parse_legacy_inspection_periods(source[ident].get("inspected_at"))
        require(visit.state == InspectionPeriodSourceState.KNOWN
                and len(visit.segments) == 1, "SELECTED_VISIT")
        # Year anchors are source-derived, NEVER inferred from an imported
        # inspected_on or minutes date. Check both source registration and visit
        # years, rather than silently assuming a single folder year.
        years = {visit.segments[0].started_on.year,
                 visit.segments[0].ended_on.year}
        submitted = parse_date(source[ident].get("submitted_at", ""))
        if submitted:
            years.add(submitted.year)
        valid_identity = (type(site) is int and site > 0
                          and isinstance(code, str) and bool(CODE.fullmatch(code.strip()))
                          and len(years) <= 3 and all(1900 <= y <= 2100 for y in years))
        selected.append({
            "priority": priority,
            "site": site if valid_identity else None,
            "code": code.strip() if valid_identity else None,
            "years": tuple(sorted(years)) if valid_identity else (),
        })
    require(len(seen) == 1496, "CASE_COMPLETENESS")
    require(mismatch_counts == {
        "START_EQUALS_SOURCE_END_REVIEW": 772,
        "START_ONLY_OFFSET_1_TO_7_DAYS_PROTECT": 41,
        "START_ONLY_OFFSET_8_TO_31_DAYS_PROTECT": 53,
        "START_ONLY_OFFSET_32_TO_366_DAYS_PROTECT": 24,
        "START_ONLY_OFFSET_OVER_366_DAYS_PROTECT": 2,
    }, "V93_BASELINE")
    require(priorities == {
        "P1_NO_RECORDED_DECISION": 38,
        "P2_OTHER_SCALAR_OFFSET_WITH_DECISION": 106,
        "P3_END_AS_START_WITH_DECISION": 748,
    }, "V99_BASELINE")
    require(len(selected) == 144, "PRIORITY_SCOPE")
    return selected


class BoundedProbe:
    """Injected metadata listing callbacks are independently unit-testable."""

    def __init__(self, list_year, list_children, *, max_years=40,
                 max_year_entries=3000, max_direct_children=120):
        require(type(max_years) is int and 1 <= max_years <= 40, "YEAR_BUDGET")
        require(type(max_year_entries) is int and 1 <= max_year_entries <= 3000,
                "YEAR_ENTRY_BUDGET")
        require(type(max_direct_children) is int and 1 <= max_direct_children <= 120,
                "CHILD_BUDGET")
        self.list_year = list_year
        self.list_children = list_children
        self.max_years = max_years
        self.max_year_entries = max_year_entries
        self.max_direct_children = max_direct_children
        self.cache: dict[int, tuple[tuple[str, bool], ...] | None] = {}
        self.year_entry_sum = 0
        self.child_entry_sum = 0

    def _year(self, year: int):
        if year not in self.cache:
            require(len(self.cache) < self.max_years, "YEAR_ROOT_LIMIT")
            try:
                names = []
                for name, is_dir in self.list_year(year):
                    require(len(names) < self.max_year_entries, "YEAR_ENTRIES_LIMIT")
                    require(isinstance(name, str) and type(is_dir) is bool,
                            "YEAR_ENTRY_SHAPE")
                    names.append((name, is_dir))
                self.cache[year] = tuple(names)
                self.year_entry_sum += len(names)
            except (PermissionError, ConnectionError, TimeoutError, OSError):
                self.cache[year] = None
        return self.cache[year]

    def probe(self, selected: list[dict]) -> dict:
        require(len(selected) == 144, "SELECTED_COUNT")
        summary = Counter()
        cross = Counter()
        kinds = Counter()
        used_folders = set()
        for item in selected:
            priority = item["priority"]
            require(priority in {"P1_NO_RECORDED_DECISION",
                                 "P2_OTHER_SCALAR_OFFSET_WITH_DECISION"},
                    "PRIORITY_INPUT")
            if not item["years"]:
                status = "INSUFFICIENT_SOURCE_IDENTITY"
            else:
                found = set()
                unavailable = False
                for year in item["years"]:
                    entries = self._year(year)
                    if entries is None:
                        unavailable = True
                        continue
                    for name, is_dir in entries:
                        if is_dir and matches_inspection_identity(
                            name, site_legacy_id=item["site"],
                            inspection_legacy_code=item["code"],
                        ):
                            found.add((year, name))
                if unavailable:
                    status = "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE"
                elif len(found) > 1:
                    status = "MULTIPLE_EXACT_IDENTITY_FOLDERS_REVIEW"
                elif not found:
                    status = "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF"
                else:
                    year, folder_name = next(iter(found))
                    key = (year, folder_name)
                    # Never rescan the same folder or count its children twice.
                    if key not in used_folders:
                        used_folders.add(key)
                        try:
                            count = 0
                            file_kinds = Counter()
                            for file_name, is_dir in self.list_children(year, folder_name):
                                require(count < self.max_direct_children, "CHILD_ENTRIES_LIMIT")
                                require(isinstance(file_name, str) and type(is_dir) is bool,
                                        "CHILD_ENTRY_SHAPE")
                                count += 1
                                if is_dir:
                                    file_kinds["DIRECT_CHILD_DIR"] += 1
                                else:
                                    suffix = Path(file_name).suffix.lower()
                                    file_kinds[EXT.get(suffix, "OTHER_FILE")] += 1
                            self.child_entry_sum += count
                            kinds.update(file_kinds)
                            status = "ONE_FOLDER_DIRECT_METADATA_OBSERVED"
                        except (PermissionError, ConnectionError, TimeoutError, OSError):
                            status = "FOLDER_CHILD_METADATA_UNAVAILABLE"
                    else:
                        status = "ONE_FOLDER_ALREADY_INSPECTED_SAME_IDENTITY"
            summary[status] += 1
            cross[priority + "__" + status] += 1
        require(sum(summary.values()) == sum(cross.values()) == 144,
                "SUMMARY_PARTITION")
        for status, count in summary.items():
            require(sum(v for k, v in cross.items()
                        if k.endswith("__" + status)) == count, "STATUS_MARGINAL")
        require(sum(v for k, v in cross.items()
                    if k.startswith("P1_NO_RECORDED_DECISION__")) == 38,
                "P1_MARGINAL")
        require(sum(v for k, v in cross.items()
                    if k.startswith("P2_OTHER_SCALAR_OFFSET_WITH_DECISION__")) == 106,
                "P2_MARGINAL")
        return {
            "schema": SCHEMA,
            "source_cases": 1496,
            "scoped_cases": 144,
            "p3_not_probed": 748,
            "storage_adapter": "synology_smb_direct_metadata_only",
            "status_disjoint": dict(sorted(summary.items())),
            "priority_status_cross_disjoint": dict(sorted(cross.items())),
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
        }


def _runtime_storage_env(path: str) -> dict[str, str]:
    """Parse with the shared dotenv contract; never invoke shell or expose values."""
    from tools.env_utils import parse_env_file

    allowed = {"STORAGE_CLASS", "STORAGE_INSPECTION_ROOT", "SMB_USERNAME",
               "SMB_PASSWORD", "SMB_PORT", "SMB_ENCRYPT",
               "SMB_CONNECTION_TIMEOUT_SECONDS", "SMB_AUTH_PROTOCOL"}
    try:
        # Canonical parser uses ast.literal_eval for quoted values, not shlex
        # and not the V102 ad-hoc opening/closing-quote removal.
        # Reject dangling quotes in storage fields before the canonical parser:
        # parse_env_file deliberately treats unmatched quotes as raw strings.
        raw_config = Path(path).read_text(encoding="utf-8")
        for raw_line in raw_config.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, raw_value = line.split("=", 1)
            if key.strip() not in allowed:
                continue
            value = raw_value.strip()
            if key.strip() == "SMB_PASSWORD":
                # Runtime parser contract: an unmatched leading quote is a
                # literal character of an unquoted password, not shell syntax.
                # Do NOT strip it, transform it or attempt shell evaluation.
                # A genuinely balanced quote is parsed by parse_env_file.
                continue
            if value.startswith(("'", '"')):
                require(len(value) >= 2 and value[-1] == value[0],
                        "RUNTIME_ENV_QUOTING")
        source = parse_env_file(Path(path))
    except FileNotFoundError:
        require(False, "RUNTIME_ENV_MISSING")
    except PermissionError:
        require(False, "RUNTIME_ENV_PERMISSION")
    except UnicodeError:
        require(False, "RUNTIME_ENV_ENCODING")
    except OSError:
        require(False, "RUNTIME_ENV_UNAVAILABLE")
    except ValueError as exc:
        # Keep only our own vetted diagnostic codes. The canonical parser's
        # exception text can contain credentials and must never be surfaced.
        if str(exc).startswith("BLOCKED=V102_RUNTIME_ENV_QUOTING"):
            raise
        require(False, "RUNTIME_ENV_QUOTING_OR_SHAPE")
    config = {key: value for key, value in source.items() if key in allowed}
    for value in config.values():
        require(isinstance(value, str) and not any(c in value for c in ("\x00", "\n", "\r")),
                "RUNTIME_ENV_SHAPE")
    require(config.get("STORAGE_CLASS") == "synology_smb",
            "UNSUPPORTED_STORAGE_ADAPTER")
    require(bool(config.get("STORAGE_INSPECTION_ROOT")), "INSPECTION_ROOT_MISSING")
    # A direct SMB probe needs a UNC path, not a local path or URL.
    root = config["STORAGE_INSPECTION_ROOT"]
    # Match SmbStorageService._normalize_root/_server_from_root.
    # The production adapter does not reject '/' inside a UNC subfolder.
    # V102 previously imposed that stricter, unsupported restriction.
    parts = [part for part in root.lstrip("\\").split("\\") if part]
    require(root.startswith("\\\\") and len(parts) >= 2,
            "INSPECTION_ROOT_NOT_UNC")
    # Validate the configured port without changing it. Distinguish its
    # failures from a connection-timeout policy mismatch.
    port = config.get("SMB_PORT", "445")
    require(bool(port) and port.isascii() and port.isdecimal() and
            len(port) <= 5 and 1 <= int(port) <= 65535,
            "SMB_PORT_INVALID")
    configured_timeout = config.get("SMB_CONNECTION_TIMEOUT_SECONDS", "60")
    require(bool(configured_timeout) and configured_timeout.isascii()
            and configured_timeout.isdecimal()
            and len(configured_timeout) <= 6
            and 1 <= int(configured_timeout) <= 86400,
            "SMB_TIMEOUT_INVALID")
    # An operational timeout of 60s is allowed by the production adapter,
    # but cannot dictate the bounded read-only audit's latency budget.
    # Only the ephemeral in-memory config is lowered, never runtime.env.
    config["SMB_CONNECTION_TIMEOUT_SECONDS"] = str(min(int(configured_timeout), 8))
    return config


def main(*, probe_cls=BoundedProbe) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--runtime-env", default="/etc/gxp/runtime.env")
    args = parser.parse_args()
    require(args.snapshot.name == "legacy_snapshot.json"
            and args.snapshot.parent.name == "phase3c", "SNAPSHOT_PATH")
    require(args.snapshot_sha256 == SNAPSHOT_SHA, "SNAPSHOT_EXPECTED_HASH")
    raw = args.snapshot.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == SNAPSHOT_SHA, "SNAPSHOT_HASH")
    source = source_cases(json.loads(raw))
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool
    from backend.app.storage.factory import create_storage_service_from_env
    from backend.app.storage.smb import SmbStorageService, smbclient, smbpath
    env = _runtime_storage_env(args.runtime_env)
    engine = create_engine(database_url_from_runtime_file(args.runtime_env),
                           poolclass=NullPool, connect_args={"connect_timeout": 8})
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            conn.exec_driver_sql("SET LOCAL statement_timeout='30000ms'")
            require(conn.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on",
                    "DATABASE_NOT_READONLY")
            require(conn.exec_driver_sql("SELECT current_database()").scalar_one()
                    == REHEARSAL_DB, "DATABASE_TARGET")
            require(conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                    == REQUIRED_REVISION, "DATABASE_REVISION")
            owners = [dict(row) for row in conn.execute(text("""
                SELECT c.legacy_inspection_id AS legacy_id,
                       c.legacy_inspection_code, s.legacy_site_id AS site_legacy_id,
                       o.id AS outcome_id,
                       o.inspected_on, o.inspected_to_on, o.inspection_period_state,
                       (SELECT count(*)::integer FROM inspection_period_segment ps
                        WHERE ps.inspection_outcome_id=o.id) AS segment_count,
                       (SELECT count(*)::integer
                        FROM inspection_plan p JOIN inspection_decision d
                        ON d.inspection_plan_id=p.id WHERE p.case_id=c.id
                       ) AS recorded_decision_count
                FROM "case" c JOIN site s ON s.id=c.site_id
                LEFT JOIN inspection_outcome o ON o.case_id=c.id
                WHERE c.legacy_inspection_id IS NOT NULL
                ORDER BY c.legacy_inspection_id LIMIT 20001
            """)).mappings()]
            selected = select_probe_cohort(source, owners)
            # Only V107 opts into one additional *read-only*, bounded
            # decision-relation metadata projection inside this same
            # verified repeatable-read rehearsal transaction. Never
            # retrieve document content, filenames or storage bindings.
            decision_rows = None
            if callable(getattr(probe_cls, "set_readonly_decisions", None)):
                decision_rows = [dict(row) for row in conn.execute(text("""
                    SELECT c.legacy_inspection_id AS legacy_id,
                           d.id::text AS decision_id,
                           d.related_decision_id::text AS related_decision_id,
                           d.relation_type,
                           d.reference
                    FROM inspection_decision d
                    JOIN inspection_plan p ON p.id=d.inspection_plan_id
                    JOIN "case" c ON c.id=p.case_id
                    WHERE c.legacy_inspection_id IS NOT NULL
                    ORDER BY c.legacy_inspection_id, d.ordinal, d.id
                    LIMIT 20001
                """)).mappings()]
                require(len(decision_rows) < 20001, "DECISION_QUERY_LIMIT")
            conn.rollback()
    finally:
        engine.dispose()
    require(smbclient is not None and smbpath is not None, "SMB_DEPENDENCY")
    storage = create_storage_service_from_env(env)
    require(isinstance(storage, SmbStorageService), "SMB_ADAPTER_REQUIRED")
    root = storage.inspection_root

    def list_year(year):
        path = storage._join_root(root, str(year))
        if not smbpath.exists(path) or not smbpath.isdir(path):
            raise FileNotFoundError("Year root unavailable")
        for entry in smbclient.scandir(path):
            yield entry.name, bool(entry.is_dir())

    def list_children(year, folder_name):
        # Never accept a user-provided path or arbitrary folder: only a
        # candidate just enumerated in the approved source-year root.
        rel = str(year) + "/" + folder_name
        target = storage._join_root(root, rel)
        for entry in smbclient.scandir(target):
            yield entry.name, bool(entry.is_dir())

    probe = probe_cls(list_year, list_children)
    # V105 can compare folder-name code tokens with the already selected
    # read-only 1,496-row Case owner projection, without a second SQL query.
    # V102/V103/V104 probes are unchanged.
    owner_hook = getattr(probe, "set_readonly_owners", None)
    if owner_hook is not None:
        require(callable(owner_hook), "OWNER_HOOK_SHAPE")
        owner_hook(owners)
    source_hook = getattr(probe, "set_readonly_source", None)
    if source_hook is not None:
        require(callable(source_hook), "SOURCE_HOOK_SHAPE")
        # The exact same pinned db.ktra snapshot already loaded for V93.
        source_hook(source)
    decision_hook = getattr(probe, "set_readonly_decisions", None)
    if decision_hook is not None:
        require(callable(decision_hook) and decision_rows is not None,
                "DECISION_HOOK_SHAPE")
        decision_hook(decision_rows)
    report = probe.probe(selected)
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("BLOCKED=V102_"):
            print(str(exc))
        else:
            print("BLOCKED=V102_READONLY_PROBE_FAILED")
        raise SystemExit(2)
