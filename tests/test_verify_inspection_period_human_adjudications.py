"""Human adjudication is evidence-bound but cannot authorize a data change."""
from __future__ import annotations

import copy
import json

import pytest

from tools import verify_inspection_period_human_adjudications as audit
from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def fixture():
    cases = [{
        "legacy_inspection_id": 14,
        "case_id": "case-14", "outcome_id": "outcome-14",
        "source_visit": {"ordinal": 1, "started_on": "2011-10-20",
                         "ended_on": "2011-10-21"},
        "observed_scalar_start": "2011-10-21",
        "migration_decision": "DO_NOT_MIGRATE",
        "auto_resolved": False,
        "review_state": "UNREVIEWED",
        "reviewer_decision": None, "reviewer_evidence_reference": None,
    }, {
        "legacy_inspection_id": 15,
        "case_id": "case-15", "outcome_id": "outcome-15",
        "source_visit": {"ordinal": 1, "started_on": "2011-11-01",
                         "ended_on": "2011-11-02"},
        "observed_scalar_start": "2011-11-03",
        "migration_decision": "DO_NOT_MIGRATE",
        "auto_resolved": False,
        "review_state": "UNREVIEWED",
        "reviewer_decision": None, "reviewer_evidence_reference": None,
    }]
    packets = {
        "schema_version":
        "gxp-inspection-period-private-scalar-decision-packets/v1",
        "conflict_count": 2, "migration_authorized": False,
        "cases": cases,
    }
    summary = {
        "schema_version": "gxp-inspection-period-scalar-review-summary/v1",
        "conflict_count": 2,
        "private_packets_sha256": _hash(packets),
        "migration_authorized": False,
        "database_mutated": False,
        "business_dates_adjudicated": False,
        "historical_import_execution_confirmed": False,
    }
    entry = {
        "legacy_inspection_id": 14,
        "case_id": "case-14",
        "outcome_id": "outcome-14",
        "decision": "SOURCE_PERIOD_SUPPORTED",
        "confirmed_started_on": "2011-10-20",
        "confirmed_ended_on": "2011-10-21",
        "reviewer_reference": "REVIEWER-EXAMPLE-01",
        "reviewed_on": "2026-12-06",
        "rationale": "The contemporaneous records support the bounded visit.",
        "evidence": [{
            "type": "INSPECTION_MINUTES", "reference": "DOC-14-A",
            "location": "page 3", "observed_on": "2011-10-21",
        }, {
            "type": "INSPECTION_DECISION", "reference": "DOC-14-B",
            "location": "page 1", "observed_on": "2011-10-18",
        }],
    }
    decisions = {
        "schema_version": "gxp-inspection-period-private-human-adjudications/v1",
        "source_private_packets_sha256": _hash(packets),
        "entries": [entry],
    }
    return packets, summary, decisions


def test_structured_review_never_authorizes_a_migration():
    inputs = fixture()
    old = copy.deepcopy(inputs)
    output = audit.validate_decisions(*inputs)
    assert inputs == old
    assert output["submitted_review_count"] == 1
    assert output["unreviewed_count"] == 1
    assert output["conclusion_counts"] == {"SOURCE_PERIOD_SUPPORTED": 1}
    assert output["external_business_approval_confirmed"] is False
    assert output["source_owner_requalification_required"] is True
    assert output["migration_authorized"] is False
    assert output["database_mutated"] is False
    assert "case-14" not in json.dumps(output)
    assert "DOC-14-A" not in json.dumps(output)


@pytest.mark.parametrize("change,gate", [
    ("packet_hash", "PACKET_INTEGRITY"),
    ("packet_flags", "PACKET_FLAGS"),
    ("packet_row", "PACKET_ROW"),
    ("decision_sha", "DECISION_SCHEMA"),
    ("unknown_case", "ENTRY_IDENTITY"),
    ("duplicate", "ENTRY_IDENTITY"),
    ("wrong_owner", "OWNER_DRIFT"),
    ("unknown_decision", "DECISION_CODE"),
    ("reviewer", "REVIEW_METADATA"),
    ("invalid_day", "DATE_FORMAT"),
    ("no_evidence", "EVIDENCE"),
    ("unknown_kind", "EVIDENCE_TYPE"),
    ("empty_reference", "EVIDENCE_REFERENCE"),
    ("duplicate_evidence", "EVIDENCE_DUPLICATE"),
    ("null_period", "CONFIRMED_PERIOD"),
    ("date_reverse", "CONFIRMED_PERIOD"),
    ("source_mismatch", "SOURCE_PERIOD_MISMATCH"),
    ("missing_minutes", "PRIMARY_VISIT_EVIDENCE"),
    ("one_kind", "INDEPENDENT_EVIDENCE"),
    ("extra_field", "ENTRY_FIELDS"),
    ("unresolved_with_period", "UNRESOLVED_PERIOD"),
])
def test_conflicting_or_untrusted_review_is_rejected(change, gate):
    packets, summary, decisions = fixture()
    entry = decisions["entries"][0]
    if change == "packet_hash":
        summary["private_packets_sha256"] = "0" * 64
    elif change == "packet_flags":
        packets["migration_authorized"] = True
        summary["private_packets_sha256"] = _hash(packets)
        decisions["source_private_packets_sha256"] = _hash(packets)
    elif change == "packet_row":
        packets["cases"][0]["migration_decision"] = "MIGRATE"
        summary["private_packets_sha256"] = _hash(packets)
        decisions["source_private_packets_sha256"] = _hash(packets)
    elif change == "decision_sha":
        decisions["source_private_packets_sha256"] = "0" * 64
    elif change == "unknown_case":
        entry["legacy_inspection_id"] = 99
    elif change == "duplicate":
        decisions["entries"].append(copy.deepcopy(entry))
    elif change == "wrong_owner":
        entry["outcome_id"] = "outcome-unrelated"
    elif change == "unknown_decision":
        entry["decision"] = "APPROVED_FOR_MIGRATION"
    elif change == "reviewer":
        entry["reviewer_reference"] = "x"
    elif change == "invalid_day":
        entry["reviewed_on"] = "2026-13-06"
    elif change == "no_evidence":
        entry["evidence"] = []
    elif change == "unknown_kind":
        entry["evidence"][0]["type"] = "UNKNOWN"
    elif change == "empty_reference":
        entry["evidence"][0]["reference"] = ""
    elif change == "duplicate_evidence":
        entry["evidence"][1] = copy.deepcopy(entry["evidence"][0])
    elif change == "null_period":
        entry["confirmed_started_on"] = None
    elif change == "date_reverse":
        entry["confirmed_started_on"] = "2011-10-22"
    elif change == "source_mismatch":
        entry["confirmed_ended_on"] = "2011-10-22"
    elif change == "missing_minutes":
        entry["evidence"][0]["type"] = "FORMAL_AMENDMENT"
    elif change == "one_kind":
        entry["evidence"][1]["type"] = "INSPECTION_MINUTES"
    elif change == "extra_field":
        entry["migration_authorized"] = True
    elif change == "unresolved_with_period":
        entry["decision"] = "INSUFFICIENT_EVIDENCE"
    with pytest.raises(DossierIntegrityError, match=gate):
        audit.validate_decisions(packets, summary, decisions)


def test_no_decisions_keeps_every_case_unreviewed():
    packets, summary, decisions = fixture()
    decisions["entries"] = []
    result = audit.validate_decisions(packets, summary, decisions)
    assert result["submitted_review_count"] == 0
    assert result["unreviewed_count"] == 2
    assert not result["conclusion_counts"]
    assert not result["migration_authorized"]


def test_contradictory_conclusion_requires_no_proposed_period():
    packets, summary, decisions = fixture()
    entry = decisions["entries"][0]
    entry["decision"] = "CONTRADICTORY_EVIDENCE"
    entry["confirmed_started_on"] = None
    entry["confirmed_ended_on"] = None
    out = audit.validate_decisions(packets, summary, decisions)
    assert out["conclusion_counts"] == {"CONTRADICTORY_EVIDENCE": 1}
    assert out["migration_authorized"] is False


def test_private_permissions_enforced(tmp_path):
    file = tmp_path / "private.json"
    file.write_text("{}")
    file.chmod(0o600)
    # pytest's tmp_path is often private (0700) already. Explicitly
    # establish an unsafe mode instead of relying on fixture defaults.
    tmp_path.chmod(0o755)
    with pytest.raises(DossierIntegrityError, match="PRIVATE_INPUT"):
        audit._private(file)
    tmp_path.chmod(0o700)
    audit._private(file)


def test_private_permissions_rejects_group_readable_file(tmp_path):
    tmp_path.chmod(0o700)
    file = tmp_path / "private.json"
    file.write_text("{}")
    file.chmod(0o640)
    with pytest.raises(DossierIntegrityError, match="PRIVATE_INPUT"):
        audit._private(file)
    file.chmod(0o600)
    audit._private(file)


def test_private_permissions_rejects_symlink(tmp_path):
    tmp_path.chmod(0o700)
    file = tmp_path / "private.json"
    file.write_text("{}")
    file.chmod(0o600)
    linked = tmp_path / "linked.json"
    linked.symlink_to(file)
    with pytest.raises(DossierIntegrityError, match="PRIVATE_INPUT"):
        audit._private(linked)


def test_private_permissions_rejects_nonexistent_file(tmp_path):
    tmp_path.chmod(0o700)
    with pytest.raises(DossierIntegrityError, match="PRIVATE_INPUT"):
        audit._private(tmp_path / "missing.json")


def test_cli_errors_redacted(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(audit, "run",
                        lambda *a: (_ for _ in ()).throw(RuntimeError(
                            "PRIVATE_PATIENT_AND_REVIEWER")))
    monkeypatch.setattr(sys, "argv", [
        "verify", "--private-packets", "p", "--packet-summary", "s",
        "--human-decisions", "d",
    ])
    with pytest.raises(SystemExit) as stopped:
        audit.main()
    assert stopped.value.code == 2
    assert "PRIVATE_PATIENT_AND_REVIEWER" not in capsys.readouterr().err


def test_no_database_or_network_writer():
    import inspect
    source = inspect.getsource(audit)
    for banned in ("create_engine(", "Session(", "gcloud",
                   "subprocess.run(", "INSERT INTO", "UPDATE inspection",
                   "DELETE FROM", "--apply"):
        assert banned not in source


def test_empty_initializer_refuses_unverified_packet(tmp_path):
    tmp_path.chmod(0o700)
    a = tmp_path / "packet.json"
    b = tmp_path / "summary.json"
    c = tmp_path / "review.json"
    for f in (a,b):
        f.write_text("{}")
        f.chmod(0o600)
    with pytest.raises(DossierIntegrityError, match="PINNED_SOURCE_DRIFT"):
        audit.initialize_empty(a,b,c)
    assert not c.exists()


def test_cli_pins_hash_to_verified_private_cohort(tmp_path):
    packets, summary, decisions = fixture()
    tmp_path.chmod(0o700)
    a,b,c = (tmp_path / n for n in ("packet.json","summary.json","review.json"))
    for f, value in ((a,packets),(b,summary),(c,decisions)):
        f.write_text(json.dumps(value))
        f.chmod(0o600)
    with pytest.raises(DossierIntegrityError, match="PINNED_SOURCE_DRIFT"):
        audit.run(a,b,c)


def test_empty_register_is_created_exclusively_with_private_permissions(
        tmp_path, monkeypatch):
    packets, summary, decisions = fixture()
    packets["source_manifest_sha256"] = "a" * 64
    packets["source_snapshot_sha256"] = "b" * 64
    summary["source_manifest_sha256"] = "a" * 64
    summary["source_snapshot_sha256"] = "b" * 64
    summary["private_packets_sha256"] = _hash(packets)
    monkeypatch.setattr(audit, "PINNED_CONFLICT_COUNT", 2)
    monkeypatch.setattr(audit, "PINNED_PRIVATE_PACKETS_SHA256", _hash(packets))
    monkeypatch.setattr(audit, "PINNED_SOURCE_MANIFEST_SHA256", "a" * 64)
    monkeypatch.setattr(audit, "PINNED_SOURCE_SNAPSHOT_SHA256", "b" * 64)
    tmp_path.chmod(0o700)
    a = tmp_path / "packets.json"
    b = tmp_path / "summary.json"
    c = tmp_path / "human.json"
    for path, value in ((a, packets), (b, summary)):
        path.write_text(json.dumps(value))
        path.chmod(0o600)
    result = audit.initialize_empty(a, b, c)
    assert result["submitted_review_count"] == 0
    assert result["unreviewed_count"] == 2
    assert result["migration_authorized"] is False
    assert c.stat().st_mode & 0o777 == 0o600
    assert json.loads(c.read_text())["entries"] == []
    with pytest.raises(DossierIntegrityError, match="INIT_PRIVATE_OUTPUT"):
        audit.initialize_empty(a, b, c)
