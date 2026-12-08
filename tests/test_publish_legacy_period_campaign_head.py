"""V45 private campaign head CAS: synthetic-only; never touches a database."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from tests.test_manage_legacy_period_review_campaign import (
    _advance, _context, _files,
)
from tools.build_legacy_period_private_review_queue import canonical_bytes
from tools.manage_legacy_period_human_review_register import new_register
from tools.manage_legacy_period_review_campaign import new_campaign
from tools.publish_legacy_period_campaign_head import (
    HEAD_NAME, publish_campaign_head,
)


def _save(root, filename, data):
    raw = canonical_bytes(data) + b"\n"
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
    _save(tmp_path, "packet.json", batch)
    _save(tmp_path, "register-0.json", reg)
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
