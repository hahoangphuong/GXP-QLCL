"""Race-resistant, private-only I/O for offline historical Case review files.

No DB connection or network. Open a pinned regular file through its verified
directory descriptor, never following the final filename symlink.
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import stat

from tools.qualify_legacy_period_review_ledger import _require


def _private_dir(path: Path) -> int:
    flags = os.O_RDONLY | os.O_DIRECTORY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        _require(info.st_uid == os.geteuid(), "PRIVATE_DIRECTORY_OWNER")
        _require(stat.S_ISDIR(info.st_mode), "PRIVATE_DIRECTORY_TYPE")
        _require(stat.S_IMODE(info.st_mode) & 0o077 == 0,
                 "PRIVATE_DIRECTORY_PERMISSIONS")
        return fd
    except Exception:
        os.close(fd)
        raise


def read_pinned_private(path: Path, expected_sha256: str) -> bytes:
    _require(len(expected_sha256) == 64 and
             all(c in "0123456789abcdefABCDEF" for c in expected_sha256),
             "PRIVATE_INPUT_PIN_INVALID")
    parent_fd = _private_dir(path.parent)
    try:
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(path.name, flags, dir_fd=parent_fd)
        try:
            info = os.fstat(fd)
            _require(stat.S_ISREG(info.st_mode), "PRIVATE_INPUT_NOT_REGULAR")
            _require(info.st_uid == os.geteuid(), "PRIVATE_INPUT_OWNER")
            _require(stat.S_IMODE(info.st_mode) & 0o077 == 0,
                     "PRIVATE_INPUT_PERMISSIONS")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read()
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    _require(sha256(raw).hexdigest() == expected_sha256.lower(),
             "PRIVATE_REPORT_SHA_DRIFT")
    return raw


def write_private_exclusive(path: Path, payload: bytes) -> None:
    parent_fd = _private_dir(path.parent)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(path.name, flags, 0o600, dir_fd=parent_fd)
        try:
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(payload)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
