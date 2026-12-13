from __future__ import annotations

import json
import sys

import pytest
from pathlib import Path
from types import SimpleNamespace

from backend.app.domain import legacy_snapshot
from backend.app.domain.legacy_inspection_storage_anchor import (
    LegacyInspectionStorageAnchorSourceRow,
    SourceYear,
)
from tools import export_legacy_snapshot


def test_exporter_writes_snapshot_and_authoritative_taxonomy_artifact(monkeypatch, tmp_path: Path):
    workbook = tmp_path / "GPs.xlsb"
    snapshot_path = tmp_path / "snapshot.json"
    taxonomy_path = tmp_path / "taxonomy.json"
    anchor_path = tmp_path / "anchors.json"
    snapshot = {"db.ktra": [{"ID": "KT-1"}]}
    taxonomy = {
        "schema_version": "evaluation-scope-taxonomy/v1",
        "named_ranges": {"PVCN_GMP": {"gxp_type": "GMP", "rows": []}},
    }
    monkeypatch.setattr(export_legacy_snapshot, "read_core_sheet_rows", lambda path: snapshot)
    monkeypatch.setattr(export_legacy_snapshot, "read_evaluation_scope_taxonomy", lambda path: taxonomy)
    monkeypatch.setattr(
        export_legacy_snapshot,
        "read_legacy_inspection_storage_anchor_rows",
        lambda path: (
            [
                LegacyInspectionStorageAnchorSourceRow(
                    legacy_inspection_id=1,
                    source_sheet="db.ktra",
                    source_row=5,
                    registration_submission=SourceYear(raw="2024", year=2024, status="usable"),
                    inspection_date=SourceYear(raw="2024", year=2024, status="usable"),
                    source_hash="a" * 64,
                )
            ],
            "b" * 64,
        ),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "export_legacy_snapshot.py",
            "--workbook",
            str(workbook),
            "--snapshot-output",
            str(snapshot_path),
            "--taxonomy-output",
            str(taxonomy_path),
            "--inspection-storage-anchor-output",
            str(anchor_path),
        ],
    )

    assert export_legacy_snapshot.main() == 0
    assert json.loads(snapshot_path.read_text(encoding="utf-8")) == snapshot
    assert json.loads(taxonomy_path.read_text(encoding="utf-8")) == taxonomy
    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
    assert anchor["schema_version"] == "legacy-inspection-storage-anchor/v1"
    assert anchor["source_version"] == "b" * 64
    assert len(anchor["snapshot_sha256"]) == 64
    assert set(anchor["rows"][0]) == {
        "legacy_inspection_id", "source_sheet", "source_row", "registration_submission_raw",
        "registration_submission_year", "registration_submission_status", "inspection_date_raw",
        "inspection_year", "inspection_year_status", "source_hash", "source_version",
    }
    assert b"\r\n" not in anchor_path.read_bytes()


def test_named_range_reader_exports_real_required_ranges_without_fake_gdp(monkeypatch, tmp_path: Path):
    class FakeComError(Exception):
        pass

    class FakeRange:
        def __init__(self, row: int, value: tuple[tuple[str, ...], ...]):
            self.Worksheet = SimpleNamespace(Name="Phạm vi CN")
            self.Row = row
            self.Value = value

    class FakeNames:
        def __init__(self):
            self.values = {
                "PVCN_GMP": FakeRange(4, (("1", "GMP", "", "", "", "", "", ""),)),
                "PVCN_GLP": FakeRange(124, (("1", "GLP", "", "", "", "", "", ""),)),
                "PVCN_GSP": FakeRange(370, (("1", "GSP", "", "", "", "", "", ""),)),
            }

        def __call__(self, name: str):
            if name not in self.values:
                raise FakeComError(name)
            return SimpleNamespace(RefersToRange=self.values[name])

    class FakeWorkbook:
        def __init__(self):
            self.Names = FakeNames()

        def Close(self, save_changes: bool):
            assert save_changes is False

    workbook = FakeWorkbook()
    app = SimpleNamespace(Workbooks=SimpleNamespace(Open=lambda path: workbook), Quit=lambda: None)
    workbook_path = tmp_path / "GPs.xlsb"
    workbook_path.write_bytes(b"fixture workbook")
    monkeypatch.setitem(sys.modules, "pywintypes", SimpleNamespace(com_error=FakeComError))
    monkeypatch.setattr(legacy_snapshot, "_excel_app", lambda: app)

    artifact = legacy_snapshot.read_evaluation_scope_taxonomy(workbook_path)

    assert set(artifact["named_ranges"]) == {"PVCN_GMP", "PVCN_GLP", "PVCN_GSP"}
    assert artifact["taxonomy_availability"]["GDP"]["status"] == "unavailable"


def test_repeated_excel_headers_preserve_every_physical_column_without_guessing_gxp():
    headers = ["ID", "ID CC", "ID CC", "ID CC", "ID CC", "Mã số CC"]
    plan = legacy_snapshot._core_header_plan(headers)
    assert plan[1] == [{"header": "ID CC", "column_ordinals": [2, 3, 4, 5]}]
    result = legacy_snapshot._core_source_row(
        headers, ["400", "101", "", "303", "404", "DDK-400"], 91, plan=plan,
    )
    assert result == {
        "ID": "400",
        "ID CC [excel_column=2]": "101",
        "ID CC [excel_column=3]": "",
        "ID CC [excel_column=4]": "303",
        "ID CC [excel_column=5]": "404",
        "Mã số CC": "DDK-400",
        "__excel_row_number": "91",
        "__excel_duplicate_headers": '[{"header":"ID CC","column_ordinals":[2,3,4,5]}]',
    }
    assert "ID CC" not in result
    assert "linked_certificate_ids" not in result


def test_distinct_excel_headers_preserve_existing_v1_source_shape():
    headers = ["ID", "ID CC", "Mã số CC"]
    plan = legacy_snapshot._core_header_plan(headers)
    assert plan[1] == []
    assert legacy_snapshot._core_source_row(
        headers, ["400", "101", "DDK-400"], 91, plan=plan,
    ) == {
        "ID": "400", "ID CC": "101", "Mã số CC": "DDK-400",
        "__excel_row_number": "91",
    }


def test_repeated_source_header_with_blank_cells_does_not_drop_other_values():
    headers = ["ID", "ID CC", "ID CC", "ID CC", "ID CC"]
    value = legacy_snapshot._core_source_row(
        headers, ["400", "", "202", "", ""], 55
    )
    assert value["ID CC [excel_column=3]"] == "202"
    assert len([key for key in value if key.startswith("ID CC [excel_column=")]) == 4


def test_db_ktra_registration_submission_uses_physical_column_h_not_capa():
    headers = [""] * 22
    headers[0] = "ID"
    for col in (8, 19, 22):
        headers[col - 1] = "Ngày nộp"
    plan = legacy_snapshot._core_header_plan(headers, sheet_name="db.ktra")
    source = [""] * 22
    source[0], source[7], source[18], source[21] = "1455", "2025-09-03", "", ""
    result = legacy_snapshot._core_source_row(headers, source, 1461, plan=plan)
    assert result["Ngày nộp"] == "2025-09-03"
    assert result["Ngày nộp [excel_column=19]"] == ""
    assert result["Ngày nộp [excel_column=22]"] == ""
    assert result["__excel_row_number"] == "1461"
    assert "Ngày nộp" in result
    assert len([key for key in result if key.startswith("Ngày nộp")]) == 3
    assert len(plan[1]) == 1
    assert plan[1][0] == {"header": "Ngày nộp", "column_ordinals": [8, 19, 22]}


def test_db_ktra_capa_columns_cannot_overwrite_registration():
    headers = [""] * 22
    headers[0] = "ID"
    for col in (8, 19, 22):
        headers[col - 1] = "Ngày nộp"
    plan = legacy_snapshot._core_header_plan(headers, sheet_name="db.ktra")
    rows = [
        ("2025-09-03", "2025-10-01", "2025-11-01"),
        ("2025-09-03", "-", "-"),
        ("", "2025-10-01", ""),
        ("", "", "2025-11-01"),
    ]
    for a, b, c in rows:
        values = [""] * 22
        values[0], values[7], values[18], values[21] = "1", a, b, c
        result = legacy_snapshot._core_source_row(headers, values, 5, plan=plan)
        assert (result["Ngày nộp"], result["Ngày nộp [excel_column=19]"],
                result["Ngày nộp [excel_column=22]"]) == (a, b, c)


def test_db_ktra_header_drift_blocks_export_instead_of_guessing_owner():
    headers = [""] * 22
    headers[0] = "ID"
    for col in (8, 19, 21):
        headers[col - 1] = "Ngày nộp"
    with pytest.raises(ValueError, match="KTRA_SUBMISSION_HEADER_POSITION_DRIFT"):
        legacy_snapshot._core_header_plan(headers, sheet_name="db.ktra")


def test_unqualified_duplicate_headers_still_keep_physical_column_names():
    headers = ["ID", "Ngày nộp", "Ngày nộp"]
    plan = legacy_snapshot._core_header_plan(headers)
    result = legacy_snapshot._core_source_row(headers, ["1", "a", "b"], 5, plan=plan)
    assert "Ngày nộp" not in result
    assert result["Ngày nộp [excel_column=2]"] == "a"
    assert result["Ngày nộp [excel_column=3]"] == "b"


def test_db_ktra_registration_column_flows_to_importer_without_capa_override():
    from backend.app.domain.phase2_import import normalize_row
    headers = [""] * 22
    headers[0] = "ID"
    for col in (8, 19, 22):
        headers[col - 1] = "Ngày nộp"
    plan = legacy_snapshot._core_header_plan(headers, sheet_name="db.ktra")
    row = [""] * 22
    row[0], row[7], row[18], row[21] = "1455", "03-09-2025", "23-10-2025", ""
    extracted = legacy_snapshot._core_source_row(headers, row, 1461, plan=plan)
    imported = normalize_row(extracted)
    assert imported["submitted_at"] == "03-09-2025"
    assert imported["Ngày nộp [excel_column=19]"] == "23-10-2025"
    assert imported["Ngày nộp [excel_column=22]"] == ""



def test_v142_exporter_protects_frozen_snapshot_and_all_three_destinations(tmp_path):
    from tools.export_legacy_snapshot import validate_new_outputs, FROZEN_PATHS
    for frozen in FROZEN_PATHS:
        with pytest.raises(ValueError, match="LEGACY_EXPORT_FROZEN_SOURCE_PROTECTED"):
            validate_new_outputs(frozen, tmp_path / "anchor.json", tmp_path / "taxonomy.json")
    with pytest.raises(ValueError, match="LEGACY_EXPORT_OUTPUT_COLLISION"):
        validate_new_outputs(tmp_path / "same.json", tmp_path / "same.json")
    existing = tmp_path / "exists.json"
    existing.write_text("frozen", encoding="utf-8")
    with pytest.raises(ValueError, match="LEGACY_EXPORT_OUTPUT_MUST_BE_NEW"):
        validate_new_outputs(existing, tmp_path / "anchor.json", tmp_path / "taxonomy.json")
    assert existing.read_text() == "frozen"


def test_v142_new_snapshot_export_is_private_and_exclusive(tmp_path):
    from tools.export_legacy_snapshot import write_new_private
    target = tmp_path / "new.json"
    write_new_private(target, '{"safe":true}\n')
    assert target.read_text() == '{"safe":true}\n'
    assert target.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        write_new_private(target, '{"unsafe":true}\n')
    assert target.read_text() == '{"safe":true}\n'


@pytest.mark.parametrize("name,positions", [
    ("Ngày T. định", (20, 23)),
    ("Thẩm định HSĐK", (38, 46)),
    ("Cấp CC", (44, 53)),
    ("Cấp ĐĐK", (45, 54)),
])
def test_v142_business_headers_at_source_verified_positions(name, positions):
    headers = [""] * 55
    for col in (8, 19, 22):
        headers[col - 1] = "Ngày nộp"
    for col in positions:
        headers[col - 1] = name
    plan = legacy_snapshot._core_header_plan(headers, sheet_name="db.ktra")
    assert all(f"{name} [excel_column={col}]" in plan[0] for col in positions)
    headers[positions[-1] - 1] = ""
    headers[positions[-1]] = name
    with pytest.raises(ValueError, match="KTRA_BUSINESS_HEADER_POSITION_DRIFT"):
        legacy_snapshot._core_header_plan(headers, sheet_name="db.ktra")
