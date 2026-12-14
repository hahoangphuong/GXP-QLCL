"""Bounded physical evidence is never commit or blob ownership proof."""
from __future__ import annotations

from dataclasses import replace

import pytest

from backend.app.document.output_physical_observation import (
    observe_output_storage_readonly,
)
from backend.app.document.output_reconciliation import (
    OutputLocator,
    OutputLocatorEvidence,
    OutputReconciliationReport,
    OutputVersionEvidence,
)


class ProbeStorage:
    def __init__(self, *, present=True, digest="digest", fails=None):
        self.present = present
        self.digest = digest
        self.fails = fails
        self.calls = []

    def exists(self, path, *, root):
        self.calls.append(("exists", root, path))
        if self.fails == "exists":
            raise OSError("injected existence failure")
        return self.present

    def checksum(self, path, *, root):
        self.calls.append(("checksum", root, path))
        if self.fails == "checksum":
            raise FileNotFoundError("object disappeared after existence probe")
        return self.digest

    def delete(self, *_args, **_kwargs):
        raise AssertionError("physical observation must never delete")

    def write_stream(self, *_args, **_kwargs):
        raise AssertionError("physical observation must never write")


def evidence(*, checksums=("digest",), root="inspection", path="2026/site/report.docx"):
    versions = tuple(
        OutputVersionEvidence(
            version_id=f"v{i}",
            document_variant_id="variant",
            is_current=i == 0,
            checksum_recorded=bool(digest),
            generation_run_ids=("run",),
            generation_run_statuses=("succeeded",),
            generation_run_variant_identity_verified=True,
            checksum_sha256=digest,
        )
        for i, digest in enumerate(checksums)
    )
    item = OutputLocatorEvidence(
        locator=OutputLocator(root, path),
        versions=versions,
        classification="registered_exact_document_version_locator",
    )
    return OutputReconciliationReport(
        items=(item,),
        db_snapshot_consistency="postgresql_repeatable_read_read_only_verified",
    )


def test_matching_checksum_is_only_a_non_atomic_observation():
    original = evidence()
    storage = ProbeStorage()
    observed = observe_output_storage_readonly(original, storage)
    assert observed.items[0].physical_storage_state == "checksum_match_at_observation"
    assert observed.items[0].physical_generation_identity == "not_observed"
    assert observed.db_snapshot_consistency == original.db_snapshot_consistency
    assert observed.deletion_authorized is False
    assert observed.status == "review_only"
    assert observed.physical_generation_ownership == "unverified"
    assert observed.cleanup_verdict == "not_evaluated"
    assert observed.storage_atomicity == "unverified"
    assert original.items[0].physical_storage_state == "not_observed"
    assert storage.calls == [
        ("exists", "inspection", "2026/site/report.docx"),
        ("checksum", "inspection", "2026/site/report.docx"),
    ]


@pytest.mark.parametrize(("digests", "physical", "state", "flag"), [
    (("expected",), "changed", "checksum_mismatch_at_observation", "physical_checksum_mismatch_at_observation"),
    ((None,), "anything", "present_without_recorded_checksum", "physical_checksum_unverifiable"),
    ((), "anything", "present_without_exact_db_reference", "physical_present_without_exact_db_reference"),
    (("first", "second"), "anything", "present_with_ambiguous_db_references", "physical_db_reference_ambiguous"),
])
def test_unresolved_evidence_never_promotes_success_or_deletion(digests, physical, state, flag):
    storage = ProbeStorage(digest=physical)
    observed = observe_output_storage_readonly(evidence(checksums=digests), storage)
    item = observed.items[0]
    assert item.physical_storage_state == state
    assert flag in item.review_flags
    assert observed.deletion_authorized is False
    assert observed.status == "review_only"
    assert len([call for call in storage.calls if call[0] == "checksum"]) == (
        1 if state == "checksum_mismatch_at_observation" else 0
    )


def test_absent_object_is_only_missing_at_observation():
    storage = ProbeStorage(present=False)
    result = observe_output_storage_readonly(evidence(), storage)
    assert result.items[0].physical_storage_state == "missing_at_observation"
    assert "physical_missing_at_observation" in result.items[0].review_flags
    assert result.deletion_authorized is False
    assert [call[0] for call in storage.calls] == ["exists"]


@pytest.mark.parametrize("failure", ["exists", "checksum"])
def test_probe_failure_is_unknown_not_missing_or_cleanup_evidence(failure):
    storage = ProbeStorage(fails=failure)
    result = observe_output_storage_readonly(evidence(), storage)
    assert result.items[0].physical_storage_state == "physical_probe_failed"
    assert "physical_probe_failed" in result.items[0].review_flags
    assert "physical_missing_at_observation" not in result.items[0].review_flags
    assert result.deletion_authorized is False


def test_require_verified_snapshot_before_any_physical_io():
    storage = ProbeStorage()
    original = evidence()
    invalid = [
        replace(original, db_snapshot_consistency="caller_transaction_unverified"),
        replace(original, status="ready_to_delete"),
        replace(original, deletion_authorized=True),
        replace(original, items=original.items * 2),
        replace(original, items=(
            replace(original.items[0], locator=OutputLocator("inspection", "../escape")),
        )),
    ]
    for report in invalid:
        with pytest.raises(ValueError):
            observe_output_storage_readonly(report, storage)
    with pytest.raises(ValueError, match="budget exceeded"):
        observe_output_storage_readonly(
            replace(original, items=(
                original.items[0],
                replace(original.items[0], locator=OutputLocator("dkkd", "other.docx")),
            )),
            storage,
            max_locators=1,
        )
    assert storage.calls == []


def test_no_storage_observation_for_empty_verified_snapshot():
    storage = ProbeStorage()
    observed = observe_output_storage_readonly(
        replace(evidence(), items=()), storage,
    )
    assert observed.items == ()
    assert observed.deletion_authorized is False
    assert storage.calls == []
