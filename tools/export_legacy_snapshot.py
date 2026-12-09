from __future__ import annotations

from pathlib import Path
import argparse
from hashlib import sha256
import json
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.domain.legacy_inspection_storage_anchor import (
    projection_artifact_payload,
    read_legacy_inspection_storage_anchor_rows,
)
from backend.app.domain.legacy_snapshot import read_core_sheet_rows, read_evaluation_scope_taxonomy

NEW_OUTPUT_DIR = ROOT / ".local-audit"

# Preserve the entire frozen source lineage; never overwrite a committed V1
# or taxonomy artifact even when a caller explicitly passes its old path.
FROZEN_PATHS = {
    ROOT / "artifacts" / "phase3c" / "legacy_snapshot.json",
    ROOT / "artifacts" / "phase3c" / "legacy_inspection_storage_anchor.json",
    ROOT / "artifacts" / "legacy_snapshot" / "evaluation_scope_taxonomy.json",
}


def validate_new_outputs(*outputs: Path) -> None:
    resolved = [path.resolve() for path in outputs]
    if len(set(resolved)) != len(resolved):
        raise ValueError("BLOCKED=LEGACY_EXPORT_OUTPUT_COLLISION")
    if any(path in {item.resolve() for item in FROZEN_PATHS} for path in resolved):
        raise ValueError("BLOCKED=LEGACY_EXPORT_FROZEN_SOURCE_PROTECTED")
    if any(path.exists() or path.is_symlink() for path in outputs):
        raise ValueError("BLOCKED=LEGACY_EXPORT_OUTPUT_MUST_BE_NEW")


def write_new_private(path: Path, content: str) -> None:
    # O_EXCL prevents clobber and creates a private file regardless of umask.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
        out.write(content)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export legacy snapshot and authoritative evaluation-scope taxonomy on Windows.")
    parser.add_argument("--workbook", type=Path, default=next((ROOT / "legacy").glob("*.xlsb"), None))
    parser.add_argument("--snapshot-output", type=Path, default=NEW_OUTPUT_DIR / "legacy_core_snapshot_corrected_v2.json")
    parser.add_argument(
        "--inspection-storage-anchor-output",
        type=Path,
        default=NEW_OUTPUT_DIR / "legacy_inspection_storage_anchor_corrected_v2.json",
    )
    parser.add_argument("--taxonomy-output", type=Path, default=NEW_OUTPUT_DIR / "evaluation_scope_taxonomy_corrected_v2.json")
    args = parser.parse_args()
    if args.workbook is None:
        raise RuntimeError("No legacy .xlsb workbook was found; pass --workbook explicitly.")
    out_path = args.snapshot_output
    anchor_path = args.inspection_storage_anchor_output
    taxonomy_path = args.taxonomy_output
    validate_new_outputs(out_path, anchor_path, taxonomy_path)
    snapshot = read_core_sheet_rows(args.workbook)
    snapshot_content = json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n"
    snapshot_sha = sha256(snapshot_content.encode("utf-8")).hexdigest()
    anchor_rows, anchor_source_version = read_legacy_inspection_storage_anchor_rows(args.workbook)
    anchor_content = json.dumps(
        projection_artifact_payload(
            anchor_rows,
            source_version=anchor_source_version,
            snapshot_sha256=snapshot_sha,
        ),
        ensure_ascii=False, indent=2, sort_keys=True,
    ) + "\n"
    taxonomy = read_evaluation_scope_taxonomy(args.workbook)
    taxonomy_content = json.dumps(taxonomy, ensure_ascii=False, indent=2) + "\n"
    # All readers and serializations complete before the first output write.
    for path in (out_path, anchor_path, taxonomy_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    validate_new_outputs(out_path, anchor_path, taxonomy_path)
    write_new_private(out_path, snapshot_content)
    write_new_private(anchor_path, anchor_content)
    write_new_private(taxonomy_path, taxonomy_content)
    print(f"Wrote raw legacy snapshot to {out_path}")
    print(f"Wrote inspection storage anchor projection to {anchor_path} (source_version={anchor_source_version}, count={len(anchor_rows)})")
    print(f"Wrote evaluation-scope taxonomy to {taxonomy_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
