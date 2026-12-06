"""Offline, independently checked private review dossier and tamper rejection."""
import json
from pathlib import Path

import pytest

from tools import build_inspection_period_decision_dossier as builder
from tools import verify_inspection_period_decision_dossier as verifier


def _fixture(tmp_path):
    sources = [
        {"__source_ktra": {"ID": "41", "Ngày K.tra": "20-21/10/2011"}},
        {"__source_ktra": {"ID": "42", "Ngày K.tra": "???"}},
    ]
    owners = {
        "cases": [{"id": "c1", "legacy_inspection_id": 41},
                  {"id": "c2", "legacy_inspection_id": 42}],
        "mappings": [{
            "entity_type": "CASE", "legacy_id": str(legacy),
            "target_table": "case", "target_entity_id": case,
        } for legacy, case in ((41, "c1"), (42, "c2"))],
        "outcomes": [{
            "id": outcome, "case_id": case, "inspected_on": None,
            "inspected_to_on": None, "inspection_period_state": None,
        } for case, outcome in (("c1", "o1"), ("c2", "o2"))],
        "segments": [],
    }
    from tools.audit_inspection_period_owner_bound_iap import candidate_summary
    summary = candidate_summary(sources, owners)
    baseline = {
        "schema_version": "gxp-period-rehearsal-readonly-baseline/v1",
        "database_name": "gxp_legacy_rehearsal",
        "source_snapshot_sha256": builder.CANONICAL_SNAPSHOT_SHA256,
        "write_authorized": False,
        "counts": {k: summary[k] for k in (
            "source_rows", "canonical_case_rows", "legacy_id_map_case_rows",
            "inspection_outcome_rows", "inspection_segment_rows",
            "candidate_single_count", "candidate_multi_count",
            "candidate_source_segment_count",
        )},
        "statuses": summary["statuses"],
        "single_candidate_scalar_evidence": summary["single_candidate_scalar_evidence"],
        "candidate_evidence_sha256": summary["candidate_evidence_sha256"],
        "owner_evidence_sha256": summary["owner_evidence_sha256"],
        "all_plan_evidence_sha256": summary["all_plan_evidence_sha256"],
    }
    manifest, receipt = builder.build_review_dossier(
        sources, owners, baseline, builder.CANONICAL_SNAPSHOT_SHA256)
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    paths = [directory / "private.json", directory / "receipt.json"]
    for path, content in zip(paths, (manifest, receipt)):
        builder._exclusive_private_output(path, content)
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
    return paths[0], paths[1], baseline_path


def test_private_decision_dossier_rechecks_without_db_or_iap(tmp_path):
    manifest, receipt, baseline = _fixture(tmp_path)
    result = verifier.verify_private_dossier(manifest, receipt, baseline)
    assert result["private_dossier_integrity"] == "VERIFIED"
    assert result["candidate_count"] == 1
    assert result["blocked_count"] == 1
    assert result["expected_candidate_segments"] == 1
    assert result["write_authorized"] is False


@pytest.mark.parametrize("field,value", [
    ("approval_state", "APPROVED"),
    ("write_authorized", True),
    ("candidate_count", 2),
    ("candidate_cohort_sha256", "0" * 64),
])
def test_private_manifest_tampering_fails_closed(tmp_path, field, value):
    manifest, receipt, baseline = _fixture(tmp_path)
    payload = json.loads(manifest.read_text())
    payload[field] = value
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(verifier.DossierIntegrityError, match="BLOCKED="):
        verifier.verify_private_dossier(manifest, receipt, baseline)


def test_receipt_hash_tampering_fails_closed(tmp_path):
    manifest, receipt, baseline = _fixture(tmp_path)
    payload = json.loads(receipt.read_text())
    payload["private_manifest_canonical_sha256"] = "0" * 64
    receipt.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(verifier.DossierIntegrityError, match="DOSSIER_HASH_DRIFT"):
        verifier.verify_private_dossier(manifest, receipt, baseline)


def test_private_manifest_rejects_added_or_removed_candidate_even_with_new_hashes(tmp_path):
    manifest, receipt, baseline = _fixture(tmp_path)
    payload = json.loads(manifest.read_text())
    receipt_data = json.loads(receipt.read_text())
    payload["records"][0]["decision"] = "DO_NOT_MIGRATE"
    receipt_data["private_manifest_canonical_sha256"] = builder._hash(payload)
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    receipt.write_text(json.dumps(receipt_data), encoding="utf-8")
    with pytest.raises(verifier.DossierIntegrityError, match="DOSSIER_DECISION_DRIFT"):
        verifier.verify_private_dossier(manifest, receipt, baseline)


def test_manifest_requires_private_directory_and_files(tmp_path):
    manifest, receipt, baseline = _fixture(tmp_path)
    manifest.parent.chmod(0o755)
    with pytest.raises(verifier.DossierIntegrityError, match="DIRECTORY_PERMISSIONS"):
        verifier.verify_private_dossier(manifest, receipt, baseline)
    manifest.parent.chmod(0o700)
    receipt.chmod(0o644)
    with pytest.raises(verifier.DossierIntegrityError, match="FILE_PERMISSIONS"):
        verifier.verify_private_dossier(manifest, receipt, baseline)


def test_offline_verifier_cli_redacts_sensitivity(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(verifier, "verify_private_dossier",
                        lambda *a: (_ for _ in ()).throw(
                            RuntimeError("PRIVATE_UUID_NOT_FOR_OUTPUT")))
    monkeypatch.setattr(sys, "argv", [
        "verify", "--private-manifest", "a", "--receipt", "b",
        "--baseline", "c",
    ])
    with pytest.raises(SystemExit) as stopped:
        verifier.main()
    assert stopped.value.code == 2
    printed = capsys.readouterr()
    assert "PRIVATE_UUID_NOT_FOR_OUTPUT" not in printed.err
