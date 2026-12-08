"""V45 private campaign head CAS: synthetic-only; never touches a database."""
from copy import deepcopy
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_manage_legacy_period_review_campaign import (
    _advance, _context, _files,
)
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_human_review_register import new_register
from tools.manage_legacy_period_review_campaign import new_campaign
from test_verify_legacy_period_campaign_chain import _fixture
from tools.publish_legacy_period_campaign_head import (
    HEAD_NAME, publish_campaign_head,
)


def _save(root, filename, data, *, trailing_newline=True):
    raw = canonical_bytes(data) + (b"\n" if trailing_newline else b"")
    (root / filename).write_bytes(raw)
    (root / filename).chmod(0o600)
    return sha256(raw).hexdigest()


def test_v45_serialized_publish_rejects_stale_sibling(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, batch = _context()
    reg = new_register(batch)
    objects = _files(batch, reg)
    initial = new_campaign(source, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(source, queue, initial, objects)
    ih = _save(tmp_path, "initial.json", initial)
    ah = _save(tmp_path, "attached.json", attached)
    # Synthetic V43 fixture hashes canonical bytes without a final newline.
    _save(tmp_path, "packet.json", batch, trailing_newline=False)
    _save(tmp_path, "register-0.json", reg, trailing_newline=False)
    published = publish_campaign_head(
        tmp_path, source, queue, successor_filename="initial.json",
        successor_file_sha256=ih, expected_cases=1, expected_segments=2)
    assert published["transition_kind"] == "INITIALIZED"
    first = publish_campaign_head(
        tmp_path, source, queue,
        predecessor_filename="initial.json", predecessor_file_sha256=ih,
        successor_filename="attached.json", successor_file_sha256=ah,
        expected_cases=1, expected_segments=2)
    assert first["transition_kind"] == "BATCH_REGISTERED"
    before = (tmp_path / HEAD_NAME).read_bytes()
    with pytest.raises(ValueError, match="CAMPAIGN_HEAD_STALE_OR_ALREADY_INITIALIZED"):
        publish_campaign_head(
            tmp_path, source, queue,
            predecessor_filename="initial.json", predecessor_file_sha256=ih,
            successor_filename="attached.json", successor_file_sha256=ah,
            expected_cases=1, expected_segments=2)
    assert (tmp_path / HEAD_NAME).read_bytes() == before
    assert first["historical_writes_authorized"] == 0
    assert first["database_mutated"] is False


def test_v45_rejects_invalid_new_head_without_moving_pointer(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, _ = _context()
    initial = new_campaign(source, queue, expected_cases=1, expected_segments=2)
    ih = _save(tmp_path, "initial.json", initial)
    publish_campaign_head(
        tmp_path, source, queue, successor_filename="initial.json",
        successor_file_sha256=ih, expected_cases=1, expected_segments=2)
    before = (tmp_path / HEAD_NAME).read_bytes()
    forged = deepcopy(initial)
    forged["migration_authorized"] = True
    fh = _save(tmp_path, "forged.json", forged)
    with pytest.raises(ValueError):
        publish_campaign_head(
            tmp_path, source, queue,
            predecessor_filename="initial.json", predecessor_file_sha256=ih,
            successor_filename="forged.json", successor_file_sha256=fh,
            expected_cases=1, expected_segments=2)
    assert (tmp_path / HEAD_NAME).read_bytes() == before


def test_v45_rejects_unsafe_private_dir_and_symlink_head(tmp_path):
    source, queue, _ = _context()
    initial = new_campaign(source, queue, expected_cases=1, expected_segments=2)
    tmp_path.chmod(0o755)
    ih = _save(tmp_path, "initial.json", initial)
    with pytest.raises(ValueError, match="PRIVATE_DIRECTORY_PERMISSIONS"):
        publish_campaign_head(
            tmp_path, source, queue, successor_filename="initial.json",
            successor_file_sha256=ih, expected_cases=1, expected_segments=2)
    tmp_path.chmod(0o700)
    target = tmp_path / "outside.json"
    target.write_text("{}")
    (tmp_path / HEAD_NAME).symlink_to(target)
    with pytest.raises(OSError):
        publish_campaign_head(
            tmp_path, source, queue, successor_filename="initial.json",
            successor_file_sha256=ih, expected_cases=1, expected_segments=2)
    assert target.read_text() == "{}"


def test_v45_concurrent_same_predecessor_allows_exactly_one_publication(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, batch = _context()
    reg = new_register(batch)
    objects = _files(batch, reg)
    initial = new_campaign(source, queue, expected_cases=1, expected_segments=2)
    attached, _ = _advance(source, queue, initial, objects)
    ih = _save(tmp_path, "initial.json", initial)
    ah = _save(tmp_path, "attached.json", attached)
    _save(tmp_path, "packet.json", batch, trailing_newline=False)
    _save(tmp_path, "register-0.json", reg, trailing_newline=False)
    publish_campaign_head(
        tmp_path, source, queue, successor_filename="initial.json",
        successor_file_sha256=ih, expected_cases=1, expected_segments=2)

    def attempt(_):
        try:
            publish_campaign_head(
                tmp_path, source, queue,
                predecessor_filename="initial.json", predecessor_file_sha256=ih,
                successor_filename="attached.json", successor_file_sha256=ah,
                expected_cases=1, expected_segments=2)
            return "PUBLISHED"
        except ValueError as exc:
            assert "CAMPAIGN_HEAD_STALE_OR_ALREADY_INITIALIZED" in str(exc)
            return "STALE"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sorted(results) == ["PUBLISHED", "STALE"]
    assert (tmp_path / HEAD_NAME).exists()


def test_v47_adopts_entire_attested_existing_campaign(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, objects, chain = _fixture()
    for name, obj in objects.items():
        _save(tmp_path, name, obj, trailing_newline=False)
    chain_sha = _save(tmp_path, "chain.json", chain)
    tip = chain["manifests"][-1]
    initial = publish_campaign_head(
        tmp_path, source, queue,
        successor_filename=tip["filename"],
        successor_file_sha256=tip["file_sha256"],
        adoption_chain_filename="chain.json",
        adoption_chain_file_sha256=chain_sha,
        expected_cases=1, expected_segments=2)
    assert initial["transition_kind"] == "ADOPTED_ATTESTED_CHAIN"
    assert initial["registered_case_count"] == 1
    assert initial["reviewed_case_count"] == 1
    assert initial["historical_writes_authorized"] == 0
    before = (tmp_path / HEAD_NAME).read_bytes()
    with pytest.raises(ValueError, match="CAMPAIGN_HEAD_STALE_OR_ALREADY_INITIALIZED"):
        publish_campaign_head(
            tmp_path, source, queue,
            successor_filename=tip["filename"],
            successor_file_sha256=tip["file_sha256"],
            adoption_chain_filename="chain.json",
            adoption_chain_file_sha256=chain_sha,
            expected_cases=1, expected_segments=2)
    assert (tmp_path / HEAD_NAME).read_bytes() == before


def test_v47_adoption_refuses_skipped_history_and_wrong_tip(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, objects, chain = _fixture()
    for name, obj in objects.items():
        _save(tmp_path, name, obj, trailing_newline=False)
    chain["manifests"].pop(1)
    broken_sha = _save(tmp_path, "broken-chain.json", chain)
    final = chain["manifests"][-1]
    with pytest.raises(ValueError, match="CAMPAIGN_CHAIN_BROKEN_LINK"):
        publish_campaign_head(
            tmp_path, source, queue,
            successor_filename=final["filename"],
            successor_file_sha256=final["file_sha256"],
            adoption_chain_filename="broken-chain.json",
            adoption_chain_file_sha256=broken_sha,
            expected_cases=1, expected_segments=2)
    assert not (tmp_path / HEAD_NAME).exists()
    assert not (tmp_path / "campaign-current-head.json").exists()


def test_v47_adoption_requires_explicit_attestation(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, objects, chain = _fixture()
    for name, obj in objects.items():
        _save(tmp_path, name, obj, trailing_newline=False)
    tip = chain["manifests"][-1]
    with pytest.raises(ValueError, match="CAMPAIGN_HEAD_INITIAL_MUST_BE_EMPTY"):
        publish_campaign_head(
            tmp_path, source, queue,
            successor_filename=tip["filename"],
            successor_file_sha256=tip["file_sha256"],
            expected_cases=1, expected_segments=2)
    assert not (tmp_path / HEAD_NAME).exists()


def test_v47_adoption_rejects_chain_tip_not_equal_to_selected_successor(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, objects, chain = _fixture()
    for name, obj in objects.items():
        _save(tmp_path, name, obj, trailing_newline=False)
    ch = _save(tmp_path, "chain.json", chain)
    wrong = chain["manifests"][1]
    with pytest.raises(ValueError, match="CAMPAIGN_HEAD_ADOPTION_CHAIN_TIP_MISMATCH"):
        publish_campaign_head(
            tmp_path, source, queue,
            successor_filename=wrong["filename"],
            successor_file_sha256=wrong["file_sha256"],
            adoption_chain_filename="chain.json", adoption_chain_file_sha256=ch,
            expected_cases=1, expected_segments=2)
    assert not (tmp_path / HEAD_NAME).exists()


def test_v47_adoption_refuses_nonempty_manifest_with_empty_chain(tmp_path):
    tmp_path.chmod(0o700)
    source, queue, objects, chain = _fixture()
    for name, obj in objects.items():
        _save(tmp_path, name, obj, trailing_newline=False)
    empty_chain = deepcopy(chain)
    empty_chain["manifests"] = empty_chain["manifests"][:1]
    ch = _save(tmp_path, "genesis-only-chain.json", empty_chain)
    tip = empty_chain["manifests"][-1]
    with pytest.raises(ValueError, match="CAMPAIGN_HEAD_ADOPTION_CHAIN_TIP_MISMATCH"):
        publish_campaign_head(
            tmp_path, source, queue,
            successor_filename=tip["filename"],
            successor_file_sha256=tip["file_sha256"],
            adoption_chain_filename="genesis-only-chain.json",
            adoption_chain_file_sha256=ch,
            expected_cases=1, expected_segments=2)
    assert not (tmp_path / HEAD_NAME).exists()
