"""Offline dossier contracts: exact cohort partition, confidentiality and no writes."""
from datetime import date
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import build_inspection_period_decision_dossier as dossier
from tools.audit_inspection_period_owner_bound_iap import candidate_summary


def _source(legacy_id, value):
    return {"__source_ktra": {
        "ID": str(legacy_id), "Ngày K.tra": value,
    }}


def _owners():
    return {
        "cases": [
            {"id": "c1", "legacy_inspection_id": 41},
            {"id": "c2", "legacy_inspection_id": 42},
        ],
        "mappings": [
            {"entity_type": "CASE", "legacy_id": "41",
             "target_table": "case", "target_entity_id": "c1"},
            {"entity_type": "CASE", "legacy_id": "42",
             "target_table": "case", "target_entity_id": "c2"},
        ],
        "outcomes": [
            {"id": "o1", "case_id": "c1", "inspected_on": None,
             "inspected_to_on": None, "inspection_period_state": None},
            {"id": "o2", "case_id": "c2", "inspected_on": None,
             "inspected_to_on": None, "inspection_period_state": None},
        ],
        "segments": [],
    }


def _small_fixture():
    sources = [_source(41, "20-21/10/2011"), _source(42, "???")]
    owners = _owners()
    summary = candidate_summary(sources, owners)
    baseline = {
        "schema_version": "gxp-period-rehearsal-readonly-baseline/v1",
        "database_name": "gxp_legacy_rehearsal",
        "source_snapshot_sha256": dossier.CANONICAL_SNAPSHOT_SHA256,
        "write_authorized": False,
        "counts": {
            key: summary[key] for key in (
                "source_rows", "canonical_case_rows", "legacy_id_map_case_rows",
                "inspection_outcome_rows", "inspection_segment_rows",
                "candidate_single_count", "candidate_multi_count",
                "candidate_source_segment_count",
            )
        },
        "statuses": summary["statuses"],
        "single_candidate_scalar_evidence": summary["single_candidate_scalar_evidence"],
        "candidate_evidence_sha256": summary["candidate_evidence_sha256"],
        "owner_evidence_sha256": summary["owner_evidence_sha256"],
        "all_plan_evidence_sha256": summary["all_plan_evidence_sha256"],
    }
    return sources, owners, baseline


def test_review_dossier_partitions_every_source_without_promoting_blocked():
    sources, owners, baseline = _small_fixture()
    manifest, receipt = dossier.build_review_dossier(
        sources, owners, baseline, dossier.CANONICAL_SNAPSHOT_SHA256)
    assert manifest["source_rows"] == 2
    assert manifest["candidate_count"] == 1
    assert manifest["blocked_count"] == 1
    assert manifest["expected_candidate_segments"] == 1
    assert receipt["candidate_count"] + receipt["blocked_count"] == 2
    assert manifest["records"][0]["decision"] == "PENDING_HUMAN_APPROVAL"
    assert manifest["records"][0]["source_visits"] == [{
        "ordinal": 1, "started_on": "2011-10-20",
        "ended_on": "2011-10-21",
    }]
    assert manifest["records"][1]["decision"] == "DO_NOT_MIGRATE"
    assert manifest["records"][1]["planner_status"] == "BLOCKED_SOURCE_UNRESOLVED"
    assert not manifest["write_authorized"]
    assert not receipt["write_authorized"]
    assert receipt["approval_state"] == "NOT_APPROVED"
    assert "records" not in receipt
    assert "case_id" not in receipt
    assert "source_visits" not in receipt
    assert receipt["private_manifest_canonical_sha256"] == dossier._hash(manifest)


def test_dossier_is_repeatably_deterministic_with_stable_fingerprints():
    sources, owners, baseline = _small_fixture()
    one = dossier.build_review_dossier(
        sources, owners, baseline, dossier.CANONICAL_SNAPSHOT_SHA256)
    two = dossier.build_review_dossier(
        list(reversed(sources)), owners, baseline, dossier.CANONICAL_SNAPSHOT_SHA256)
    assert one == two


@pytest.mark.parametrize("key, mutated", [
    ("candidate_evidence_sha256", "0" * 64),
    ("owner_evidence_sha256", "0" * 64),
    ("all_plan_evidence_sha256", "0" * 64),
])
def test_any_baseline_evidence_drift_blocks_entire_review(key, mutated):
    sources, owners, baseline = _small_fixture()
    baseline[key] = mutated
    with pytest.raises(RuntimeError, match="EVIDENCE_DRIFT"):
        dossier.build_review_dossier(
            sources, owners, baseline, dossier.CANONICAL_SNAPSHOT_SHA256)


def test_reuse_of_one_eligible_outcome_is_blocked(monkeypatch):
    sources, owners, baseline = _small_fixture()
    sources[1] = _source(42, "20-21/10/2011")
    baseline = _small_fixture()[2]
    # Provide a new internally consistent baseline, but duplicate
    # outcome identity in the plan: the secondary cohort guard must block.
    from tools import build_inspection_period_decision_dossier as mod
    original = mod.plan_segments
    def fake_plan(rows, projection):
        result = original(rows, projection)
        for record in result["records"]:
            if record["legacy_inspection_id"] == 42:
                record["outcome_id"] = "o1"
        return result
    owners["outcomes"][1]["id"] = "o2"
    summary = candidate_summary(sources, owners)
    baseline.update({
        "counts": {k: summary[k] for k in baseline["counts"]},
        "statuses": summary["statuses"],
        "single_candidate_scalar_evidence": summary["single_candidate_scalar_evidence"],
        "candidate_evidence_sha256": summary["candidate_evidence_sha256"],
        "owner_evidence_sha256": summary["owner_evidence_sha256"],
        "all_plan_evidence_sha256": summary["all_plan_evidence_sha256"],
    })
    monkeypatch.setattr(mod, "plan_segments", fake_plan)
    with pytest.raises(RuntimeError, match="REVIEW_ELIGIBLE_OWNER_REUSED"):
        dossier.build_review_dossier(
            sources, owners, baseline, dossier.CANONICAL_SNAPSHOT_SHA256)


def test_private_manifest_files_are_0600_and_never_overwritten(tmp_path):
    path = tmp_path / "manifest.json"
    dossier._exclusive_private_output(path, {"private": "value"})
    assert path.read_text().strip() == '{"private":"value"}'
    assert (path.stat().st_mode & 0o777) == 0o600
    with pytest.raises(FileExistsError):
        dossier._exclusive_private_output(path, {"private": "overwrite"})
    assert json.loads(path.read_text()) == {"private": "value"}


def test_generate_rejects_existing_output_without_source_or_iap_access(
        monkeypatch, tmp_path):
    private = tmp_path / "private.json"
    receipt = tmp_path / "receipt.json"
    private.write_text("EXISTING")
    monkeypatch.setattr(dossier, "fetch_owner_tables_via_iap",
                        lambda: pytest.fail("IAP MUST NOT BE CALLED"))
    with pytest.raises(RuntimeError, match="REVIEW_OUTPUT_EXISTS"):
        dossier.generate_review_dossier(tmp_path / "doesnotexist", tmp_path / "none",
                                        private, receipt)
    assert private.read_text() == "EXISTING"
    assert not receipt.exists()


def test_review_cli_suppresses_sensitive_exception_text(monkeypatch, capsys):
    import sys
    marker = "PRIVATE_COMPANY_IDENTIFIER_SHOULD_NOT_LOG"
    def fail(*args, **kwargs):
        raise RuntimeError("unsafe internal exception: " + marker)
    monkeypatch.setattr(dossier, "generate_review_dossier", fail)
    monkeypatch.setattr(sys, "argv", [
        "review", "--snapshot", "x", "--baseline", "y",
        "--private-output", "z", "--receipt-output", "w",
    ])
    with pytest.raises(SystemExit) as err:
        dossier.main()
    assert err.value.code == 2
    output = capsys.readouterr()
    assert marker not in output.out + output.err


def test_review_output_cannot_be_used_as_migration_approval():
    sources, owners, baseline = _small_fixture()
    manifest, receipt = dossier.build_review_dossier(
        sources, owners, baseline, dossier.CANONICAL_SNAPSHOT_SHA256)
    assert manifest["approval_state"] == "NOT_APPROVED"
    assert all(record["decision"] in (
        "PENDING_HUMAN_APPROVAL", "DO_NOT_MIGRATE"
    ) for record in manifest["records"])
    assert receipt["migration_performed"] is False


def test_review_output_rejects_world_readable_folder_before_any_iap(
        monkeypatch, tmp_path):
    open_dir = tmp_path / "public"
    open_dir.mkdir(mode=0o755)
    open_dir.chmod(0o755)
    monkeypatch.setattr(dossier, "fetch_owner_tables_via_iap",
                        lambda: pytest.fail("IAP MUST NOT BE CALLED"))
    with pytest.raises(RuntimeError, match="REVIEW_DIRECTORY_NOT_PRIVATE"):
        dossier.generate_review_dossier(
            tmp_path / "no_source", tmp_path / "no_baseline",
            open_dir / "private.json", open_dir / "receipt.json")
    assert not list(open_dir.iterdir())


def test_local_end_to_end_generates_two_private_deterministic_artifacts(
        monkeypatch, tmp_path):
    sources, owners, baseline = _small_fixture()
    private_dir = tmp_path / "review"
    private_dir.mkdir(mode=0o700)
    private_dir.chmod(0o700)
    baseline_file = tmp_path / "baseline.json"
    baseline_file.write_text(json.dumps(baseline), encoding="utf-8")
    monkeypatch.setattr(dossier, "load_audited_snapshot_json",
                        lambda *args, **kwargs: {
                            "legacy_rows": sources,
                            "file_integrity_sha256": dossier.CANONICAL_SNAPSHOT_SHA256,
                        })
    monkeypatch.setattr(dossier, "fetch_owner_tables_via_iap",
                        lambda: pytest.fail("unexpected IAP use in injected test"))
    p = private_dir / "private.json"
    receipt_file = private_dir / "receipt.json"
    receipt = dossier.generate_review_dossier(
        tmp_path / "snapshot", baseline_file, p, receipt_file, owners=owners)
    private = json.loads(p.read_text(encoding="utf-8"))
    saved_receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    assert saved_receipt == receipt
    assert private["candidate_count"] == 1
    assert private["blocked_count"] == 1
    assert private["records"][0]["source_visits"][0]["started_on"] == "2011-10-20"
    assert receipt["private_manifest_canonical_sha256"] == dossier._hash(private)
    assert (p.stat().st_mode & 0o777) == 0o600
    assert (receipt_file.stat().st_mode & 0o777) == 0o600
    with pytest.raises(RuntimeError, match="REVIEW_OUTPUT_EXISTS"):
        dossier.generate_review_dossier(
            tmp_path / "snapshot", baseline_file, p, receipt_file, owners=owners)
    assert json.loads(p.read_text(encoding="utf-8")) == private
