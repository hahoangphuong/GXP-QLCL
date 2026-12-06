"""Batch XXXI: private reviewer worksheet is source-bound and never auto-approved."""
import copy
import json
import stat

import pytest

from tools import render_inspection_period_review_batch as printer
from tools import manage_inspection_period_review_batch as batch
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture(monkeypatch):
    cases = [{
        "legacy_inspection_id": i,
        "case_id": f"case-{i}", "outcome_id": f"outcome-{i}",
        "source_visit": {"ordinal": 1, "started_on": "2011-10-20",
                         "ended_on": "2011-10-21"},
        "observed_scalar_start": "2011-10-30",
        "observed_scalar_end": None,
        "bbkt_reference_parsed": "2011-10-30",
        "review_group": "OTHER_START",
        "required_business_evidence": ["Minutes", "Decision"],
        "migration_decision": "DO_NOT_MIGRATE",
        "auto_resolved": False,
        "review_state": "UNREVIEWED",
        "reviewer_decision": None, "reviewer_evidence_reference": None,
    } for i in range(1, 6)]
    packet = {
        "schema_version": "gxp-inspection-period-private-scalar-decision-packets/v1",
        "conflict_count": 5,
        "cases": cases,
        "migration_authorized": False,
    }
    register = {
        "schema_version": "gxp-inspection-period-private-human-adjudications/v1",
        "source_private_packets_sha256": _hash(packet),
        "entries": [],
    }
    summary = {
        "schema_version": "gxp-inspection-period-scalar-review-summary/v1",
        "private_packets_sha256": _hash(packet),
    }
    monkeypatch.setattr(batch, "PINNED_CONFLICT_COUNT", 5)
    monkeypatch.setattr(batch, "PINNED_PRIVATE_PACKETS_SHA256", _hash(packet))
    return packet, summary, register


def test_reader_renders_only_evidence_not_conclusions(monkeypatch):
    packet, summary, register = fixture(monkeypatch)
    original = copy.deepcopy((packet, register))
    prepared = batch.build_batch(packet, register, "OTHER_START", 3)
    chosen = printer.verify_prepared(prepared, packet, register)
    sheet = printer.render_markdown(prepared, chosen)
    assert (packet,register) == original
    assert "20/10/2011" in sheet and "21/10/2011" in sheet
    assert "30/10/2011" in sheet
    assert "case-1" in sheet and "outcome-1" in sheet
    assert "case-4" not in sheet
    assert "CHƯA CÓ KẾT LUẬN" in sheet
    assert "Không cập nhật dữ liệu hệ thống" in sheet
    assert "Ngày nguồn" in sheet
    assert len(chosen) == 3
    assert "approval_state" not in sheet


def test_second_page_printing_uses_exact_v2_selection(monkeypatch):
    packet,summary,register = fixture(monkeypatch)
    second = batch.build_batch(packet,register,"OTHER_START",2,offset=2)
    chosen = printer.verify_prepared(second,packet,register)
    assert [c["legacy_inspection_id"] for c in chosen] == [3,4]
    sheet = printer.render_markdown(second,chosen)
    assert "case-3" in sheet and "case-4" in sheet
    assert "case-1" not in sheet


@pytest.mark.parametrize("tamper,gate", [
    ("decision", "PRINT_NO_AUTO_ADJUDICATION"),
    ("flag", "PRINT_NO_AUTO_ADJUDICATION"),
    ("case", "PRINT_STALE_OR_TAMPERED_BATCH"),
    ("sha", "PRINT_STALE_OR_TAMPERED_BATCH"),
    ("extra", "PRINT_BATCH_FIELDS"),
    ("count", "PRINT_STALE_OR_TAMPERED_BATCH"),
])
def test_printing_cannot_accept_altered_batch(monkeypatch,tamper,gate):
    packet,summary,register = fixture(monkeypatch)
    prepared = batch.build_batch(packet,register,"OTHER_START",2)
    if tamper == "decision":
        prepared["completed_entries"] = [{"legacy_inspection_id": 1}]
    elif tamper == "flag":
        prepared["migration_authorized"] = True
    elif tamper == "case":
        prepared["review_candidates"][0]["case_id"] = "spoofed"
    elif tamper == "sha":
        prepared["base_register_sha256"] = "a"*64
    elif tamper == "extra":
        prepared["secret_key"] = "secret"
    elif tamper == "count":
        prepared["selected_count"] = 10
    with pytest.raises(DossierIntegrityError,match=gate):
        printer.verify_prepared(prepared,packet,register)


def test_printable_worksheet_is_private_utf8_and_nonoverwriting(tmp_path,monkeypatch):
    packet,summary,register = fixture(monkeypatch)
    prepared = batch.build_batch(packet,register,"OTHER_START",3)
    tmp_path.chmod(0o700)
    paths = [tmp_path/name for name in ("packet.json","summary.json",
                                      "register.json","batch.json")]
    for path,obj in zip(paths,(packet,summary,register,prepared)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    monkeypatch.setattr(printer,"run",lambda *args: {})
    out = tmp_path/"review-sheet.md"
    receipt = printer.render_files(*paths,out)
    assert receipt["selected_count"] == 3
    assert receipt["migration_authorized"] is False
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert out.read_text().startswith("# PHIẾU RÀ SOÁT")
    assert out.read_bytes().startswith("# PHIẾU".encode("utf-8"))
    with pytest.raises(DossierIntegrityError,match="PRINT_OUTPUT"):
        printer.render_files(*paths,out)


def test_v2_offset_and_stale_register_produce_no_private_file(tmp_path,monkeypatch):
    packet,summary,register = fixture(monkeypatch)
    prepared = batch.build_batch(packet,register,"OTHER_START",2,offset=2)
    tmp_path.chmod(0o700)
    paths=[tmp_path/name for name in ("packet.json","summary.json","register.json","batch.json")]
    for path,obj in zip(paths,(packet,summary,register,prepared)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    monkeypatch.setattr(printer,"run",lambda *args: {})
    register["entries"].append({"legacy_inspection_id": 1})
    paths[2].write_text(json.dumps(register))
    out=tmp_path/"stale.md"
    with pytest.raises(DossierIntegrityError,match="PRINT_STALE_OR_TAMPERED_BATCH"):
        printer.render_files(*paths,out)
    assert not out.exists()


def test_cli_does_not_expose_private_errors(monkeypatch,capsys):
    import sys
    monkeypatch.setattr(printer,"render_files",
        lambda *a: (_ for _ in ()).throw(RuntimeError("PRIVATE_CASE_123")))
    monkeypatch.setattr(sys,"argv",[
        "print","--private-packets","p","--packet-summary","s",
        "--human-decisions","r","--review-batch","b","--output","o"])
    with pytest.raises(SystemExit) as stop:
        printer.main()
    assert stop.value.code==2
    assert "PRIVATE_CASE_123" not in capsys.readouterr().err


def test_untrusted_markdown_characters_are_escaped():
    assert "\\<" in printer._safe("<script>")
    assert "\\#" in printer._safe("# heading")
    assert "\\|" in printer._safe("col|col")


def test_no_remote_or_database_calls_in_printer():
    import inspect
    body=inspect.getsource(printer)
    for marker in ("create_engine(", "subprocess.run(", "gcloud",
                   "INSERT INTO", "UPDATE inspection", "DELETE FROM",
                   "--apply"):
        assert marker not in body


def test_prepared_worklist_cannot_be_rendered_after_manual_entries(monkeypatch):
    packet,summary,register = fixture(monkeypatch)
    prepared = batch.build_batch(packet,register,"OTHER_START",2)
    prepared["completed_entries"] = [{"legacy_inspection_id":1}]
    with pytest.raises(DossierIntegrityError,match="PRINT_NO_AUTO_ADJUDICATION"):
        printer.verify_prepared(prepared,packet,register)


def test_safe_renderer_does_not_modify_source_or_register(monkeypatch,tmp_path):
    packet,summary,register = fixture(monkeypatch)
    prepared = batch.build_batch(packet,register,"OTHER_START",3)
    tmp_path.chmod(0o700)
    sources = [tmp_path / n for n in
               ("packet.json","summary.json","register.json","batch.json")]
    for path, obj in zip(sources, (packet,summary,register,prepared)):
        path.write_text(json.dumps(obj))
        path.chmod(0o600)
    before = [p.read_bytes() for p in sources]
    monkeypatch.setattr(printer,"run",lambda *a: {})
    out = tmp_path / "private-human.md"
    printer.render_files(*sources,out)
    assert [p.read_bytes() for p in sources] == before
    assert out.stat().st_mode & 0o777 == 0o600
    assert "reviewer_reference" not in out.read_text()
