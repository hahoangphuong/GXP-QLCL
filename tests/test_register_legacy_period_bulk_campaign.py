"""V48 synthetic bulk registration with pinned V45 head; no database."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from test_manage_legacy_period_review_campaign import _context
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_review_campaign import new_campaign
from tools.publish_legacy_period_campaign_head import HEAD_NAME, publish_campaign_head
from tools.register_legacy_period_bulk_campaign import (
    execute_bulk, prepare_bulk, _load_private, _persist_immutable,
)
from tools.verify_legacy_period_campaign_chain import (
    SCHEMA as CHAIN_SCHEMA, verify_campaign_chain,
)


def _save(root, filename, obj):
    raw = canonical_bytes(obj) + b"\n"
    path = root / filename
    path.write_bytes(raw)
    path.chmod(0o600)
    return sha256(raw).hexdigest()


def _setup(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, _ = _context()
    genesis = new_campaign(source, queue,
                           expected_cases=1, expected_segments=2)
    gsha = _save(tmp_path, "genesis.json", genesis)
    receipt = publish_campaign_head(
        tmp_path, source, queue,
        successor_filename="genesis.json",
        successor_file_sha256=gsha,
        expected_cases=1, expected_segments=2)
    assert receipt["transition_kind"] == "INITIALIZED"
    chain = {
        "schema": CHAIN_SCHEMA,
        "historical_writes_authorized": 0,
        "manifests": [{"filename": "genesis.json", "file_sha256": gsha}],
    }
    csha = _save(tmp_path, "original-chain.json", chain)
    return source, queue, chain, gsha, csha


def _run(root, source, queue, gsha, csha, *, publish=False,
         new_windows=1):
    return execute_bulk(
        root, source, queue,
        expected_head_filename="genesis.json",
        expected_head_sha256=gsha,
        existing_chain_filename="original-chain.json",
        existing_chain_sha256=csha,
        expect_new_windows=new_windows,
        expected_cases=1, expected_segments=2,
        publish=publish,
    )


def test_v48_verify_only_does_not_create_review_artifacts(tmp_path):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    before = {x.name: x.read_bytes() for x in tmp_path.iterdir()}
    receipt = _run(tmp_path, source, queue, gsha, csha)
    assert receipt["new_registered_windows"] == 1
    assert receipt["registered_batch_count"] == 1
    assert receipt["registered_case_count"] == 1
    assert receipt["reviewed_case_count"] == 0
    assert receipt["head_published"] is False
    assert receipt["historical_writes_authorized"] == 0
    assert receipt["database_mutated"] is False
    assert {x.name: x.read_bytes() for x in tmp_path.iterdir()} == before


def test_v48_publish_full_chain_and_single_current_head(tmp_path):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    before = (tmp_path / HEAD_NAME).read_bytes()
    receipt = _run(tmp_path, source, queue, gsha, csha, publish=True)
    assert receipt["head_published"] is True
    assert receipt["registered_case_count"] == 1
    assert receipt["reviewed_case_count"] == 0
    assert receipt["manifest_count"] == 2
    assert (tmp_path / HEAD_NAME).read_bytes() != before
    head = json.loads((tmp_path / HEAD_NAME).read_bytes())
    assert head["campaign_file_sha256"] == receipt["final_campaign_file_sha256"]
    chain_file = next(p for p in tmp_path.iterdir()
                      if p.name.startswith("v48-chain-"))
    chain_obj = json.loads(chain_file.read_bytes())
    proof = verify_campaign_chain(
        source, queue, chain_obj,
        lambda name, digest: _load_private(tmp_path, name, digest),
        expected_cases=1, expected_segments=2)
    assert proof["registered_case_count"] == 1
    assert proof["reviewed_case_count"] == 0
    assert proof["final_campaign_file_sha256"] == head["campaign_file_sha256"]
    with pytest.raises(ValueError, match="V48_STALE_CURRENT_HEAD"):
        _run(tmp_path, source, queue, gsha, csha, publish=True)
    assert json.loads((tmp_path / HEAD_NAME).read_bytes()) == head


def test_v48_stale_head_rejects_before_any_generated_files(tmp_path):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    original = json.loads((tmp_path / HEAD_NAME).read_bytes())
    with pytest.raises(ValueError, match="V48_STALE_CURRENT_HEAD"):
        execute_bulk(
            tmp_path, source, queue,
            expected_head_filename="genesis.json",
            expected_head_sha256="a"*64,
            existing_chain_filename="original-chain.json",
            existing_chain_sha256=csha,
            expect_new_windows=1,
            expected_cases=1, expected_segments=2,
            publish=True)
    assert json.loads((tmp_path / HEAD_NAME).read_bytes()) == original
    assert not any(x.name.startswith("v48-") for x in tmp_path.iterdir())


def test_v48_missing_count_and_modified_provenance_rejected(tmp_path):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    with pytest.raises(ValueError, match="V48_MISSING_WINDOW_COUNT_DRIFT"):
        _run(tmp_path, source, queue, gsha, csha, new_windows=2)
    changed = deepcopy(chain)
    changed["manifests"][0]["file_sha256"] = "0"*64
    bad_sha = _save(tmp_path, "bad-chain.json", changed)
    with pytest.raises(ValueError):
        execute_bulk(
            tmp_path, source, queue,
            expected_head_filename="genesis.json",
            expected_head_sha256=gsha,
            existing_chain_filename="bad-chain.json",
            existing_chain_sha256=bad_sha,
            expect_new_windows=1,
            expected_cases=1, expected_segments=2,
            publish=True)
    assert not any(x.name.startswith("v48-") for x in tmp_path.iterdir())


def test_v48_corrupted_reserved_filename_blocks_head_commit(tmp_path):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    from tools.publish_legacy_period_campaign_head import HEAD_SCHEMA
    head = {"schema": HEAD_SCHEMA, "campaign_filename": "genesis.json",
            "campaign_file_sha256": gsha}
    staged, _, _ = prepare_bulk(
        source, queue, chain, head,
        lambda name, digest: _load_private(tmp_path, name, digest),
        expected_cases=1, expected_segments=2, expect_new_windows=1)
    bad = tmp_path / staged[1][0]
    bad.write_bytes(b"modified")
    bad.chmod(0o600)
    before = (tmp_path / HEAD_NAME).read_bytes()
    with pytest.raises(ValueError, match="PRIVATE_REPORT_SHA_DRIFT"):
        _run(tmp_path, source, queue, gsha, csha, publish=True)
    assert (tmp_path / HEAD_NAME).read_bytes() == before
    bad.unlink()
    receipt = _run(tmp_path, source, queue, gsha, csha, publish=True)
    assert receipt["head_published"] is True


def test_v48_failure_before_final_pointer_does_not_claim_success(tmp_path, monkeypatch):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    before = (tmp_path / HEAD_NAME).read_bytes()
    def abort(*args, **kwargs):
        raise OSError("simulated fsync failure")
    monkeypatch.setattr(
        "tools.register_legacy_period_bulk_campaign._persist_immutable",
        abort)
    with pytest.raises(OSError, match="simulated fsync failure"):
        _run(tmp_path, source, queue, gsha, csha, publish=True)
    assert (tmp_path / HEAD_NAME).read_bytes() == before


def test_v48_concurrent_bulk_publish_has_only_one_winner(tmp_path):
    source, queue, chain, gsha, csha = _setup(tmp_path)
    def attempt(_):
        try:
            result = _run(tmp_path, source, queue, gsha, csha, publish=True)
            assert result["head_published"] is True
            return "PUBLISHED"
        except ValueError as exc:
            assert "V48_STALE_CURRENT_HEAD" in str(exc)
            return "STALE"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sorted(results) == ["PUBLISHED", "STALE"]
    head = json.loads((tmp_path / HEAD_NAME).read_bytes())
    assert head["campaign_filename"].startswith("v48-campaign-")


def test_v48_scoped_proofs_are_isolated_and_rejected_on_mutation(tmp_path):
    from tools.legacy_period_qualification_scope import qualification_scope
    from tools.verify_legacy_period_private_review_queue import verify_queue
    from tools.plan_legacy_period_review_batches import plan_all_batches

    source, queue, _, _, _ = _setup(tmp_path)
    with qualification_scope(source, queue):
        first = verify_queue(source, queue, expected_cases=1, expected_segments=2)
        second = verify_queue(source, queue, expected_cases=1, expected_segments=2)
        assert first == second
        first["case_count"] = -123
        assert verify_queue(source, queue, expected_cases=1,
                            expected_segments=2)["case_count"] == 1
        a = plan_all_batches(source, queue, expected_cases=1, expected_segments=2)
        a["batch_windows"].clear()
        b = plan_all_batches(source, queue, expected_cases=1, expected_segments=2)
        assert len(b["batch_windows"]) == 1
    with pytest.raises(ValueError, match="V48_FROZEN_INPUT_MUTATED"):
        with qualification_scope(source, queue):
            verify_queue(source, queue, expected_cases=1, expected_segments=2)
            queue["records"].clear()
