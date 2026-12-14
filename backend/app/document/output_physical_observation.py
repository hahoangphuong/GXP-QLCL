"""Read-only physical observations for verified output reconciliation snapshots.

A matching checksum is evidence about bytes at observation time, NOT proof of
filesystem generation ownership, commit outcome, or eligibility for deletion.
No storage listings, writes, renames, deletes, or DB transaction operations.
"""
from __future__ import annotations

from dataclasses import replace

from backend.app.document.output_reconciliation import (
    OutputReconciliationReport,
    validate_output_locator_request,
)
from backend.app.storage.types import StorageServiceProtocol


_VERIFIED_DB_SNAPSHOT = "postgresql_repeatable_read_read_only_verified"


def observe_output_storage_readonly(
    report: OutputReconciliationReport,
    storage: StorageServiceProtocol,
    *,
    max_locators: int = 1000,
) -> OutputReconciliationReport:
    """Add bounded, non-atomic storage observations to verified DB evidence.

    The DB snapshot and physical probe are necessarily taken at different
    instants. Even a matching checksum cannot authorize retry, overwrite or
    cleanup; another actor may have written identical bytes or changed the
    physical object after our observation.
    """
    if (
        not isinstance(report, OutputReconciliationReport)
        or report.db_snapshot_consistency != _VERIFIED_DB_SNAPSHOT
        or report.status != "review_only"
        or report.deletion_authorized
    ):
        raise ValueError("Physical observation requires a verified, review-only DB snapshot.")
    locators = tuple(item.locator for item in report.items)
    validate_output_locator_request(locators, max_locators=max_locators)

    observed = []
    for item in report.items:
        flags = set(item.review_flags)
        locator = item.locator
        try:
            present = storage.exists(locator.relative_path, root=locator.root)
            if not present:
                state = "missing_at_observation"
                flags.add("physical_missing_at_observation")
            elif not item.versions:
                state = "present_without_exact_db_reference"
                flags.add("physical_present_without_exact_db_reference")
            elif len(item.versions) != 1:
                state = "present_with_ambiguous_db_references"
                flags.add("physical_db_reference_ambiguous")
            elif not item.versions[0].checksum_sha256:
                state = "present_without_recorded_checksum"
                flags.add("physical_checksum_unverifiable")
            else:
                actual = storage.checksum(locator.relative_path, root=locator.root)
                if actual == item.versions[0].checksum_sha256:
                    state = "checksum_match_at_observation"
                else:
                    state = "checksum_mismatch_at_observation"
                    flags.add("physical_checksum_mismatch_at_observation")
        except Exception:
            # A file can disappear between exists() and checksum(), or the
            # adapter can fail. Never turn that into absence or a cleanup hint.
            state = "physical_probe_failed"
            flags.add("physical_probe_failed")

        observed.append(replace(
            item,
            physical_storage_state=state,
            physical_generation_identity="not_observed",
            review_flags=tuple(sorted(flags)),
        ))

    return replace(
        report,
        items=tuple(observed),
        status="review_only",
        deletion_authorized=False,
        physical_generation_ownership="unverified",
        storage_atomicity="unverified",
        cleanup_verdict="not_evaluated",
    )
