"""A raised storage write does not establish target ownership for cleanup."""
from __future__ import annotations

from contextlib import nullcontext
from hashlib import sha256
from types import SimpleNamespace

import pytest

from backend.app.document import output_version as owner


class _Session:
    """Minimal ORM-compatible session for storage-exception tests."""

    def __init__(self):
        self.version = SimpleNamespace(id="version", document_variant_id="variant")
        self.no_autoflush = nullcontext()
        self.deleted = ()  # Read-only membership; fake version is intentionally unhashable.
        self.scalar_reads = 0

    def scalar(self, _stmt):
        self.scalar_reads += 1
        return self.version.document_variant_id

    def get(self, _model, key):
        assert key == self.version.id
        return self.version

    def is_modified(self, item, *, include_collections):
        assert item is self.version
        return False

    def execute(self, _stmt):
        return SimpleNamespace(scalar_one_or_none=lambda: self.version)


class _WriteThenRaiseStorage:
    def __init__(self, persisted: bytes):
        self.persisted = persisted
        self.deleted = False

    def write_stream(self, _path, stream, *, root, overwrite):
        assert root == "inspection" and overwrite is False
        assert stream.read() == b"rendered-document"
        raise OSError("simulated storage failure after creating target")

    def exists(self, _path, *, root):
        return self.persisted is not None

    def checksum(self, _path, *, root):
        return sha256(self.persisted).hexdigest()

    def delete(self, _path, *, root):
        self.deleted = True
        self.persisted = None


@pytest.mark.parametrize(
    ("persisted", "should_delete"),
    [(b"rendered-document", False), (b"partial-or-changed", False)],
)
def test_finalization_storage_write_exception_never_deletes_unproven_target(
    monkeypatch, persisted, should_delete,
):
    monkeypatch.setattr(
        owner, "_lock_generation_run_for_output_finalization",
        lambda *_args: SimpleNamespace(id="run"),
    )
    monkeypatch.setattr(owner, "_assert_generation_run_finalizable", lambda *_args: None)
    monkeypatch.setattr(
        owner, "_lock_document_variant_for_output_version",
        lambda *_args: SimpleNamespace(id="variant"),
    )
    for check in (
        "_assert_finalization_allocation_identity",
        "_assert_single_current_version_before_finalization",
        "_assert_finalization_targets_latest_version",
    ):
        monkeypatch.setattr(owner, check, lambda *_args: None)

    storage = _WriteThenRaiseStorage(persisted)
    allocation = owner.OutputVersionAllocation(
        document_id="document", document_variant_id="variant",
        document_version_id="version", generation_run_id="run", version_no=1,
        storage_root="inspection", storage_relative_path="2026/case/rendered.docx",
        original_filename="rendered.docx", storage_binding_id=None,
    )
    session = _Session()
    with pytest.raises((OSError, RuntimeError), match="simulated storage failure"):
        owner.finalize_output_document_version_write(
            session, storage, allocation, binary_payload=b"rendered-document",
        )
    assert session.scalar_reads == 1
    assert storage.deleted is should_delete
    assert storage.persisted == (None if should_delete else persisted)
