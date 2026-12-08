"""V38 filesystem boundary: symlinks, ownership, permissions and hashes."""
from hashlib import sha256
import os
import stat
import pytest

from tools.private_historical_review_files import (
    read_pinned_private, write_private_exclusive,
)


def _private(tmp_path):
    d = tmp_path / "private"
    d.mkdir(mode=0o700)
    os.chmod(d, 0o700)
    return d


def test_private_input_pinned_owner_permissions_and_hash(tmp_path):
    d = _private(tmp_path)
    p = d / "report.json"
    content = b'{"source":"private"}\n'
    p.write_bytes(content)
    os.chmod(p, 0o600)
    assert read_pinned_private(p, sha256(content).hexdigest()) == content
    with pytest.raises(ValueError, match="PRIVATE_REPORT_SHA_DRIFT"):
        read_pinned_private(p, "0" * 64)


def test_private_input_rejects_readable_file_and_parent(tmp_path):
    d = _private(tmp_path)
    p = d / "report.json"
    p.write_bytes(b"evidence")
    digest = sha256(b"evidence").hexdigest()
    os.chmod(p, 0o644)
    with pytest.raises(ValueError, match="PRIVATE_INPUT_PERMISSIONS"):
        read_pinned_private(p, digest)
    os.chmod(p, 0o600)
    os.chmod(d, 0o755)
    with pytest.raises(ValueError, match="PRIVATE_DIRECTORY_PERMISSIONS"):
        read_pinned_private(p, digest)


def test_private_input_rejects_symlink_and_directory(tmp_path):
    d = _private(tmp_path)
    p = d / "source.json"
    p.write_bytes(b"private")
    os.chmod(p, 0o600)
    link = d / "linked.json"
    link.symlink_to(p)
    with pytest.raises(OSError):
        read_pinned_private(link, sha256(b"private").hexdigest())
    with pytest.raises(ValueError, match="PRIVATE_INPUT_NOT_REGULAR"):
        read_pinned_private(d, sha256(b"private").hexdigest())


def test_private_write_exclusive_and_no_symlink_follow(tmp_path):
    d = _private(tmp_path)
    out = d / "queue.json"
    write_private_exclusive(out, b"private queue\n")
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert out.read_bytes() == b"private queue\n"
    with pytest.raises(FileExistsError):
        write_private_exclusive(out, b"overwritten")
    link = d / "alias.json"
    link.symlink_to(out)
    with pytest.raises(FileExistsError):
        write_private_exclusive(link, b"overwritten")
    assert out.read_bytes() == b"private queue\n"


def test_private_input_rejects_invalid_pin(tmp_path):
    d = _private(tmp_path)
    p = d / "file"
    p.write_bytes(b"x")
    os.chmod(p, 0o600)
    for digest in ["", "z" * 64, "0" * 63]:
        with pytest.raises(ValueError, match="PRIVATE_INPUT_PIN_INVALID"):
            read_pinned_private(p, digest)
