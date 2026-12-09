"""V111 draft-ledger contract read-only qualification over V110's frozen cohort.

NO Alembic invocation, database schema changes, inserts, event persistence,
RBAC creation, SMB expansion or document reads. Tests of the proposed schema
are isolated from the live qualification and use disposable in-memory SQLite.
"""
from __future__ import annotations

import re

from tools import audit_legacy_storage_candidates_v102_readonly as v102
from tools.audit_legacy_storage_workflow_v110_readonly import (
    EvidenceWorkflowDesignProbe, SCHEMA as V110_SCHEMA,
)
from tools.audit_legacy_storage_reconciliation_v108_readonly import REVIEW_ROUTE

SCHEMA = "gxp-legacy-v111-draft-ledger-contract/v1"
EXPECTED_ROUTE_TOTAL = 144
LEDGER_TABLES_DRAFTED = (
    "legacy_reconciliation_review",
    "legacy_reconciliation_evidence",
    "legacy_reconciliation_review_event",
)


def draft_ledger_report(base: dict) -> dict:
    v102.require(isinstance(base, dict) and base.get("schema") == V110_SCHEMA,
                 "V111_UPSTREAM_SCHEMA")
    gates = {
        "source_cases": 1496,
        "scoped_cases": 144,
        "p3_not_probed": 748,
        "review_workflow_proposals_total": 144,
        "review_workflow_records_persisted": 0,
        "review_state_transitions_persisted": 0,
        "writable_state_transitions_denied": 12,
        "manual_review_design_only": True,
        "writable_states_enabled": False,
        "trusted_evidence_verifier_implemented": False,
        "independent_supervisory_approval_implemented": False,
        "audit_event_log_implemented": False,
        "production_write_gate_implemented": False,
        "database_schema_migrated": False,
        "api_routes_created": False,
        "storage_binding_mutations_authorized": 0,
        "database_writes": 0,
        "storage_bindings_written": 0,
        "document_binaries_opened": False,
        "additional_sql_queries_after_v109": 0,
        "additional_smb_calls_after_v109": 0,
        "additional_document_content_reads_after_v109": 0,
        "decision_metadata_rows_scanned": 1220,
    }
    for key, required in gates.items():
        v102.require(base.get(key) == required, "V111_UPSTREAM_SAFETY")
    routes = base.get("review_workflow_intake_proposals_disjoint")
    v102.require(routes == dict(sorted(REVIEW_ROUTE.items())),
                 "V111_REVIEW_ROUTE_BASELINE")
    v102.require(sum(routes.values()) == EXPECTED_ROUTE_TOTAL,
                 "V111_SCOPE_PARTITION")
    v102.require(base.get("status_disjoint") == {
        "ONE_FOLDER_DIRECT_METADATA_OBSERVED": 112,
        "NOT_FOUND_IN_CHECKED_YEARS_NOT_ABSENCE_PROOF": 29,
        "YEAR_ROOT_UNAVAILABLE_OR_INCOMPLETE": 3,
    }, "V111_SOURCE_STATUS_BASELINE")

    # These flags describe this code path's capabilities, not live DB state.
    # Never claim the live migration revision was queried/applied.
    return {
        **base,
        "schema": SCHEMA,
        "draft_ledger_schema_revision": "20261209_0035",
        "draft_ledger_tables": list(LEDGER_TABLES_DRAFTED),
        "draft_ledger_table_count": len(LEDGER_TABLES_DRAFTED),
        "ledger_state_is_intake_only": True,
        "verified_document_status_supported_by_draft": False,
        "approval_or_migration_event_supported_by_draft": False,
        "append_only_mutation_guards_drafted": True,
        "ledger_revision_applied_by_this_run": False,
        "ledger_tables_written_by_this_run": 0,
        "ledger_rows_inserted_by_this_run": 0,
        "live_database_schema_checked_by_this_run": False,
        "migration_execution_path_enabled": False,
        "reviewer_approver_separation_enforced_live": False,
        "reconciliation_approval_permissions_installed": False,
        "storage_binding_write_gate_enabled": False,
        "document_content_hash_verified": False,
        "external_document_provenance_verified": False,
        "additional_sql_queries_after_v110": 0,
        "additional_smb_calls_after_v110": 0,
        "additional_document_content_reads_after_v110": 0,
        "database_writes": 0,
        "storage_bindings_written": 0,
    }


class DraftLedgerContractProbe(EvidenceWorkflowDesignProbe):
    def probe(self, selected: list[dict]) -> dict:
        return draft_ledger_report(super().probe(selected))


if __name__ == "__main__":
    try:
        raise SystemExit(v102.main(probe_cls=DraftLedgerContractProbe))
    except Exception as exc:
        if isinstance(exc, ValueError) and re.fullmatch(
            r"BLOCKED=V102_[A-Z0-9_]+", str(exc)
        ):
            print(str(exc))
        else:
            print("BLOCKED=V111_DRAFT_LEDGER_CONTRACT_FAILED")
        raise SystemExit(2)
