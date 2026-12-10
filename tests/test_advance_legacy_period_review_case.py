"""V50: human-supplied evidence only; V41/V42, one-window CAS and stale head."""
from copy import deepcopy
from hashlib import sha256
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_manage_legacy_period_review_campaign import _entry, _additions
from test_prepare_legacy_period_reviewer_handoff import _full
from tools.advance_legacy_period_review_case import (
    prepare_review_update, execute_review_update,
)
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.prepare_legacy_period_reviewer_handoff import build_handoff, _load
from tools.publish_legacy_period_campaign_head import HEAD_NAME


def _save(root, name, obj):
    raw = canonical_bytes(obj) + b"\n"
    p = root / name
    p.write_bytes(raw)
    p.chmod(0o600)
    return sha256(raw).hexdigest()


def _fixture(tmp_path):
    source, queue, chain, head, load = _full(tmp_path)
    handoff, _ = build_handoff(
        source, queue, chain, head, load,
        expected_cases=1, expected_segments=2)
    hsha = _save(tmp_path, "handoff.json", handoff)
    csha = _save(tmp_path, "chain-pin.json", chain)
    campaign = load(head["campaign_filename"], head["campaign_file_sha256"])
    window = campaign["batch_entries"][0]
    batch = load(window["batch_filename"], window["batch_file_sha256"])
    ash = _save(tmp_path, "human-additions.json",
                _additions(batch, [_entry(batch)]))
    return source, queue, chain, head, handoff, hsha, csha, ash, window


def _run(tmp_path, fixture, *, publish=False, additions_sha=None, head_sha=None):
    src, queue, chain, head, handoff, hsha, csha, ash, window = fixture
    return execute_review_update(
        tmp_path, src, queue,
        expected_head_filename=head["campaign_filename"],
        expected_head_sha256=head_sha or head["campaign_file_sha256"],
        chain_filename="chain-pin.json", chain_file_sha256=csha,
        handoff_filename="handoff.json", handoff_file_sha256=hsha,
        additions_filename="human-additions.json",
        additions_file_sha256=additions_sha or ash,
        review_group=window["review_group"], offset=window["offset"],
        publish=publish, expected_cases=1, expected_segments=2)


def test_v50_verify_only_no_new_files_and_no_fake_approval(tmp_path):
    fixture = _fixture(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    receipt = _run(tmp_path, fixture)
    assert receipt["new_human_review_count"] == 1
    assert receipt["reviewed_case_count"] == 1
    assert receipt["registered_batch_count"] == 1
    assert receipt["manifest_count"] == 3
    assert receipt["transition_kind"] == "REGISTER_ADVANCED"
    assert receipt["head_published"] is False
    assert receipt["human_conclusions_generated"] is False
    assert receipt["migration_authorized"] is False
    assert receipt["historical_writes_authorized"] == 0
    assert receipt["database_mutated"] is False
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_v50_publish_one_window_requalifies_full_historical_chain(tmp_path):
    fixture = _fixture(tmp_path)
    receipt = _run(tmp_path, fixture, publish=True)
    assert receipt["head_published"] is True
    assert receipt["reviewed_case_count"] == 1
    assert receipt["manifest_count"] == 3
    head = json.loads((tmp_path / HEAD_NAME).read_bytes())
    assert head["campaign_file_sha256"] == receipt["final_campaign_file_sha256"]
    from tools.verify_legacy_period_campaign_chain import verify_campaign_chain
    from tools.legacy_period_qualification_scope import qualification_scope
    chain_file = next(p for p in tmp_path.iterdir()
                      if p.name.startswith("v50-chain-"))
    chain = json.loads(chain_file.read_bytes())
    source, queue = fixture[:2]
    with qualification_scope(source, queue):
        proof = verify_campaign_chain(
            source, queue, chain,
            lambda name, digest: _load(tmp_path, name, digest),
            expected_cases=1, expected_segments=2)
    assert proof["reviewed_case_count"] == 1
    assert proof["registered_case_count"] == 1
    assert proof["final_campaign_file_sha256"] == head["campaign_file_sha256"]
    with pytest.raises(ValueError, match="V50_STALE_CURRENT_HEAD"):
        _run(tmp_path, fixture, publish=True)


def test_v50_rejects_forged_evidence_and_stale_head_without_creating_files(tmp_path):
    fixture = _fixture(tmp_path)
    before = (tmp_path / HEAD_NAME).read_bytes()
    with pytest.raises(ValueError, match="V50_STALE_CURRENT_HEAD"):
        _run(tmp_path, fixture, publish=True, head_sha="0"*64)
    forged = deepcopy(json.loads((tmp_path / "human-additions.json").read_bytes()))
    forged["entries"][0]["historical_write_authorized"] = True
    forged_sha = _save(tmp_path, "forged-additions.json", forged)
    with pytest.raises(ValueError):
        execute_review_update(
            tmp_path, fixture[0], fixture[1],
            expected_head_filename=fixture[3]["campaign_filename"],
            expected_head_sha256=fixture[3]["campaign_file_sha256"],
            chain_filename="chain-pin.json", chain_file_sha256=fixture[6],
            handoff_filename="handoff.json", handoff_file_sha256=fixture[5],
            additions_filename="forged-additions.json",
            additions_file_sha256=forged_sha,
            review_group=fixture[8]["review_group"], offset=fixture[8]["offset"],
            expected_cases=1, expected_segments=2, publish=True)
    assert (tmp_path / HEAD_NAME).read_bytes() == before
    assert not any(p.name.startswith("v50-") for p in tmp_path.iterdir())


def test_v50_serialized_competing_reviewers_only_one_wins(tmp_path):
    fixture = _fixture(tmp_path)
    def attempt(_):
        try:
            r = _run(tmp_path, fixture, publish=True)
            return "PUBLISHED" if r["head_published"] else "INVALID"
        except ValueError as e:
            assert "V50_STALE_CURRENT_HEAD" in str(e)
            return "STALE"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (0, 1)))
    assert sorted(results) == ["PUBLISHED", "STALE"]


def test_v50_handoff_drift_blocks_migration_and_review_progress(tmp_path):
    fixture = _fixture(tmp_path)
    source, queue, chain, head, handoff, hsha, csha, ash, window = fixture
    forged = deepcopy(handoff)
    forged["human_reviews_completed"] = 1
    with pytest.raises(ValueError, match="V49_HANDOFF_CONTENT_DRIFT"):
        prepare_review_update(
            source, queue, chain, head, forged,
            _load(tmp_path, "human-additions.json", ash),
            lambda name, digest: _load(tmp_path, name, digest),
            review_group=window["review_group"], offset=window["offset"],
            expected_cases=1, expected_segments=2)
