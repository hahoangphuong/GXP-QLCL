"""V46 chain integrity tests use only synthetic manifests and private files."""
from copy import deepcopy
from hashlib import sha256

import pytest

from test_manage_legacy_period_review_campaign import (
    _context, _files, _advance, _entry, _additions, _loader,
)
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_human_review_register import (
    new_register, append_successor,
)
from tools.manage_legacy_period_review_campaign import new_campaign
from tools.verify_legacy_period_campaign_chain import SCHEMA, verify_campaign_chain


def _ref(name, obj):
    return {"filename": name,
            "file_sha256": sha256(canonical_bytes(obj)).hexdigest()}


def _fixture():
    source, queue, batch = _context()
    reg = new_register(batch)
    files = _files(batch, reg)
    genesis = new_campaign(source, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(source, queue, genesis, files)
    reviewed, _ = append_successor(
        source, queue, batch, reg, _additions(batch, [_entry(batch)]),
        expected_cases=1, expected_segments=2)
    files["register-1.json"] = reviewed
    advanced, _ = _advance(source, queue, attached, files, "register-1.json")
    files.update({"genesis.json": genesis,
                  "attached.json": attached,
                  "advanced.json": advanced})
    chain = {"schema": SCHEMA, "historical_writes_authorized": 0,
             "manifests": [_ref(name, files[name]) for name in
                           ("genesis.json", "attached.json", "advanced.json")]}
    return source, queue, files, chain


def _verify(source, queue, files, chain):
    return verify_campaign_chain(
        source, queue, chain, _loader(files),
        expected_cases=1, expected_segments=2)


def test_v46_valid_chain_preserves_review_and_predecessors():
    source, queue, files, chain = _fixture()
    receipt = _verify(source, queue, files, chain)
    assert receipt["manifest_count"] == 3
    assert receipt["transition_counts"] == {
        "BATCH_REGISTERED": 1, "REGISTER_ADVANCED": 1}
    assert receipt["registered_case_count"] == 1
    assert receipt["reviewed_case_count"] == 1
    assert receipt["campaign_head_published"] is False
    assert receipt["historical_writes_authorized"] == 0


def test_v46_rejects_skipped_or_reordered_links():
    source, queue, files, chain = _fixture()
    skipped = deepcopy(chain)
    skipped["manifests"].pop(1)
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_BROKEN_LINK"):
        _verify(source, queue, files, skipped)
    reversed_ = deepcopy(chain)
    reversed_["manifests"].reverse()
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_GENESIS_NOT_EMPTY"):
        _verify(source, queue, files, reversed_)


def test_v46_rejects_repeated_head_and_empty_or_nonempty_genesis():
    source, queue, files, chain = _fixture()
    repeated = deepcopy(chain)
    repeated["manifests"][-1] = deepcopy(repeated["manifests"][-2])
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_REPEATED_REFERENCE"):
        _verify(source, queue, files, repeated)
    overlong = deepcopy(chain)
    overlong["manifests"].append(deepcopy(overlong["manifests"][-1]))
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_SCHEMA"):
        _verify(source, queue, files, overlong)
    nonempty = deepcopy(chain)
    nonempty["manifests"] = nonempty["manifests"][1:]
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_GENESIS_NOT_EMPTY"):
        _verify(source, queue, files, nonempty)
    empty = deepcopy(chain)
    empty["manifests"] = []
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_SCHEMA"):
        _verify(source, queue, files, empty)


def test_v46_rejects_edited_manifest_and_approval_flag():
    source, queue, files, chain = _fixture()
    modified = deepcopy(files)
    modified["attached.json"] = deepcopy(modified["attached.json"])
    modified["attached.json"]["historical_writes_authorized"] = 1
    with pytest.raises(AssertionError):
        _verify(source, queue, modified, chain)
    unauthorized = deepcopy(chain)
    unauthorized["historical_writes_authorized"] = 1
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_SCHEMA"):
        _verify(source, queue, files, unauthorized)


def test_v46_rejects_changed_parent_hash_with_consistent_file_pin():
    source, queue, files, chain = _fixture()
    files = deepcopy(files)
    files["advanced.json"]["previous_campaign_sha256"] = "0" * 64
    chain["manifests"][-1] = _ref("advanced.json", files["advanced.json"])
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_BROKEN_LINK"):
        _verify(source, queue, files, chain)


def test_v46_manifest_bound_accounts_for_all_batches_and_reviews(monkeypatch):
    import tools.verify_legacy_period_campaign_chain as owner
    source, queue, files, chain = _fixture()
    original = owner.plan_all_batches
    observed = []
    def track(*args, **kwargs):
        result = original(*args, **kwargs)
        observed.append(1 + result["planned_batch_count"] +
                        result["planned_case_count"])
        return result
    monkeypatch.setattr(owner, "plan_all_batches", track)
    receipt = _verify(source, queue, files, chain)
    assert observed == [3]
    assert receipt["manifest_count"] == 3
